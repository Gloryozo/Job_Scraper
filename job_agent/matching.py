from __future__ import annotations

import re
from dataclasses import dataclass

from .config import Preferences
from .sources import Job


def _canonical_text(value: str) -> str:
    text = value.casefold()
    text = re.sub(r"cyber[\s-]*security|cybercecurity", "cybersecurity", text)
    text = re.sub(r"full[\s-]*stack", "fullstack", text)
    text = re.sub(r"front[\s-]*end", "frontend", text)
    text = re.sub(r"back[\s-]*end", "backend", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _role_matches(job_title: str, preferred_title: str) -> bool:
    title = f" {_canonical_text(job_title)} "
    role = f" {_canonical_text(preferred_title)} "
    return role.strip() in title


def _is_remote(job: Job) -> bool:
    return job.remote or "remote" in f"{job.location} {job.description[:400]}".casefold()


def _location_matches(job: Job, requested_location: str) -> bool:
    if not requested_location or requested_location.casefold() == "anywhere":
        return True
    if _is_remote(job):
        return True
    listing = _canonical_text(job.location)
    primary_location = requested_location.split(",", maxsplit=1)[0].strip()
    requested = _canonical_text(primary_location)
    return bool(requested) and f" {requested} " in f" {listing} "


def _work_mode_matches(job: Job, work_mode: str) -> bool:
    if work_mode == "Any":
        return True
    remote = _is_remote(job)
    text = f"{job.title} {job.location} {job.description[:400]}".casefold()
    hybrid = "hybrid" in text
    if work_mode == "Remote":
        return remote
    if work_mode == "Hybrid":
        return hybrid
    return not remote and not hybrid


@dataclass(frozen=True)
class Match:
    job: Job
    score: int
    matched_roles: tuple[str, ...]
    explanation: str


def match_jobs(jobs: list[Job], preferences: Preferences) -> list[Match]:
    matches = []
    for job in jobs:
        matched_roles = tuple(
            role for role in preferences.job_titles if _role_matches(job.title, role)
        )
        if not matched_roles:
            continue
        if not _location_matches(job, preferences.location):
            continue
        if not _work_mode_matches(job, preferences.work_mode):
            continue

        score = min(70, 50 + 10 * (len(matched_roles) - 1))
        explanation = f"Title matches: {', '.join(matched_roles)}"
        if _is_remote(job):
            score += 20
            explanation += "; remote listing"
        else:
            score += 20
            explanation += f"; location matches {preferences.location}"
        if preferences.work_mode != "Any":
            score += 10
            explanation += f"; work mode matches {preferences.work_mode}"
        matches.append(Match(job, min(score, 100), matched_roles, explanation))
    return sorted(matches, key=lambda match: (-match.score, match.job.title.casefold()))
