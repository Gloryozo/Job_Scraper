# Daily Job Scraper

A local-first job search tool that checks public job feeds, filters listings against your preferences, and gives you a dashboard to track applications. It uses Python's standard library, SQLite, and no paid API or external AI service.

## Features

- Search job titles and locations you choose; remote, hybrid, on-site, or any work mode.
- Read the public Arbeitnow and Jobicy APIs, employer Greenhouse and Lever boards, and RSS/Atom feeds.
- De-duplicate listings between daily runs and keep a local SQLite history.
- View jobs in a local browser dashboard and update application status and notes.
- Extract published salary, eligibility, job type, tags, application end dates, and listing expiry dates where a source provides them. Missing details are shown as **Not specified**; application deadlines are detected from explicit source fields or clear deadline text.
- Save a dated Markdown digest for new matches.
- Run manually or schedule a daily fetch on Windows or with your operating system's scheduler.

This project reads supported public feeds; it does not search every website on the internet or bypass logins, paywalls, or access controls. Matching is local and deterministic, with no LLM or vector database.

## Quick start

Requirements: Python 3.10 or later.

1. Clone or download this repository, then open a terminal in its folder.
2. Create your private search configuration from the example:

   ```powershell
   Copy-Item config.example.json config.json
   ```

   On macOS/Linux, use `cp config.example.json config.json`.
3. Edit `config.json` with your own job titles, location, work mode, and sources.
4. Fetch jobs:

   ```powershell
   python -m job_agent
   ```
5. Start the dashboard:

   ```powershell
   python -m job_agent --serve
   ```

6. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The dashboard is bound to your own computer (`127.0.0.1`); it is not exposed as a public website. Use `Ctrl+C` in the terminal to stop it. Choose a different port with `python -m job_agent --serve --port 8080`.

## Search configuration

Edit these fields in `config.json`:

```json
{
  "preferences": {
    "job_titles": ["Data analyst", "Business intelligence developer"],
    "location": "Tampere, Finland",
    "work_mode": "Hybrid"
  },
  "sources": {
    "arbeitnow": true,
    "greenhouse_boards": ["employer-board-name"],
    "lever_sites": ["employer-site-name"],
    "rss_feeds": ["https://example.com/jobs/feed.xml"],
    "jobicy": true,
    "jobicy_geo": ["finland"],
    "jobicy_tags": ["software engineer", "backend"]
  }
}
```

`job_titles` must be a non-empty list. `work_mode` must be `Any`, `Remote`, `Hybrid`, or `On-site`. For a city and country such as `Tampere, Finland`, local listings are matched against the city; remote listings are also eligible. Edit the example values to make the search your own.

### Sources

- **Arbeitnow:** enabled by default; public job-board API, no key required.
- **Jobicy:** enabled by default; public remote-jobs API, no key required. It returns listings from the last 7 days and supports location filtering.
- **Greenhouse:** add public board identifiers to `greenhouse_boards`.
- **Lever:** add public site identifiers to `lever_sites`.
- **RSS/Atom:** add public feed URLs to `rss_feeds`.

Employer identifiers are the board/site names used by those services. Each feed can fail independently; failures are reported. A run exits with an error if all configured sources fail. Some job details are not published consistently, so the dashboard leaves unavailable values unspecified.

Set `jobicy_geo` to Jobicy location slugs to filter its remote jobs for your country or region, for example `"jobicy_geo": ["finland"]`. Leave it empty to search the API's general feed. Optionally set `jobicy_tags` to search terms that match your roles, for example `["software engineer", "backend", "qa"]`; Jobicy allows up to 140 characters total. Jobicy asks integrations to credit Jobicy and link each listing to its Jobicy URL; the dashboard does both.

### Popular sites that open manually

The dashboard also links to [LinkedIn Jobs](https://www.linkedin.com/jobs/), [Jobly](https://www.jobly.fi/tyopaikat), and [Duunitori](https://duunitori.fi/tyopaikat) so you can search them directly. These links do not import listings. LinkedIn prohibits automated access without permission, Duunitori disallows general crawlers in its `robots.txt`, and Jobly's public job pages were inaccessible to this app, so the scraper does not attempt to collect their listings.

## Dashboard columns

| Column | Meaning |
| --- | --- |
| First Seen | When this scraper first saved the listing |
| Posted | Posting date reported by the source |
| Source | Feed or employer board |
| Title | Job title |
| Company | Employer name when available, otherwise the source/board name |
| Location | Location reported by the source |
| Eligibility | Eligibility information if published |
| Type | Employment type, such as full-time or contract, if published |
| Salary | Salary or compensation if published |
| Tags | Categories, teams, or tags supplied by the feed |
| Link | Opens the original listing |
| Status | Your tracking status: New, Interested, Applied, Interview, Offer, Rejected, or Archived |
| Notes | Your private notes for the application |
| Application End Date | Explicit application deadline, when available |
| Listing Expiry | Source-reported date the listing may expire; it is not necessarily the application deadline |

Change a status or notes in the table and select **Save**. Those values stay in the local database and are preserved when a listing is refreshed. Verify deadlines and listing expiry dates on the original listing.

## Daily runs and data

On Windows, run `.\install_task.ps1` once to register a Task Scheduler job for 8:00 AM local time. To change the time, edit the `-At` value in that script before running it. The daily task fetches listings; start `python -m job_agent --serve` separately when you want to view the dashboard.

On macOS/Linux, add a cron entry (adjust the folder and Python path):

```cron
0 8 * * * cd /path/to/daily-job-scraper && /usr/bin/python3 -m job_agent
```

Data is stored locally in:

- `data/jobs.sqlite3` — listing history, status, and notes
- `results/YYYY-MM-DD.md` — daily digest of newly matched listings

The local `config.json`, database, and results are git-ignored. Do not commit personal notes or credentials. Start with `config.example.json` when setting up your own copy.

## Tests

No packages need to be installed. Run:

```powershell
python -m unittest discover -s tests -v
```
