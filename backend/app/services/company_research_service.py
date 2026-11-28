"""Bounded public-source research for an employer and vacancy.

Search results are evidence leads, not proof of legitimacy. No candidate profile
data is sent to the search provider.
"""

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from ddgs import DDGS

from app.services.source_adapters import source_for_url


def _tokens(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (value or "").casefold())


def _same_host(left: str, right: str) -> bool:
    a = (urlsplit(left).hostname or "").lower().removeprefix("www.")
    b = (urlsplit(right).hostname or "").lower().removeprefix("www.")
    return bool(a and b and (a == b or a.endswith("." + b) or b.endswith("." + a)))


def _seeded_employer_domain(employer: str) -> str | None:
    """Return a curated employer domain when the exact employer is in the seed registry."""
    try:
        import yaml
        from app.services.employer_registry import SEEDS_PATH

        entries = yaml.safe_load(SEEDS_PATH.read_text(encoding="utf-8")) or []
        key = " ".join(_tokens(employer))
        for entry in entries:
            if " ".join(_tokens(entry.get("name", ""))) == key:
                return str(entry.get("canonical_domain") or "").lower().strip(".") or None
    except (OSError, ValueError, TypeError):
        return None
    return None


class CompanyResearchService:
    """Search for independent company and role references, with bounded output."""

    def __init__(self, *, searcher=None, timeout_seconds: int = 8, max_results: int = 5):
        if not 1 <= timeout_seconds <= 15:
            raise ValueError("timeout_seconds must be between 1 and 15")
        if not 1 <= max_results <= 5:
            raise ValueError("max_results must be between 1 and 5")
        self.searcher = searcher or self._search
        self.timeout_seconds = timeout_seconds
        self.max_results = max_results
        self._cache = {}

    def _search(self, query: str):
        with DDGS(timeout=self.timeout_seconds) as client:
            return list(client.text(
                query=query,
                region="in-en",
                safesearch="moderate",
                max_results=self.max_results,
                backend="auto",
            ))

    def research(self, employer: str, title: str, posting_url: str) -> dict:
        employer = (employer or "").strip()
        title = (title or "").strip()
        if not employer or not title:
            return {
                "status": "insufficient_posting_details",
                "query": None,
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "sources": [],
                "known_employer_domain": None,
                "summary": "Employer and role details are required for a targeted cross-check.",
                "authenticity_verdict": False,
            }

        cache_key = (" ".join(_tokens(employer)), " ".join(_tokens(title)), posting_url)
        if cache_key in self._cache:
            return self._cache[cache_key]

        query = f'"{employer}" "{title}" internship careers company'
        checked_at = datetime.now(timezone.utc).isoformat()
        seeded_domain = _seeded_employer_domain(employer)
        try:
            results = self.searcher(query)
        except Exception as error:
            report = {
                "status": "research_unavailable",
                "query": query,
                "checked_at": checked_at,
                "sources": [],
                "known_employer_domain": seeded_domain,
                "summary": f"Public search failed ({type(error).__name__}); no company cross-check was completed.",
                "authenticity_verdict": False,
            }
            self._cache[cache_key] = report
            return report

        employer_tokens = [t for t in _tokens(employer) if len(t) > 2 and t not in {"inc", "llc", "ltd", "limited", "private", "pvt", "corporation", "corp"}]
        title_tokens = [t for t in _tokens(title) if len(t) > 2]
        sources = []
        seen_urls = set()

        for item in results[:self.max_results]:
            url = str(item.get("href") or item.get("url") or "").strip()
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or _same_host(url, posting_url):
                continue
            host = parsed.hostname.lower().removeprefix("www.")
            result_title = str(item.get("title") or "").strip()
            snippet = str(item.get("body") or item.get("snippet") or "").strip()
            haystack = " ".join(_tokens(f"{result_title} {snippet} {url}"))
            employer_match = bool(employer_tokens) and all(token in haystack for token in employer_tokens)
            role_match = bool(title_tokens) and all(token in haystack for token in title_tokens)
            domain_match = bool(
                seeded_domain
                and (host == seeded_domain or host.endswith("." + seeded_domain))
            )
            host_name_match = any(token in " ".join(_tokens(host)) for token in employer_tokens)
            adapter = source_for_url(url)
            official_public_domain = adapter["source_type"] in {"government_domain", "academic_domain"}
            official_like = domain_match or host_name_match or official_public_domain
            corroborates = employer_match and role_match and official_like

            if url in seen_urls:
                continue
            seen_urls.add(url)
            sources.append({
                "url": url,
                "title": result_title,
                "snippet": snippet[:600],
                "host": host,
                "source_adapter": adapter["adapter"],
                "independent_host": True,
                "employer_name_match": employer_match,
                "role_title_match": role_match,
                "official_domain_match": official_like,
                "corroborates_posting": corroborates,
                "evidence_status": "unverified_search_snippet",
            })

        corroborating = [source for source in sources if source["corroborates_posting"]]
        if corroborating:
            status = "independent_match_found"
            summary = "A separate public search result appears to match the employer and role on an employer-like or official domain. The source page still needs direct inspection; this is not an authenticity guarantee."
        elif sources:
            status = "search_leads_found"
            summary = "Search returned separate leads, but none met the conservative employer, role, and domain match checks."
        else:
            status = "no_independent_results"
            summary = "No separate HTTPS search results were available for comparison."

        report = {
            "status": status,
            "query": query,
            "checked_at": checked_at,
            "sources": sources,
            "known_employer_domain": seeded_domain,
            "summary": summary,
            "authenticity_verdict": False,
        }
        self._cache[cache_key] = report
        return report
