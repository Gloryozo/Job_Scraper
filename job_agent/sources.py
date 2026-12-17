from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from typing import Any
from xml.etree import ElementTree

from .config import Sources

TIMEOUT_SECONDS = 20
USER_AGENT = "JobScraper/0.1 (public job listing reader)"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
JOBICY_URL = "https://jobicy.com/api/jobs"


@dataclass(frozen=True)
class Job:
    title: str
    company: str
    location: str
    url: str
    description: str
    source: str
    posted_at: str = ""
    remote: bool = False
    eligibility: str = ""
    job_type: str = ""
    salary: str = ""
    tags: tuple[str, ...] = ()
    application_end_date: str = ""
    listing_expires_at: str = ""


class SourceError(Exception):
    """An expected error while retrieving or decoding a configured job source."""


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden_depth += 1
        elif tag in {"p", "div", "br", "li", "h1", "h2", "h3"} and not self.hidden_depth:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag in {"p", "div", "br", "li"} and not self.hidden_depth:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def clean_html(value: Any) -> str:
    if not isinstance(value, str) or not value:
        return ""
    parser = _TextExtractor()
    parser.feed(value)
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def _remote_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return isinstance(value, str) and value.strip().casefold() in {"true", "yes", "remote"}


def _request_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError(f"{url}: {exc}") from exc


def _request_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError) as exc:
        raise SourceError(f"{url}: {exc}") from exc


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _values(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value.strip(),) if value.strip() else ()
    if isinstance(value, list):
        values = []
        for item in value:
            text = _string(item)
            if isinstance(item, dict):
                text = _string(item.get("name"))
            if text:
                values.append(text)
        return tuple(values)
    return ()


def _scalar(value: Any) -> str:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return str(value).strip()
    return ""


