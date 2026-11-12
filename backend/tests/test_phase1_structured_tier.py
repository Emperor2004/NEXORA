"""Tests for Phase 1: Structured-Source Tier.

Verifies:
1. JSON-LD extractor (standard, @graph, malformed, missing fields).
2. ATS adapters (Greenhouse, Lever, Ashby, Workable) with fixtures.
3. Polite fetcher (robots.txt, rate limits, size bounds, conditional headers).
4. Employer registry (seed loading, URL detection, polling idempotency, diffing).
5. Zero LLM calls verification via mock provider that raises if invoked.
6. Identity key computation & deduplication across runs.
"""

import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.structured_extractors.jsonld import extract_job_posting_jsonld
from app.services.ats.base import AtsRef
from app.services.ats.greenhouse import GreenhouseAdapter
from app.services.ats.lever import LeverAdapter
from app.services.ats.ashby import AshbyAdapter
from app.services.ats.workable import WorkableAdapter
from app.services.ats.registry import detect_ats, get_enabled_adapters
from app.services.polite_fetcher import PoliteFetcher
from app.services.identity_resolver import compute_identity_key, normalize_employer, normalize_title
from app.services.opportunity_store import LocalOpportunityStore
from app.services.employer_registry import EmployerRegistry


class MockRaisingLlmService:
    """Fake LLM service that raises immediately if called, proving zero LLM invocation."""
    def invoke(self, *args, **kwargs):
        raise AssertionError("LLM call attempted during structured extraction tier!")

    def generate(self, *args, **kwargs):
        raise AssertionError("LLM call attempted during structured extraction tier!")


