import unittest

from app.services.workflow_matching import (
    corroborating_records,
    employer_slug,
    identity_for,
    match_listing_candidates,
    normalize_identity,
)


class WorkflowMatchingTests(unittest.TestCase):
    def test_normalizes_identity_without_punctuation_or_case(self):
        self.assertEqual(normalize_identity(" AI/ML Intern — 2026! "), "aimlintern2026")

    def test_extracts_employer_slug_from_linkedin_job_url(self):
        self.assertEqual(
            employer_slug("https://www.linkedin.com/jobs/view/research-intern-at-acme-labs-1234567890"),
            "acmelabs",
        )
        self.assertEqual(employer_slug("https://example.org/jobs/123"), "")

    def test_listing_match_requires_exact_title_and_employer(self):
        candidates = [
            {"opportunity_title": "Research Intern", "organization": "Acme Labs"},
            {"opportunity_title": "Research Intern", "organization": "Other Labs"},
        ]
        links = [{
            "anchor_text": "Research Intern",
            "job_url": "https://www.linkedin.com/jobs/view/research-intern-at-acme-labs-1234567890",
        }]

        matched, review = match_listing_candidates(candidates, links)

        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0][0], candidates[0])
        self.assertEqual(review, [{
            "candidate": candidates[1],
            "status": "no_exact_match",
            "matched_url_count": 0,
        }])

    def test_ambiguous_urls_are_sent_to_review(self):
        candidate = {"opportunity_title": "Research Intern", "organization": "Acme Labs"}
        links = [
            {"anchor_text": "Research Intern", "job_url": "https://linkedin.com/jobs/view/research-intern-at-acme-labs-1234567"},
            {"anchor_text": "Research Intern", "job_url": "https://linkedin.com/jobs/view/research-intern-at-acme-labs-7654321"},
        ]

        matched, review = match_listing_candidates([candidate], links)

        self.assertEqual(matched, [])
        self.assertEqual(review[0]["status"], "ambiguous_match")
        self.assertEqual(review[0]["matched_url_count"], 2)

    def test_identity_falls_back_when_title_or_employer_is_missing(self):
        extraction = {"opportunity_title": "Intern", "organization": None}
        self.assertEqual(identity_for(extraction, "normalized-url"), "normalized-url")

    def test_corroboration_includes_primary_and_additional_sources_but_not_self(self):
        selected = {"source": {"url": "https://posting.example/1"}, "extraction": {}}
        other = {
            "source": {"final_url": "https://careers.example/2"},
            "extraction": {"organization": "Example", "opportunity_title": "Intern"},
            "source_records": [{"url": "https://board.example/2", "adapter": "indeed"}],
        }

        records = corroborating_records([selected, other], selected)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["url"], "https://careers.example/2")
        self.assertEqual(records[1]["url"], "https://board.example/2")
        self.assertTrue(all(item["organization"] == "Example" for item in records))


if __name__ == "__main__":
    unittest.main()