def _salary(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        parts = [
            _scalar(value.get(key))
            for key in ("currency", "min", "minimum", "max", "maximum", "interval", "unit")
        ]
        return " ".join(part for part in parts if part)
    return ""


def _normalize_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass

    formats = (
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%B %d %Y",
        "%b %d %Y",
    )
    for date_format in formats:
        try:
            return datetime.strptime(value, date_format).date().isoformat()
        except ValueError:
            continue
    return ""


_DATE_PATTERN = re.compile(
    r"\b(?:"
    r"\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}[./-]\d{1,2}[./-]\d{4}"
    r"|\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}"
    r"|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}"
    r")\b",
    re.IGNORECASE,
)


def _application_end_date(value: Any, description: str) -> str:
    direct_value = _normalize_date(_string(value))
    if direct_value:
        return direct_value
    marker = re.search(
        r"(?:application\s+(?:deadline|closing date|closes?)|"
        r"applications?\s+(?:close|are due)|"
        r"apply\s+(?:by|before)|closing\s+date)"
        r"\s*(?:is|on|by|:|-)?\s*([^.;\n]{0,80})",
        description,
        re.IGNORECASE,
    )
    if marker:
        date_match = _DATE_PATTERN.search(marker.group(1))
        if date_match:
            return _normalize_date(date_match.group(0))
    return ""


def parse_arbeitnow(payload: Any) -> list[Job]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise SourceError("Arbeitnow returned an unexpected response format.")
    jobs = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        url = _string(item.get("url"))
        title = _string(item.get("title"))
        if not url or not title:
            continue
        description = clean_html(item.get("description"))
        raw_tags = _values(item.get("tags"))
        job_types = _values(item.get("job_types"))
        salary = _salary(item.get("salary"))
        if not salary:
            salary_values = [
                _scalar(item.get(key))
                for key in ("salary_currency", "salary_min", "salary_max")
                if item.get(key) is not None
            ]
            salary = " - ".join(value for value in salary_values if value)
        jobs.append(
            Job(
                title=title,
                company=_string(item.get("company_name")) or "Unknown company",
                location=_string(item.get("location")),
                url=url,
                description=description,
                source="Arbeitnow",
                posted_at=_string(item.get("created_at")),
                remote=_remote_flag(item.get("remote")),
                eligibility=_string(item.get("eligibility")),
                job_type=", ".join(job_types),
                salary=salary,
                tags=raw_tags,
                application_end_date=_application_end_date(
                    item.get("application_end_date") or item.get("application_deadline"),
                    description,
                ),
            )
        )
    return jobs


def _parse_greenhouse(payload: Any, board: str) -> list[Job]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SourceError(f"Greenhouse board '{board}' returned an unexpected response format.")
    jobs = []
    for item in payload["jobs"]:
        if not isinstance(item, dict):
            continue
        title = _string(item.get("title"))
        absolute_url = _string(item.get("absolute_url"))
        if not title or not absolute_url:
            continue
        departments = item.get("departments")
        department = (
            ", ".join(_string(value.get("name")) for value in departments if isinstance(value, dict))
            if isinstance(departments, list)
            else ""
        )
        location = item.get("location")
        location_name = _string(location.get("name")) if isinstance(location, dict) else ""
        description = clean_html(item.get("content"))
        job_type = _string(item.get("employment_type") or item.get("type"))
        department_tags = _values(departments)
        jobs.append(
            Job(
                title=title,
                company=board,
                location=location_name,
                url=absolute_url,
                description=description,
                source=f"Greenhouse:{board}",
                posted_at=_string(item.get("updated_at")),
                eligibility=_string(item.get("eligibility")),
                job_type=job_type,
                salary=_salary(item.get("salary") or item.get("pay_transparency")),
                tags=department_tags,
                application_end_date=_application_end_date(
                    item.get("application_end_date") or item.get("application_deadline"),
                    description,
                ),
            )
        )
    return jobs


def _parse_lever(payload: Any, site: str) -> list[Job]:
    if not isinstance(payload, list):
        raise SourceError(f"Lever site '{site}' returned an unexpected response format.")
    jobs = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        categories = item.get("categories")
        categories = categories if isinstance(categories, dict) else {}
        title = _string(item.get("text"))
        url = _string(item.get("hostedUrl"))
        if not title or not url:
            continue
        description = clean_html(item.get("description"))
        tags = tuple(
            value
            for key in ("team", "department")
            for value in _values(categories.get(key))
        )
        jobs.append(
            Job(
                title=title,
                company=site,
                location=_string(categories.get("location")),
                url=url,
                description=description,
                source=f"Lever:{site}",
                posted_at=_string(item.get("createdAt")),
                remote="remote" in _string(categories.get("workplaceType")).casefold(),
                eligibility=_string(categories.get("eligibility")),
                job_type=_string(categories.get("commitment")),
                salary=_salary(item.get("salaryRange") or item.get("salary")),
                tags=tags,
                application_end_date=_application_end_date(
                    item.get("applicationEndDate") or item.get("deadline"),
                    description,
                ),
            )
        )
    return jobs


def parse_jobicy(payload: Any) -> list[Job]:
    if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
        raise SourceError("Jobicy returned an unexpected response format.")
    jobs = []
    for item in payload["jobs"]:
        if not isinstance(item, dict):
            continue
        title = _string(item.get("jobTitle"))
        url = _string(item.get("url"))
        if not title or not url:
            continue
        description = clean_html(item.get("jobDescription") or item.get("jobExcerpt"))
        salary_min = _scalar(item.get("salaryMin"))
        salary_max = _scalar(item.get("salaryMax"))
        salary_range = "-".join(value for value in (salary_min, salary_max) if value)
        salary = " ".join(
            part
            for part in (
                _string(item.get("salaryCurrency")),
                salary_range,
                _string(item.get("salaryPeriod")),
            )
            if part
        )
        jobs.append(
            Job(
                title=title,
                company=_string(item.get("companyName")) or "Unknown company",
                location=_string(item.get("jobGeo")),
                url=url,
                description=description,
                source="Jobicy",
                posted_at=_string(item.get("pubDate")),
                remote=True,
                eligibility=_string(item.get("jobGeo")),
                job_type=", ".join(_values(item.get("jobType"))),
                salary=salary,
                tags=_values(item.get("jobIndustry")),
                application_end_date=_application_end_date(
                    item.get("applicationDeadline"),
                    description,
                ),
                listing_expires_at=_normalize_date(_string(item.get("expiryDate"))),
            )
        )
    return jobs


def parse_rss_feed(payload: str, feed_url: str) -> list[Job]:
    try:
        root = ElementTree.fromstring(payload)
    except ElementTree.ParseError as exc:
        raise SourceError(f"RSS/Atom feed '{feed_url}' returned invalid XML: {exc}") from exc

    def local_name(tag: str) -> str:
        return tag.rsplit("}", maxsplit=1)[-1].casefold()

    entries = [
        element for element in root.iter()
        if local_name(element.tag) in {"item", "entry"}
    ]
    host = urllib.parse.urlparse(feed_url).hostname or feed_url
    jobs = []
    for entry in entries:
        fields: dict[str, list[str]] = {}
        links: list[str] = []
        for child in entry:
            name = local_name(child.tag)
            text = _string("".join(child.itertext()))
            if name == "link":
                link = _string(child.attrib.get("href")) or text
                if link:
                    links.append(link)
            elif text:
                fields.setdefault(name, []).append(text)
        title = next(iter(fields.get("title", [])), "")
        url = next(iter(links), "")
        if not title or not url:
            continue
        location = next(
            (
                value
                for name in ("location", "joblocation", "city", "region")
                for value in fields.get(name, [])
            ),
            "",
        )
        description = next(
            iter(fields.get("description", [])),
            next(iter(fields.get("summary", [])), next(iter(fields.get("content", [])), "")),
        )
        posted_at = next(
            iter(fields.get("pubdate", [])),
            next(iter(fields.get("published", [])), next(iter(fields.get("updated", [])), "")),
        )
        remote = _remote_flag(location) or _remote_flag(
            " ".join(fields.get("category", []))
        )
        tags = tuple(dict.fromkeys(fields.get("category", [])))
        jobs.append(
            Job(
                title=title,
                company=next(iter(fields.get("company", [])), host),
                location=location,
                url=urllib.parse.urljoin(feed_url, url),
                description=clean_html(description),
                source=f"RSS:{host}",
                posted_at=posted_at or str(datetime.now().date()),
                remote=remote,
                eligibility=next(iter(fields.get("eligibility", [])), ""),
                job_type=next(
                    iter(fields.get("jobtype", [])),
                    next(iter(fields.get("employment_type", [])), next(iter(fields.get("type", [])), "")),
                ),
                salary=next(
                    iter(fields.get("salary", [])),
                    next(iter(fields.get("salaryrange", [])), next(iter(fields.get("compensation", [])), "")),
                ),
                tags=tags,
                application_end_date=_application_end_date(
                    next(
                        iter(fields.get("applicationdeadline", [])),
                        next(iter(fields.get("deadline", [])), ""),
                    ),
                    clean_html(description),
                ),
            )
        )
    return jobs


def _safe_board_name(board: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", board):
        raise SourceError(f"Invalid Greenhouse board name: {board!r}")
    return board


def _safe_lever_site(site: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", site):
        raise SourceError(f"Invalid Lever site name: {site!r}")
    return site


def fetch_configured_sources(sources: Sources) -> tuple[list[Job], list[str], int]:
    jobs: list[Job] = []
    errors: list[str] = []
    successful_sources = 0

    if sources.arbeitnow:
        try:
            payload = _request_json(ARBEITNOW_URL)
            jobs.extend(parse_arbeitnow(payload))
            successful_sources += 1
        except SourceError as exc:
            errors.append(f"Arbeitnow: {exc}")

    for board in sources.greenhouse_boards:
        try:
            board = _safe_board_name(board)
            url = f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(board)}/jobs?content=true"
            jobs.extend(_parse_greenhouse(_request_json(url), board))
            successful_sources += 1
        except SourceError as exc:
            errors.append(str(exc))

    for site in sources.lever_sites:
        try:
            site = _safe_lever_site(site)
            url = f"https://api.lever.co/v0/postings/{urllib.parse.quote(site)}?mode=json"
            jobs.extend(_parse_lever(_request_json(url), site))
            successful_sources += 1
        except SourceError as exc:
            errors.append(str(exc))

    for feed_url in sources.rss_feeds:
        try:
            jobs.extend(parse_rss_feed(_request_text(feed_url), feed_url))
            successful_sources += 1
        except SourceError as exc:
            errors.append(f"RSS feed: {exc}")

    if sources.jobicy:
        params = {"count": "100"}
        if sources.jobicy_geo:
            params["geo"] = ",".join(sources.jobicy_geo)
        if sources.jobicy_tags:
            params["tag"] = ",".join(sources.jobicy_tags)
        url = f"{JOBICY_URL}?{urllib.parse.urlencode(params)}"
        try:
            jobs.extend(parse_jobicy(_request_json(url)))
            successful_sources += 1
        except SourceError as exc:
            errors.append(f"Jobicy: {exc}")

    if successful_sources == 0:
        detail = "; ".join(errors) or "No sources were configured."
        raise SourceError(f"All configured job sources failed: {detail}")
    return jobs, errors, successful_sources