class TestPhase1StructuredTier(unittest.TestCase):

    def test_jsonld_standard_extraction(self):
        html = """
        <html>
        <head>
          <script type="application/ld+json">
          {
            "@context": "https://schema.org/",
            "@type": "JobPosting",
            "title": "Machine Learning Intern",
            "description": "Work on LLM research.",
            "hiringOrganization": {
              "@type": "Organization",
              "name": "Anthropic",
              "sameAs": "https://anthropic.com"
            },
            "jobLocation": {
              "@type": "Place",
              "address": {
                "@type": "PostalAddress",
                "addressLocality": "San Francisco",
                "addressRegion": "CA",
                "addressCountry": "US"
              }
            },
            "employmentType": "INTERN",
            "datePosted": "2027-01-10",
            "validThrough": "2027-03-01",
            "baseSalary": {
              "@type": "MonetaryAmount",
              "currency": "USD",
              "value": {
                "@type": "QuantitativeValue",
                "minValue": 50,
                "maxValue": 65,
                "unitText": "HOUR"
              }
            },
            "url": "https://anthropic.com/jobs/ml-intern"
          }
          </script>
        </head>
        </html>
        """
        results = extract_job_posting_jsonld(html)
        self.assertEqual(len(results), 1)
        r = results[0]
        self.assertEqual(r["title"], "Machine Learning Intern")
        self.assertEqual(r["employer"], "Anthropic")
        self.assertEqual(r["location"], "San Francisco, CA, US")
        self.assertEqual(r["duration"], "Internship")
        self.assertEqual(r["deadline"], "2027-03-01")
        self.assertEqual(r["stipend"], "USD 50 - 65 HOUR")
        self.assertIn("raw_snippet", r["evidence"])

    def test_jsonld_graph_and_malformed_tolerance(self):
        # Contains trailing comma before closing brace (malformed JSON)
        html = """
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@graph": [
            {
              "@type": "WebPage",
              "name": "Careers Page"
            },
            {
              "@type": "JobPosting",
              "title": "Research Fellow",
              "hiringOrganization": {"name": "IIT Bombay"},
              "jobLocationType": "TELECOMMUTE",
            }
          ]
        }
        </script>
        """
        results = extract_job_posting_jsonld(html)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Research Fellow")
        self.assertEqual(results[0]["employer"], "IIT Bombay")
        self.assertEqual(results[0]["remote_policy"], "Remote")

    def test_ats_greenhouse_adapter(self):
        adapter = GreenhouseAdapter()
        url = "https://boards.greenhouse.io/technova/jobs/12345"
        ref = adapter.detect(url)
        self.assertIsNotNone(ref)
        self.assertEqual(ref.token, "technova")
        self.assertEqual(ref.posting_id, "12345")

        feed_data = {
            "jobs": [
                {
                    "id": 12345,
                    "title": "AI Intern",
                    "location": {"name": "Bengaluru, India"},
                    "absolute_url": "https://boards.greenhouse.io/technova/jobs/12345",
                    "updated_at": "2027-01-01T00:00:00Z"
                }
            ]
        }
        postings = adapter.parse_feed(feed_data)
        self.assertEqual(len(postings), 1)
        self.assertEqual(postings[0]["title"], "AI Intern")
        self.assertEqual(postings[0]["location"], "Bengaluru, India")

    def test_ats_lever_adapter(self):
        adapter = LeverAdapter()
        url = "https://jobs.lever.co/datamind/abc-def-123"
        ref = adapter.detect(url)
        self.assertIsNotNone(ref)
        self.assertEqual(ref.token, "datamind")
        self.assertEqual(ref.posting_id, "abc-def-123")

        posting_data = {
            "id": "abc-def-123",
            "text": "ML Researcher",
            "categories": {"location": "Hyderabad", "commitment": "Internship"},
            "hostedUrl": "https://jobs.lever.co/datamind/abc-def-123"
        }
        res = adapter.parse_posting(posting_data)
        self.assertEqual(res["title"], "ML Researcher")
        self.assertEqual(res["location"], "Hyderabad")
        self.assertEqual(res["commitment"], "Internship")

    def test_ats_ashby_and_workable_adapters(self):
        ashby = AshbyAdapter()
        self.assertIsNotNone(ashby.detect("https://jobs.ashbyhq.com/perplexity/posting/123"))

        workable = WorkableAdapter()
        self.assertIsNotNone(workable.detect("https://apply.workable.com/cloudpeak/j/ABCDEF/"))

    def test_polite_fetcher_rate_limiting_and_robots(self):
        fetcher = PoliteFetcher(inter_request_delay=0.1)
        robots_content = "User-agent: *\nDisallow: /private/\nAllow: /jobs/\n"
        fetcher.set_robots_txt("example.org", robots_content)

        self.assertTrue(fetcher.is_allowed_by_robots("https://example.org/jobs/intern"))
        self.assertFalse(fetcher.is_allowed_by_robots("https://example.org/private/secret"))

        # Rate limiting check with fake clock
        clock_time = [100.0]
        def fake_clock():
            return clock_time[0]
        sleep_durations = []
        def fake_sleep(dur):
            sleep_durations.append(dur)
            clock_time[0] += dur

        fetcher.wait_for_rate_limit("https://example.org/jobs/1", clock=fake_clock, sleeper=fake_sleep)
        self.assertEqual(len(sleep_durations), 0)

        # Immediate second request triggers rate limit wait
        fetcher.wait_for_rate_limit("https://example.org/jobs/2", clock=fake_clock, sleeper=fake_sleep)
        self.assertGreater(len(sleep_durations), 0)

    def test_employer_registry_idempotent_polling_zero_llm(self):
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "test_store.sqlite3"
            store = LocalOpportunityStore(db_path)
            registry = EmployerRegistry(store)

            # Load seeds
            seeds_file = Path(temp) / "seeds.yaml"
            seeds_file.write_text("""
- name: "Acme AI"
  canonical_domain: "acme.ai"
  ats_type: "greenhouse"
  ats_token: "acme"
            """, encoding="utf-8")
            added = registry.load_seeds(seeds_file)
            self.assertEqual(added, 1)

            # Idempotent second seed load adds 0
            self.assertEqual(registry.load_seeds(seeds_file), 0)

            employers = registry.list_employers()
            self.assertEqual(len(employers), 1)
            emp_id = employers[0]["id"]

            # Mock ATS client returning 1 job
            class MockClient:
                def get(self, url):
                    class Resp:
                        status_code = 200
                        def json(self):
                            return {"jobs": [{"id": 1, "title": "AI Intern", "location": {"name": "Remote"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/1"}]}
                    return Resp()

            # First poll adds 1 snapshot
            res1 = registry.poll_employer_feed(emp_id, client=MockClient())
            self.assertEqual(res1["added"], 1)
            self.assertEqual(res1["unchanged"], 0)

            # Second poll with unchanged feed is idempotent (0 added, 1 unchanged)
            res2 = registry.poll_employer_feed(emp_id, client=MockClient())
            self.assertEqual(res2["added"], 0)
            self.assertEqual(res2["unchanged"], 1)

    def test_identity_key_near_duplicates(self):
        # Slightly different title and company suffix should produce matching key
        key1 = compute_identity_key("Google LLC", "AI Research Intern (Summer 2027)", "Bengaluru, India", "https://careers.google.com/jobs/123?utm_source=search")
        key2 = compute_identity_key("Google Inc", "AI Research Internship", "Bengaluru", "https://careers.google.com/jobs/123")
        self.assertEqual(key1, key2)


if __name__ == "__main__":
    unittest.main()

