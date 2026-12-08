from datetime import datetime, timezone
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from ddgs import DDGS
from app.services.source_adapters import source_for_url


TRACKING_PARAMETERS = {"gclid", "fbclid", "ref", "source"}


def _result_relevance(result: dict) -> int:
    """Prefer concrete vacancy pages before generic institution homepages."""
    title = (result.get("title") or "").casefold()
    snippet = (result.get("snippet") or "").casefold()
    text = f"{title} {snippet}"
    path = urlsplit(result.get("url") or "").path.casefold().strip("/")
    score = 0
    if any(term in title for term in ("internship", "intern", "trainee", "fellowship")):
        score += 6
    elif any(term in snippet for term in ("internship", "intern", "trainee", "fellowship")):
        score += 2
    if any(term in text for term in ("machine learning", "artificial intelligence", "data science", "computer vision")):
        score += 3
    if re.search(r"(?:jobs?|internships?)/(?:view/)?[^/]+", path):
        score += 5
    if not path:
        score -= 5
    if any(term in title for term in ("home", "about us", "portal", "contact")):
        score -= 4
    return score


def normalize_url(url: str) -> str:
    try:
        parsed = urlsplit(url)

        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return ""

        hostname = parsed.hostname.lower()

        if hostname.startswith("www."):
            hostname = hostname[4:]

        parameters = [
            (key, value)
            for key, value in parse_qsl(parsed.query)
            if not key.lower().startswith("utm_")
            and key.lower() not in TRACKING_PARAMETERS
        ]

        return urlunsplit((
            parsed.scheme.lower(),
            hostname,
            parsed.path.rstrip("/") or "/",
            urlencode(parameters),
            ""
        ))

    except Exception:
        return ""


def classify_domain(domain: str) -> dict:
    domain = domain.lower().strip(".")

    if domain.endswith((".gov.in", ".nic.in")):
        return {
            "source_type": "government_domain",
            "official_domain": True,
            "priority": 1
        }

    if domain.endswith((".ac.in", ".edu.in")):
        return {
            "source_type": "academic_domain",
            "official_domain": True,
            "priority": 2
        }

    return {
        "source_type": "other_domain",
        "official_domain": False,
        "priority": 3
    }


