from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


@dataclass(frozen=True)
class Preferences:
    job_titles: tuple[str, ...]
    location: str
    work_mode: str


@dataclass(frozen=True)
class Sources:
    arbeitnow: bool
    greenhouse_boards: tuple[str, ...]
    lever_sites: tuple[str, ...]
    rss_feeds: tuple[str, ...]
    jobicy: bool
    jobicy_geo: tuple[str, ...]
    jobicy_tags: tuple[str, ...]


@dataclass(frozen=True)
class AppConfig:
    preferences: Preferences
    sources: Sources


def load_config(path: Path) -> AppConfig:
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read configuration file {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a JSON object.")

    preferences = raw.get("preferences")
    sources = raw.get("sources")
    if not isinstance(preferences, dict) or not isinstance(sources, dict):
        raise ValueError("Configuration must contain 'preferences' and 'sources' objects.")

    job_titles = preferences.get("job_titles")
    location = preferences.get("location")
    work_mode = preferences.get("work_mode")
    if not isinstance(job_titles, list) or not job_titles or not all(
        isinstance(title, str) and title.strip() for title in job_titles
    ):
        raise ValueError("'preferences.job_titles' must be a non-empty list of titles.")
    if not isinstance(location, str) or not location.strip():
        raise ValueError("'preferences.location' must be a non-empty string.")
    if not isinstance(work_mode, str) or work_mode not in {
        "Any",
        "Remote",
        "Hybrid",
        "On-site",
    }:
        raise ValueError("'preferences.work_mode' must be Any, Remote, Hybrid, or On-site.")

    arbeitnow = sources.get("arbeitnow", True)
    greenhouse_boards = sources.get("greenhouse_boards", [])
    lever_sites = sources.get("lever_sites", [])
    rss_feeds = sources.get("rss_feeds", [])
    jobicy = sources.get("jobicy", True)
    jobicy_geo = sources.get("jobicy_geo", [])
    jobicy_tags = sources.get("jobicy_tags", [])
    if not isinstance(arbeitnow, bool):
        raise ValueError("'sources.arbeitnow' must be true or false.")
    if not isinstance(jobicy, bool):
        raise ValueError("'sources.jobicy' must be true or false.")
    for key, entries in (
        ("sources.greenhouse_boards", greenhouse_boards),
        ("sources.lever_sites", lever_sites),
        ("sources.rss_feeds", rss_feeds),
        ("sources.jobicy_geo", jobicy_geo),
        ("sources.jobicy_tags", jobicy_tags),
    ):
        if not isinstance(entries, list) or not all(
            isinstance(entry, str) and entry.strip() for entry in entries
        ):
            raise ValueError(f"'{key}' must be a list of non-empty strings.")
    if any(not re.fullmatch(r"[a-z0-9-]+", geo.casefold()) for geo in jobicy_geo):
        raise ValueError("'sources.jobicy_geo' entries must be lowercase location slugs.")
    if any(len(tag.strip()) < 2 or "," in tag for tag in jobicy_tags):
        raise ValueError(
            "'sources.jobicy_tags' entries must contain at least two characters and no commas."
        )
    if len(",".join(tag.strip() for tag in jobicy_tags)) > 140:
        raise ValueError("'sources.jobicy_tags' must total 140 characters or fewer.")
    for feed in rss_feeds:
        parsed_url = urlparse(feed)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise ValueError("Every 'sources.rss_feeds' entry must be an HTTP(S) URL.")
    if (
        not arbeitnow
        and not greenhouse_boards
        and not lever_sites
        and not rss_feeds
        and not jobicy
    ):
        raise ValueError("Enable at least one source in 'sources'.")

    return AppConfig(
        preferences=Preferences(
            job_titles=tuple(title.strip() for title in job_titles),
            location=location.strip(),
            work_mode=work_mode,
        ),
        sources=Sources(
            arbeitnow=arbeitnow,
            greenhouse_boards=tuple(board.strip() for board in greenhouse_boards),
            lever_sites=tuple(site.strip() for site in lever_sites),
            rss_feeds=tuple(feed.strip() for feed in rss_feeds),
            jobicy=jobicy,
            jobicy_geo=tuple(geo.casefold() for geo in jobicy_geo),
            jobicy_tags=tuple(tag.strip() for tag in jobicy_tags),
        ),
    )
