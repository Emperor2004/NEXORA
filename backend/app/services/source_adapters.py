"""Search adapters for public internship sources.

Adapters express source-specific search constraints while leaving retrieval to
the existing bounded HTTP document service. They do not bypass logins, paywalls,
robots policies, or other access controls.
"""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class SourceAdapter:
    key: str
    label: str
    query_suffix: str
    source_type: str
    priority: int
    search_type: str = "text"

    def build_query(self, intent: str) -> str:
        return f"{intent} {self.query_suffix}".strip()


SOURCE_ADAPTERS = (
    SourceAdapter("government", "Government and NIC portals", 'internship OR "summer internship" OR apprenticeship site:gov.in OR site:nic.in OR site:ncs.gov.in', "government_domain", 1),
    SourceAdapter("government_news", "Government vacancy announcements", 'India government internship applications open site:gov.in OR site:nic.in', "government_domain", 1, "news"),
    SourceAdapter("public_sector", "Public sector and national labs", 'student internship OR apprentice DRDO ISRO CSIR DST BARC C-DAC NIC India', "government_domain", 1),
    SourceAdapter("research", "Research institutions and laboratories", 'research internship India IISc IIT IISER CSIR laboratory applications', "research_institution", 1),
    SourceAdapter("research_news", "Research internship announcements", 'research institute university internship applications India', "research_institution", 1, "news"),
    SourceAdapter("universities", "Universities and academic institutes", 'student internship OR summer research internship site:ac.in OR site:edu.in', "academic_domain", 2),
    SourceAdapter("company_careers", "Employer career pages", 'AI ML internship company careers India jobs', "company_careers", 2),
    SourceAdapter("ats_boards", "Public ATS career boards", 'internship OR intern site:boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com OR site:apply.workable.com', "ats_job_board", 2),
    SourceAdapter("internshala", "Internshala", "AI machine learning internship India site:internshala.com/internship", "job_board", 3),
    SourceAdapter("indeed", "Indeed", "AI machine learning internship India site:in.indeed.com/viewjob OR site:indeed.com/viewjob", "job_board", 3),
    SourceAdapter("unstop", "Unstop", "AI machine learning internship India site:unstop.com/internships", "job_board", 3),
    SourceAdapter("naukri_foundit", "Naukri and Foundit", "AI machine learning internship India site:naukri.com OR site:foundit.in", "job_board", 3),
    SourceAdapter("startup_boards", "Startup and specialist boards", 'AI internship India site:wellfound.com/jobs OR site:cutshort.io OR site:letsintern.com', "job_board", 3),
    SourceAdapter("linkedin", "LinkedIn", "AI machine learning internship India site:linkedin.com/jobs/view", "job_board", 4),
)

_SOURCE_HOSTS = {
    "internshala.com": "internshala",
    "indeed.com": "indeed",
    "unstop.com": "unstop",
    "naukri.com": "naukri",
    "foundit.in": "foundit",
    "wellfound.com": "wellfound",
    "cutshort.io": "cutshort",
    "letsintern.com": "letsintern",
    "linkedin.com": "linkedin",
}

_ATS_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "ashbyhq.com": "ashby",
    "apply.workable.com": "workable",
}


def source_for_url(url: str) -> dict:
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    for suffix, vendor in _ATS_HOSTS.items():
        if host == suffix or host.endswith("." + suffix):
            return {"adapter": vendor, "source_type": "ats_job_board", "priority": 2}
    for suffix, adapter in _SOURCE_HOSTS.items():
        if host == suffix or host.endswith("." + suffix):
            return {"adapter": adapter, "source_type": "job_board", "priority": 3}
    if host.endswith((".gov.in", ".nic.in")):
        return {"adapter": "government", "source_type": "government_domain", "priority": 1}
    if host.endswith((".ac.in", ".edu.in")):
        return {"adapter": "universities", "source_type": "academic_domain", "priority": 2}
    path = urlsplit(url).path.casefold()
    if any(token in path for token in ("/careers", "/career", "/work-with-us", "/jobs/", "/job/")):
        return {"adapter": "company_careers", "source_type": "company_careers", "priority": 2}
    return {"adapter": "web", "source_type": "other_domain", "priority": 3}


def build_source_queries(intent: str, adapters=None) -> list[dict]:
    selected = tuple(adapters or SOURCE_ADAPTERS)
    base = re.sub(r"\s+", " ", (intent or "internship").strip())
    return [
        {"adapter": item.key, "label": item.label, "query": item.build_query(base),
         "source_type": item.source_type, "priority": item.priority,
         "search_type": item.search_type}
        for item in selected
    ]