def search_internships(
    queries: list[str],
    max_results_per_query: int = 5
) -> dict:

    if not queries:
        raise ValueError("At least one search query is required")

    if not 1 <= max_results_per_query <= 10:
        raise ValueError("max_results_per_query must be between 1 and 10")

    collected_at = datetime.now(timezone.utc).isoformat()

    results_by_url = {}
    query_reports = []
    errors = []

    search_client = DDGS(timeout=15)

    for query_spec in queries:
        if isinstance(query_spec, dict):
            query = str(query_spec.get("query") or "").strip()
            search_type = str(query_spec.get("search_type") or "text").casefold()
            category = query_spec.get("adapter", "planner")
        else:
            query = str(query_spec).strip()
            search_type = "text"
            category = "planner"
        if not query:
            continue

        try:
            if search_type not in {"text", "news"}:
                raise ValueError(f"Unsupported search type: {search_type}")
            search_results = list(getattr(search_client, search_type)(
                query=query,
                region="in-en",
                safesearch="moderate",
                max_results=max_results_per_query,
                backend="auto"
            ))

            if not search_results:
                query_reports.append({
                    "query": query,
                    "adapter": category,
                    "search_type": search_type,
                    "status": "no_results",
                    "result_count": 0
                })
                continue

            query_reports.append({
                "query": query,
                "adapter": category,
                "search_type": search_type,
                "status": "success",
                "result_count": len(search_results)
            })

            for item in search_results:

                if search_type == "news":
                    news_text = f"{item.get('title') or ''} {item.get('body') or ''}".casefold()
                    if not any(term in news_text for term in (
                        "intern", "apprentice", "trainee", "fellowship"
                    )):
                        continue

                normalized_url = normalize_url(item.get("href") or item.get("url") or "")

                if not normalized_url:
                    continue

                domain = urlsplit(normalized_url).hostname or ""
                classification = classify_domain(domain)
                adapter = source_for_url(normalized_url)
                # Prefer the platform adapter's exact classification, while
                # retaining the established government/academic priority.
                if adapter["adapter"] != "web":
                    classification = {
                        "source_type": adapter["source_type"],
                        "official_domain": adapter["source_type"] in {
                            "government_domain", "academic_domain"
                        },
                        "priority": adapter["priority"],
                    }

                if normalized_url in results_by_url:
                    existing = results_by_url[normalized_url]

                    if query not in existing["matched_queries"]:
                        existing["matched_queries"].append(query)
                    if search_type not in existing["matched_search_types"]:
                        existing["matched_search_types"].append(search_type)
                    if category not in existing["matched_query_categories"]:
                        existing["matched_query_categories"].append(category)
                    if not existing.get("published_at") and item.get("date"):
                        existing["published_at"] = item.get("date")
                    if not existing.get("publisher") and item.get("source"):
                        existing["publisher"] = item.get("source")

                    continue

                results_by_url[normalized_url] = {
                    "title": (item.get("title") or "").strip(),
                    "url": normalized_url,
                    "snippet": (item.get("body") or "").strip(),
                    "domain": domain,
                    "source_type": classification["source_type"],
                    "official_domain": classification["official_domain"],
                    "source_priority": classification["priority"],
                    "source_adapter": adapter["adapter"],
                    "original_source_url": normalized_url,
                    "matched_queries": [query],
                    "matched_search_types": [search_type],
                    "matched_query_categories": [category],
                    "published_at": item.get("date"),
                    "publisher": item.get("source"),
                    "collected_at": collected_at,
                    "evidence_status": "unverified_search_result"
                }

        except Exception as error:

            message = str(error)

            if "no results found" in message.lower():
                query_reports.append({
                    "query": query,
                    "adapter": category,
                    "search_type": search_type,
                    "status": "no_results",
                    "result_count": 0
                })
                continue

            query_reports.append({
                "query": query,
                "adapter": category,
                "search_type": search_type,
                "status": "error",
                "result_count": 0
            })

            errors.append({
                "query": query,
                "adapter": category,
                "search_type": search_type,
                "error": message
            })

    results = list(results_by_url.values())

    results.sort(
        key=lambda item: (
            -_result_relevance(item),
            item["source_priority"],
            item["domain"],
            item["title"].lower(),
        )
    )

    source_adapter_counts = {}
    source_type_counts = {}
    for item in results:
        adapter_name = item.get("source_adapter", "web")
        source_type_name = item.get("source_type", "other_domain")
        source_adapter_counts[adapter_name] = source_adapter_counts.get(adapter_name, 0) + 1
        source_type_counts[source_type_name] = source_type_counts.get(source_type_name, 0) + 1

    failed_count = sum(q["status"] == "error" for q in query_reports)
    all_failed = len(query_reports) > 0 and failed_count == len(query_reports) and len(results) == 0

    return {
        "provider": "DDGS",
        "provider_status": "offline_or_unreachable" if all_failed else "live",
        "live_search_used": not all_failed,
        "search_types_used": sorted({q["search_type"] for q in query_reports}),
        "query_categories_used": sorted({q["adapter"] for q in query_reports}),
        "source_adapters_found": source_adapter_counts,
        "source_types_found": source_type_counts,
        "region": "in-en",
        "collected_at": collected_at,
        "queries_executed": len(queries),
        "successful_queries": sum(
            q["status"] == "success" for q in query_reports
        ),
        "empty_queries": sum(
            q["status"] == "no_results" for q in query_reports
        ),
        "failed_queries": failed_count,
        "total_unique_results": len(results),
        "query_reports": query_reports,
        "results": results,
        "errors": errors
    }
