import unittest
from unittest.mock import patch

from app.services.workflow_source_resolver import resolve_search_results


class FakeProcessor:
    def __init__(self, max_results=5):
        self.max_results = max_results
        self.attempted_documents = 0
        self.seen_sources = set()
        self.attempted_urls = set()
        self.retrieved_documents = []
        self.listing_match_review = []
        self.errors = []
        self.processed = []

    def process(self, url, title, source_type, **kwargs):
        self.attempted_documents += 1
        self.attempted_urls.add(url)
        self.processed.append((url, title, source_type, kwargs))
        return True


class WorkflowSourceResolverTests(unittest.TestCase):
    def test_resolves_generic_sources_and_skips_duplicate_urls(self):
        processor = FakeProcessor()
        results = [
            {"url": "https://example.org/intern?utm_source=search", "title": "Internship", "source_type": "web"},
            {"url": "https://example.org/intern", "title": "Duplicate", "source_type": "web"},
            {"url": "https://example.org/another", "title": "Second", "source_type": "web"},
        ]

        resolve_search_results(results, processor)

        self.assertEqual(len(processor.processed), 2)
        self.assertEqual(processor.processed[0][1], "Internship")
        self.assertEqual(processor.processed[1][0], "https://example.org/another")

    @patch("app.services.workflow_source_resolver.extract_links_from_page")
    @patch("app.services.workflow_source_resolver.extract_linkedin_listings")
    @patch("app.services.workflow_source_resolver.extract_document")
    def test_linkedin_listing_sends_exact_match_to_document_processor(
        self, extract_document, parse_listing, extract_links
    ):
        processor = FakeProcessor()
        url = "https://www.linkedin.com/jobs/search/?keywords=research%20intern"
        extract_document.return_value = {
            "final_url": url,
            "fetch_status": "fetched",
            "extraction_status": "extracted",
            "extracted_text": "Research Intern | Acme Labs | Bengaluru",
        }
        parse_listing.return_value = [{
            "opportunity_title": "Research Intern",
            "organization": "Acme Labs",
            "location": "Bengaluru",
        }]
        extract_links.return_value = {
            "fetch_status": "fetched",
            "links": [{
                "anchor_text": "Research Intern",
                "job_url": "https://www.linkedin.com/jobs/view/research-intern-at-acme-labs-1234567890",
            }],
        }

        resolve_search_results([{"url": url, "title": "LinkedIn search"}], processor)

        self.assertEqual(len(processor.retrieved_documents), 1)
        self.assertEqual(len(processor.processed), 1)
        vacancy_url, title, source_type, options = processor.processed[0]
        self.assertIn("/jobs/view/", vacancy_url)
        self.assertEqual(title, "Research Intern")
        self.assertEqual(source_type, "individual_linkedin_job")
        self.assertEqual(options["candidate_metadata"]["candidate_organization"], "Acme Labs")
        self.assertEqual(options["discovery_result"]["source_adapter"], "linkedin")

    @patch("app.services.workflow_source_resolver.extract_links_from_page")
    @patch("app.services.workflow_source_resolver.extract_linkedin_listings", return_value=[{
        "opportunity_title": "Research Intern", "organization": "Acme Labs", "location": "Remote",
    }])
    @patch("app.services.workflow_source_resolver.extract_document")
    def test_unmatched_listing_candidate_is_queued_for_review(
        self, extract_document, _parse_listing, extract_links
    ):
        processor = FakeProcessor()
        url = "https://www.linkedin.com/jobs/search/?keywords=research"
        extract_document.return_value = {
            "fetch_status": "fetched", "extraction_status": "extracted", "extracted_text": "listing",
        }
        extract_links.return_value = {"fetch_status": "fetched", "links": []}

        resolve_search_results([{"url": url}], processor)

        self.assertEqual(processor.processed, [])
        self.assertEqual(processor.listing_match_review[0]["status"], "no_exact_match")
        self.assertEqual(processor.listing_match_review[0]["source_page_url"], url)

    @patch("app.services.workflow_source_resolver.extract_document", return_value={
        "fetch_status": "blocked", "extraction_status": "fetch_failed", "error": "login wall",
    })
    def test_blocked_listing_page_is_reported_without_follow_up_fetch(self, _extract_document):
        processor = FakeProcessor()

        resolve_search_results([{"url": "https://linkedin.com/jobs/search/?keywords=intern"}], processor)

        self.assertEqual(processor.errors[0]["stage"], "listing_fetch")
        self.assertEqual(processor.errors[0]["error"], "login wall")
        self.assertEqual(processor.processed, [])

    def test_result_limit_stops_processing_later_results(self):
        processor = FakeProcessor(max_results=1)

        resolve_search_results([
            {"url": "https://example.org/first", "title": "First"},
            {"url": "https://example.org/second", "title": "Second"},
        ], processor)

        self.assertEqual(len(processor.processed), 1)
        self.assertEqual(processor.processed[0][1], "First")


if __name__ == "__main__":
    unittest.main()
