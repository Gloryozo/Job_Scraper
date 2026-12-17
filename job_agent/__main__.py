from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

from .config import load_config
from .digest import write_digest
from .matching import match_jobs
from .sources import SourceError, fetch_configured_sources
from .storage import open_database, store_new_matches
from .ui import serve

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Find and save daily job matches.")
    parser.add_argument("--config", type=Path, default=PROJECT_ROOT / "config.json")
    parser.add_argument("--db", type=Path, default=PROJECT_ROOT / "data" / "jobs.sqlite3")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "results")
    parser.add_argument("--serve", action="store_true", help="open the local jobs dashboard")
    parser.add_argument("--port", type=int, default=8000, help="dashboard port (default: 8000)")
    args = parser.parse_args()

    if args.serve:
        try:
            serve(args.db, args.port)
        except (OSError, sqlite3.Error) as exc:
            print(f"Could not start job dashboard: {exc}", file=sys.stderr)
            return 1
        return 0

    try:
        config = load_config(args.config)
        jobs, errors, source_count = fetch_configured_sources(config.sources)
        matches = match_jobs(jobs, config.preferences)
        with closing(open_database(args.db)) as connection:
            new_matches = store_new_matches(connection, matches)
        digest_path = write_digest(new_matches, args.output_dir, date.today())
    except (OSError, sqlite3.Error, ValueError, SourceError) as exc:
        print(f"Job scraper failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"Checked {source_count} source(s), retrieved {len(jobs)} job(s), "
        f"matched {len(matches)}, found {len(new_matches)} new. Digest: {digest_path}"
    )
    for error in errors:
        print(f"Warning: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
