from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from job_agent.config import Preferences
from job_agent.digest import write_digest
from job_agent.matching import match_jobs
from job_agent.sources import Job, parse_arbeitnow, parse_jobicy, parse_rss_feed
from job_agent.storage import get_jobs, open_database, store_new_matches, update_job_tracking
from job_agent.ui import create_server


class MatchingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.preferences = Preferences(
            job_titles=("Fullstack developer", "Cybersecurity analyst"),
            location="Oulu, Finland",
            work_mode="Any",
        )

    def test_matches_title_variants_and_remote_listings(self) -> None:
        job = Job(
            title="Full-Stack Developer",
            company="Example",
            location="Remote - Europe",
            url="https://example.test/jobs/1",
            description="Build product features.",
            source="test",
            remote=True,
        )
        matches = match_jobs([job], self.preferences)
        self.assertEqual(len(matches), 1)
        self.assertIn("Fullstack developer", matches[0].matched_roles)

    def test_rejects_unrelated_or_wrong_location_jobs(self) -> None:
        jobs = [
            Job("Product Designer", "A", "Oulu, Finland", "https://a.test/1", "", "test"),
            Job("Cyber Security Analyst", "B", "Helsinki, Finland", "https://b.test/1", "", "test"),
        ]
        self.assertEqual(match_jobs(jobs, self.preferences), [])

    def test_accepts_local_job_and_normalizes_typo_alias(self) -> None:
        job = Job(
            "Cyber Security Analyst",
            "Example",
            "Oulu, Finland",
            "https://example.test/jobs/2",
            "",
            "test",
        )
        preferences = Preferences(("Cybercecurity analyst",), "Oulu, Finland", "Any")
        self.assertEqual(len(match_jobs([job], preferences)), 1)


