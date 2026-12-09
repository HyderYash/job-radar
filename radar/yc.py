"""Public YC engineering listings, enriched from a bounded set of job pages."""

import json
import logging
import re

import httpx
from bs4 import BeautifulSoup

from .models import Lead, date_iso, text, url_clean


BASE = "https://www.ycombinator.com"
LISTINGS = (
    "/jobs/location/gurugram",
    "/jobs/role/software-engineer/india",
    "/jobs/role/software-engineer/remote",
    "/jobs/location/bengaluru",
)
DETAIL_LIMIT = 6
JOB_PATH = re.compile(r"/companies/[\w-]+/jobs/[\w-]+", re.ASCII)
FETCH_ERRORS = (httpx.HTTPError, RuntimeError, ValueError, TypeError, KeyError)
log = logging.getLogger("radar")


async def _page(net, path, key):
    soup = BeautifulSoup(await net.get(BASE + path, as_json=False), "html.parser")
    node = soup.find(attrs={"data-page": True})
    if not node:
        raise ValueError("YC page data missing")
    data = json.loads(node["data-page"])["props"][key]
    if not isinstance(data, list if key == "jobPostings" else dict):
        raise ValueError(f"Unexpected YC {key} data")
    return data, soup


def _location(job):
    location = text(job.get("location"))
    return re.sub(r"\bIN\b", "India", location)


def _eligible(job):
    if not isinstance(job, dict) or job.get("role") != "eng" or job.get("isIncomplete"):
        return False
    if not JOB_PATH.fullmatch(str(job.get("url", ""))):
        return False
    if re.search(r"US citizen(?:ship)?/visa only", str(job.get("visa")), re.I):
        return False
    if re.search(r"junior|senior|graduate student|master|ph\.?d", str(job.get("minSchoolYear")), re.I):
        return False
    if re.match(r"(?:[3-9]|\d{2,})\+? years", str(job.get("minExperience"))):
        return False
    title = text(job.get("title"))
    if not title or re.search(r"\b(senior|sr|staff|principal|director|lead|manager)\b", title, re.I):
        return False
    return bool(re.search(r"\b(India|Pune|Bengaluru|Bangalore|Gurugram|worldwide|anywhere)\b|^remote$",
                          _location(job), re.I))


def _priority(job):
    return (
        job.get("type") == "Internship",
        bool(re.search(r"Remote \(India\)|worldwide|anywhere|Pune", _location(job), re.I)),
        bool(job.get("salaryRange")),
        bool(job.get("skills")),
    )


def _posted(soup):
    # YC's listing age is rounded. Only use an explicit posting timestamp.
    for node in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(node.get_text())
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return date_iso(data.get("datePosted"))
    return ""


def _lead(job, soup):
    description = str(job.get("description") or "")
    instructions = str(job.get("interview_process") or "")
    lead = Lead(
        title=text(job["title"]), url=BASE + job["url"], source="Y Combinator",
        company=text(job.get("companyName")), location=_location(job),
        description=text([job.get("skills"), job.get("minExperience"), description, instructions]),
        salary=text(job.get("salaryRange")), employment_type=text(job.get("type")),
        posted=_posted(soup), origin="feed",
    )
    # Keep employer-provided application links as evidence. Only YC is fetched.
    match = re.search(r"\bapply\b[^\n]{0,65}?(https://[^\s<>()\[\]*]+)", description + "\n" + instructions, re.I)
    if match:
        url = url_clean(match.group(1).rstrip(".,;:"))
        if url:
            lead.evidence.append({"type": "application instructions", "url": url})
    return lead


async def yc_jobs(net):
    candidates = {}
    listings_read = 0
    for path in LISTINGS:
        try:
            rows, _ = await _page(net, path, "jobPostings")
        except FETCH_ERRORS as exc:
            log.warning("YC listing %s unavailable: %s", path, exc)
            continue
        listings_read += 1
        for job in rows:
            if _eligible(job):
                candidates[job["url"]] = job
    if not listings_read:
        raise ValueError("No YC listing pages could be read")

    jobs = []
    details_read = 0
    ranked = sorted(candidates.values(), key=_priority, reverse=True)
    for summary in ranked[:DETAIL_LIMIT]:
        path = summary["url"]
        try:
            job, soup = await _page(net, path, "job")
            if job.get("url") != path:
                raise ValueError("YC job URL mismatch")
            details_read += 1
            if _eligible(job) and job.get("description"):
                jobs.append(_lead(job, soup))
        except FETCH_ERRORS as exc:
            log.warning("YC job %s unavailable: %s", path, exc)
    if candidates and not details_read:
        raise ValueError("No shortlisted YC job pages could be read")
    return jobs
