import unittest
from unittest.mock import patch

from app.services import search_service


class SearchServiceTypeTests(unittest.TestCase):
    def test_runs_text_and_news_queries_and_merges_cross_type_provenance(self):
        class FakeDDGS:
            def __init__(self, timeout):
                self.timeout = timeout

            def text(self, query, **kwargs):
                return [{
                    "title": "AI internship at Example Lab",
                    "href": "https://example.org/internship",
                    "body": "Applications are open.",
                }]

            def news(self, query, **kwargs):
                return [
                    {
                        "title": "Example Lab opens AI internship",
                        "url": "https://example.org/internship",
                        "body": "Applications are open.",
                        "date": "2026-11-01T00:00:00+00:00",
                        "source": "Example News",
                    },
                    {
                        "title": "District collector reviews road works",
                        "url": "https://example.org/road-works",
                        "body": "The government reviewed infrastructure projects.",
                        "source": "Example News",
                    },
                ]

        with patch.object(search_service, "DDGS", FakeDDGS):
            report = search_service.search_internships([
                {"query": "AI internship", "adapter": "company_careers", "search_type": "text"},
                {"query": "AI internship opening", "adapter": "research_news", "search_type": "news"},
            ], max_results_per_query=2)

        self.assertEqual(report["queries_executed"], 2)
        self.assertEqual(report["successful_queries"], 2)
        self.assertEqual(report["search_types_used"], ["news", "text"])
        self.assertEqual(report["query_categories_used"], ["company_careers", "research_news"])
        self.assertEqual(len(report["results"]), 1)
        result = report["results"][0]
        self.assertEqual(set(result["matched_search_types"]), {"news", "text"})
        self.assertEqual(set(result["matched_query_categories"]), {"company_careers", "research_news"})
        self.assertEqual(result["publisher"], "Example News")
        self.assertNotIn("https://example.org/road-works", {item["url"] for item in report["results"]})

    def test_string_queries_remain_text_searches(self):
        class FakeDDGS:
            def __init__(self, timeout):
                pass

            def text(self, query, **kwargs):
                return []

        with patch.object(search_service, "DDGS", FakeDDGS):
            report = search_service.search_internships(["legacy text query"])

        self.assertEqual(report["search_types_used"], ["text"])
        self.assertEqual(report["query_categories_used"], ["planner"])


if __name__ == "__main__":
    unittest.main()