class SourceAndStorageTests(unittest.TestCase):
    def test_parses_public_arbeitnow_payload(self) -> None:
        jobs = parse_arbeitnow(
            {
                "data": [
                    {
                        "title": "QA Engineer",
                        "company_name": "Example",
                        "location": "Oulu, Finland",
                        "url": "https://example.test/qa",
                        "description": (
                            "<p>Automate <b>tests</b>.</p>"
                            "<p>Application deadline: 31 Dec 2026.</p>"
                            "<script>hidden</script>"
                        ),
                        "created_at": "2026-12-17",
                        "remote": False,
                        "tags": ["QA", "Automation"],
                        "job_types": ["Full-time"],
                        "salary_min": 4000,
                        "salary_max": 5000,
                        "salary_currency": "EUR",
                        "eligibility": "EU work permit",
                    }
                ]
            }
        )
        self.assertEqual(len(jobs), 1)
        self.assertIn("Automate tests.", jobs[0].description)
        self.assertNotIn("hidden", jobs[0].description)
        self.assertEqual(jobs[0].application_end_date, "2026-12-31")
        self.assertEqual(jobs[0].tags, ("QA", "Automation"))
        self.assertEqual(jobs[0].job_type, "Full-time")
        self.assertEqual(jobs[0].salary, "EUR - 4000 - 5000")
        self.assertEqual(jobs[0].eligibility, "EU work permit")

    def test_parses_rss_and_atom_entries(self) -> None:
        payload = """<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>QA Engineer</title>
            <link href="/jobs/qa" />
            <location>Oulu, Finland</location>
            <summary>Test products remotely.</summary>
            <updated>2026-12-17</updated>
          </entry>
        </feed>"""
        jobs = parse_rss_feed(payload, "https://example.test/feed.xml")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].url, "https://example.test/jobs/qa")
        self.assertEqual(jobs[0].location, "Oulu, Finland")

    def test_parses_jobicy_remote_jobs_with_source_details(self) -> None:
        jobs = parse_jobicy(
            {
                "jobs": [
                    {
                        "jobTitle": "Backend Software Engineer",
                        "companyName": "Example",
                        "jobGeo": "Europe",
                        "url": "https://jobicy.com/jobs/123",
                        "jobDescription": "<p>Build APIs. Apply by 28 Dec 2026.</p>",
                        "jobType": ["Full-Time"],
                        "jobIndustry": ["Software Engineering"],
                        "salaryMin": 50000,
                        "salaryMax": 70000,
                        "salaryCurrency": "EUR",
                        "salaryPeriod": "yearly",
                        "pubDate": "2026-12-16T10:00:00+00:00",
                        "expiryDate": "2026-12-30",
                    }
                ]
            }
        )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].source, "Jobicy")
        self.assertTrue(jobs[0].remote)
        self.assertEqual(jobs[0].eligibility, "Europe")
        self.assertEqual(jobs[0].salary, "EUR 50000-70000 yearly")
        self.assertEqual(jobs[0].application_end_date, "2026-12-28")
        self.assertEqual(jobs[0].listing_expires_at, "2026-12-30")

    def test_database_deduplicates_listing_urls(self) -> None:
        job = Job(
            "Fullstack Developer",
            "Example",
            "Oulu, Finland",
            "https://example.test/jobs/3",
            "",
            "test",
            eligibility="EU work permit",
            job_type="Full-time",
            salary="EUR 4000-5000",
            tags=("Python", "QA"),
            application_end_date="2026-12-31",
        )
        match = match_jobs(
            [job], Preferences(("Fullstack developer",), "Oulu, Finland", "Any")
        )[0]
        with tempfile.TemporaryDirectory() as temporary_directory:
            with closing(open_database(Path(temporary_directory) / "jobs.sqlite3")) as connection:
                self.assertEqual(len(store_new_matches(connection, [match])), 1)
                self.assertEqual(len(store_new_matches(connection, [match])), 0)
                self.assertTrue(
                    update_job_tracking(
                        connection, job.url, "Applied", "Follow up next week"
                    )
                )
                stored = get_jobs(connection)[0]
                self.assertEqual(stored["status"], "Applied")
                self.assertEqual(stored["notes"], "Follow up next week")
                self.assertEqual(stored["tags"], ["Python", "QA"])
                self.assertEqual(stored["application_end_date"], "2026-12-31")
                self.assertEqual(stored["listing_expires_at"], "")

    def test_migrates_legacy_database(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute(
                """
                CREATE TABLE jobs (
                    url TEXT PRIMARY KEY, title TEXT NOT NULL, company TEXT NOT NULL,
                    location TEXT NOT NULL, description TEXT NOT NULL, source TEXT NOT NULL,
                    posted_at TEXT NOT NULL, score INTEGER NOT NULL,
                    matched_roles TEXT NOT NULL, explanation TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL, eligibility TEXT NOT NULL DEFAULT '',
                    job_type TEXT NOT NULL DEFAULT '', salary TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '[]',
                    application_end_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'New', notes TEXT NOT NULL DEFAULT ''
                )
                """
            )
            connection.execute(
                """
                INSERT INTO jobs (
                    url, title, company, location, description, source, posted_at,
                    score, matched_roles, explanation, first_seen_at, application_end_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "https://jobicy.com/jobs/old",
                    "Engineer",
                    "Example",
                    "Europe",
                    "",
                    "Jobicy",
                    "",
                    70,
                    "Software engineer",
                    "matched",
                    "2026-12-17T08:00:00+00:00",
                    "2026-12-30",
                ),
            )
            connection.commit()
            connection.close()

            with closing(open_database(path)) as migrated:
                columns = {
                    row[1] for row in migrated.execute("PRAGMA table_info(jobs)").fetchall()
                }
                self.assertIn("application_end_date", columns)
                self.assertIn("listing_expires_at", columns)
                self.assertIn("status", columns)
                self.assertIn("notes", columns)
                stored = get_jobs(migrated)[0]
                self.assertEqual(stored["application_end_date"], "")
                self.assertEqual(stored["listing_expires_at"], "2026-12-30")

    def test_digest_keeps_matches_when_rerun_with_no_new_jobs(self) -> None:
        job = Job(
            "Backend Developer",
            "Example",
            "Oulu, Finland",
            "https://example.test/jobs/digest",
            "",
            "test",
        )
        match = match_jobs(
            [job], Preferences(("Backend developer",), "Oulu, Finland", "Any")
        )[0]
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = write_digest([match], Path(temporary_directory), date(2026, 12, 17))
            write_digest([], Path(temporary_directory), date(2026, 12, 17))
            self.assertIn("Backend Developer", path.read_text(encoding="utf-8"))

    def test_dashboard_api_lists_jobs_and_saves_application_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "jobs.sqlite3"
            job = Job(
                "Backend Developer",
                "Example",
                "Oulu, Finland",
                "https://example.test/jobs/4",
                "",
                "test",
            )
            match = match_jobs(
                [job], Preferences(("Backend developer",), "Oulu, Finland", "Any")
            )[0]
            with closing(open_database(database_path)) as connection:
                store_new_matches(connection, [match])

            server = create_server(database_path, port=0)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            base_url = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(f"{base_url}/api/jobs") as response:
                    listing = json.loads(response.read().decode("utf-8"))
                self.assertEqual(listing["jobs"][0]["title"], "Backend Developer")
                with urlopen(base_url) as response:
                    dashboard = response.read().decode("utf-8")
                self.assertIn("Application End Date", dashboard)
                self.assertIn("https://www.linkedin.com/jobs/", dashboard)
                self.assertIn("https://www.jobly.fi/tyopaikat", dashboard)
                self.assertIn("https://duunitori.fi/tyopaikat", dashboard)

                payload = json.dumps(
                    {
                        "url": job.url,
                        "status": "Interview",
                        "notes": "Prepare technical examples",
                    }
                ).encode("utf-8")
                request = Request(
                    f"{base_url}/api/jobs",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request) as response:
                    self.assertEqual(response.status, 200)
                with closing(open_database(database_path)) as connection:
                    stored = get_jobs(connection)[0]
                self.assertEqual(stored["status"], "Interview")
                self.assertEqual(stored["notes"], "Prepare technical examples")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
