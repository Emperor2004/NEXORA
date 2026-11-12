"""Tests for Phase 2: Extraction Cascade and Cache.

Verifies:
1. Text cleaning strips noisy HTML and caps token length.
2. Heuristic extractor pulls stipends (INR, USD), durations, deadlines, and remote policy.
3. Cascade orchestrator merges T1 (structured) and T2 (heuristic) with field-level provenance.
4. Contradiction detection flags conflicting values between tiers.
5. Extraction cache stores and returns cached extractions on content-hash hits.
6. Cascade runs cleanly without LLM invocation when T1/T2 satisfy the core requirements.
"""

import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.services.text_cleaning import clean_html_text
from app.services.heuristic_extractor import extract_heuristics
from app.services.extraction_cascade import ExtractionCascade
from app.services.opportunity_store import LocalOpportunityStore


class TestPhase2ExtractionCascade(unittest.TestCase):

    def test_text_cleaning_removes_scripts_and_preserves_structure(self):
        raw = """
        <html>
          <head><script>alert('bad');</script></head>
          <body>
            <header><nav>Home | Jobs</nav></header>
            <h1>Software Engineer Intern</h1>
            <p>Work on <b>distributed systems</b>.</p>
            <footer>Copyright 2026</footer>
          </body>
        </html>
        """
        cleaned = clean_html_text(raw)
        self.assertNotIn("alert", cleaned)
        self.assertNotIn("Copyright", cleaned)
        self.assertIn("Software Engineer Intern", cleaned)
        self.assertIn("Work on distributed systems.", cleaned)

    def test_heuristic_stipend_and_remote_extraction(self):
        text = "This is a Remote internship paying ₹25,000/month for 3 months. Apply by 2027-04-15."
        res = extract_heuristics(text)
        fields = res["fields"]
        self.assertEqual(fields.get("remote_policy"), "Remote")
        self.assertIn("₹25,000", fields.get("stipend", ""))
        self.assertIn("3 months", fields.get("duration", ""))
        self.assertIn("2027-04-15", fields.get("deadline", ""))

    def test_heuristic_usd_currency_extraction(self):
        text = "Compensation: $4,500/month. Hybrid work mode in Seattle."
        res = extract_heuristics(text)
        self.assertIn("$4,500", res["fields"].get("stipend", ""))
        self.assertEqual(res["fields"].get("remote_policy"), "Hybrid")

    def test_cascade_merges_t1_and_t2_with_zero_llm(self):
        html = """
        <html>
        <head>
          <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "JobPosting",
            "title": "Data Science Intern",
            "hiringOrganization": {"name": "Scale AI"}
          }
          </script>
        </head>
        <body>
          <h1>Data Science Intern</h1>
          <p>Location: San Francisco. Stipend is $5,000/month for 6 months. Apply by 2027-05-01.</p>
        </body>
        </html>
        """
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "cascade.sqlite3"
            store = LocalOpportunityStore(db_path)
            cascade = ExtractionCascade(store)

            res = cascade.extract(html)
            fields = res["fields"]
            prov = res["provenance"]

            # T1 should provide title and employer
            self.assertEqual(fields["title"], "Data Science Intern")
            self.assertEqual(fields["employer"], "Scale AI")
            self.assertEqual(prov["title"], "t1_structured")

            # T2 should provide stipend and duration
            self.assertIn("$5,000", fields["stipend"])
            self.assertEqual(prov["stipend"], "t2_heuristic")

            self.assertFalse(res["llm_called"])
            self.assertFalse(res["from_cache"])

            # Second call should hit cache
            cached_res = cascade.extract(html)
            self.assertTrue(cached_res["from_cache"])
            self.assertEqual(cached_res["fields"]["title"], "Data Science Intern")

    def test_cascade_flags_cross_tier_contradiction(self):
        # JSON-LD says ₹40,000 while body text says ₹20,000
        html = """
        <html>
        <head>
          <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "JobPosting",
            "title": "AI Intern",
            "hiringOrganization": {"name": "Acme Labs"},
            "baseSalary": {
              "@type": "MonetaryAmount",
              "currency": "INR",
              "value": 40000
            }
          }
          </script>
        </head>
        <body>
          <p>Stipend is ₹20,000/month.</p>
        </body>
        </html>
        """
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "cascade_conflict.sqlite3"
            store = LocalOpportunityStore(db_path)
            cascade = ExtractionCascade(store)

            res = cascade.extract(html)
            self.assertIn("stipend", res["conflicts"])
            conflict_tiers = [c["tier"] for c in res["conflicts"]["stipend"]]
            self.assertIn("t1_structured", conflict_tiers)
            self.assertIn("t2_heuristic", conflict_tiers)


if __name__ == "__main__":
    unittest.main()

