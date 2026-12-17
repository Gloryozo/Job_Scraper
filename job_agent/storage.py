from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .matching import Match

STATUS_OPTIONS = (
    "New",
    "Interested",
    "Applied",
    "Interview",
    "Offer",
    "Rejected",
    "Archived",
)


def open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT NOT NULL,
            description TEXT NOT NULL,
            source TEXT NOT NULL,
            posted_at TEXT NOT NULL,
            score INTEGER NOT NULL,
            matched_roles TEXT NOT NULL,
            explanation TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            eligibility TEXT NOT NULL DEFAULT '',
            job_type TEXT NOT NULL DEFAULT '',
            salary TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '[]',
            application_end_date TEXT NOT NULL DEFAULT '',
            listing_expires_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'New',
            notes TEXT NOT NULL DEFAULT ''
        )
        """
    )
    existing_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(jobs)").fetchall()
    }
    new_columns = {
        "eligibility": "TEXT NOT NULL DEFAULT ''",
        "job_type": "TEXT NOT NULL DEFAULT ''",
        "salary": "TEXT NOT NULL DEFAULT ''",
        "tags": "TEXT NOT NULL DEFAULT '[]'",
        "application_end_date": "TEXT NOT NULL DEFAULT ''",
        "listing_expires_at": "TEXT NOT NULL DEFAULT ''",
        "status": "TEXT NOT NULL DEFAULT 'New'",
        "notes": "TEXT NOT NULL DEFAULT ''",
    }
    for column, definition in new_columns.items():
        if column not in existing_columns:
            connection.execute(f"ALTER TABLE jobs ADD COLUMN {column} {definition}")
    connection.execute(
        """
        UPDATE jobs
        SET listing_expires_at = application_end_date, application_end_date = ''
        WHERE source = 'Jobicy'
          AND listing_expires_at = ''
          AND application_end_date <> ''
        """
    )
    return connection


def store_new_matches(connection: sqlite3.Connection, matches: list[Match]) -> list[Match]:
    now = datetime.now(timezone.utc).isoformat()
    new_matches: list[Match] = []
    with connection:
        for match in matches:
            job = match.job
            existing = connection.execute(
                "SELECT 1 FROM jobs WHERE url = ?",
                (job.url,),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO jobs (
                    url, title, company, location, description, source, posted_at,
                    score, matched_roles, explanation, first_seen_at, eligibility,
                    job_type, salary, tags, application_end_date, listing_expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    title = excluded.title,
                    company = excluded.company,
                    location = excluded.location,
                    description = excluded.description,
                    source = excluded.source,
                    posted_at = excluded.posted_at,
                    score = excluded.score,
                    matched_roles = excluded.matched_roles,
                    explanation = excluded.explanation,
                    eligibility = excluded.eligibility,
                    job_type = excluded.job_type,
                    salary = excluded.salary,
                    tags = excluded.tags,
                    application_end_date = excluded.application_end_date,
                    listing_expires_at = excluded.listing_expires_at
                """,
                (
                    job.url,
                    job.title,
                    job.company,
                    job.location,
                    job.description,
                    job.source,
                    job.posted_at,
                    match.score,
                    ", ".join(match.matched_roles),
                    match.explanation,
                    now,
                    job.eligibility,
                    job.job_type,
                    job.salary,
                    json.dumps(job.tags, ensure_ascii=False),
                    job.application_end_date,
                    job.listing_expires_at,
                ),
            )
            if existing is None:
                new_matches.append(match)
    return new_matches


def get_jobs(connection: sqlite3.Connection) -> list[dict[str, object]]:
    rows = connection.execute(
        """
        SELECT url, title, company, location, source, posted_at, first_seen_at,
               eligibility, job_type, salary, tags, application_end_date,
               listing_expires_at, status, notes
               , listing_expires_at
        FROM jobs
        ORDER BY first_seen_at DESC, title COLLATE NOCASE
        """
    ).fetchall()
    jobs = []
    for row in rows:
        jobs.append(
            {
                "url": row[0],
                "title": row[1],
                "company": row[2],
                "location": row[3],
                "source": row[4],
                "posted_at": row[5],
                "first_seen_at": row[6],
                "eligibility": row[7],
                "job_type": row[8],
                "salary": row[9],
                "tags": json.loads(row[10]),
                "application_end_date": row[11],
                "listing_expires_at": row[12],
                "status": row[13],
                "notes": row[14],
            }
        )
    return jobs


def update_job_tracking(
    connection: sqlite3.Connection,
    url: str,
    status: str,
    notes: str,
) -> bool:
    with connection:
        cursor = connection.execute(
            "UPDATE jobs SET status = ?, notes = ? WHERE url = ?",
            (status, notes, url),
        )
    return cursor.rowcount > 0
