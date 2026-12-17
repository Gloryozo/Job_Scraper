from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .storage import STATUS_OPTIONS, get_jobs, open_database, update_job_tracking


PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Job Search Dashboard</title>
  <style>
    :root { color-scheme: light; font-family: Inter, "Segoe UI", sans-serif; color: #17233b; background: #f3f6fb; }
    * { box-sizing: border-box; }
    body { margin: 0; }
    header { background: #153a69; color: white; padding: 26px clamp(18px, 4vw, 56px); }
    header h1 { margin: 0 0 6px; font-size: 1.65rem; }
    header p { margin: 0; color: #d7e5f7; }
    main { padding: 24px clamp(14px, 3vw, 40px); }
    .toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 16px; }
    .toolbar input, .toolbar select, button { font: inherit; border: 1px solid #cbd5e1; border-radius: 7px; padding: 9px 11px; background: white; color: #17233b; }
    .toolbar input { min-width: min(360px, 100%); flex: 1; }
    button { cursor: pointer; background: #1d5ca8; border-color: #1d5ca8; color: white; }
    button:disabled { opacity: .6; cursor: wait; }
    .external-sites { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 24px; margin: 0 0 18px; padding: 14px 16px; border: 1px solid #dce3ee; border-radius: 9px; background: white; }
    .external-sites h2 { margin: 0 0 3px; font-size: 1rem; }
    .external-sites p { margin: 0; color: #65748a; font-size: .86rem; }
    .site-links { display: flex; flex-wrap: wrap; gap: 10px; }
    .site-links a { display: inline-block; padding: 8px 11px; border: 1px solid #cbd5e1; border-radius: 7px; color: #165ba7; font-weight: 600; text-decoration: none; }
    .site-links a:hover { background: #f0f6ff; }
    #count { color: #52627a; font-size: .94rem; }
    #error { color: #a32020; margin: 12px 0; }
    .table-wrap { overflow: auto; border: 1px solid #dce3ee; border-radius: 9px; background: white; }
    table { border-collapse: separate; border-spacing: 0; width: 100%; min-width: 2240px; font-size: .9rem; }
    th { position: sticky; top: 0; z-index: 1; background: #eaf0f8; color: #35445c; text-align: left; white-space: nowrap; }
    th, td { padding: 11px 12px; border-bottom: 1px solid #e8edf4; vertical-align: top; }
    tbody tr:hover { background: #f8faff; }
    td.title { min-width: 220px; max-width: 310px; font-weight: 650; }
    td.company { min-width: 150px; }
    td.location { min-width: 150px; }
    td.notes { min-width: 230px; }
    td.notes textarea { width: 210px; min-height: 54px; resize: vertical; font: inherit; border: 1px solid #cbd5e1; border-radius: 5px; padding: 6px; }
    td.status { min-width: 145px; }
    td.status select { max-width: 125px; padding: 6px; border: 1px solid #cbd5e1; border-radius: 5px; background: white; }
    td.tags { min-width: 170px; max-width: 250px; }
    .tag { display: inline-block; margin: 0 4px 4px 0; padding: 3px 7px; border-radius: 12px; color: #28527d; background: #e8f2fd; font-size: .78rem; }
    .save { display: block; margin-top: 6px; padding: 5px 8px; font-size: .8rem; }
    a { color: #165ba7; }
    .empty { padding: 34px; text-align: center; color: #65748a; }
    .hint { margin-top: 14px; color: #65748a; font-size: .86rem; }
    @media (max-width: 640px) { header { padding-block: 20px; } main { padding-inline: 10px; } }
  </style>
</head>
<body>
  <header>
    <h1>Job Search Dashboard</h1>
    <p>Review new matches, track applications, and keep notes in your local database.</p>
  </header>
  <main>
    <div class="toolbar">
      <input id="search" type="search" placeholder="Search title, company, location, tags…" aria-label="Search jobs">
      <select id="status-filter" aria-label="Filter by application status">
        <option value="">All statuses</option>
      </select>
      <button id="refresh" type="button">Refresh</button>
      <span id="count" aria-live="polite"></span>
    </div>
    <section class="external-sites" aria-label="External job boards">
      <div>
        <h2>Search popular job sites</h2>
        <p>Open a site to search manually; these listings are not imported into the dashboard.</p>
      </div>
      <nav class="site-links" aria-label="Popular job sites">
        <a href="https://www.linkedin.com/jobs/" target="_blank" rel="noopener noreferrer">LinkedIn Jobs</a>
        <a href="https://www.jobly.fi/tyopaikat" target="_blank" rel="noopener noreferrer">Jobly</a>
        <a href="https://duunitori.fi/tyopaikat" target="_blank" rel="noopener noreferrer">Duunitori</a>
      </nav>
    </section>
    <div id="error" role="alert"></div>
    <div class="table-wrap">
      <table>
        <thead><tr>
          <th>First Seen</th><th>Posted</th><th>Source</th><th>Title</th><th>Company</th>
          <th>Location</th><th>Eligibility</th><th>Type</th><th>Salary</th><th>Tags</th>
          <th>Link</th><th>Status</th><th>Notes</th><th>Application End Date</th><th>Listing Expiry</th>
        </tr></thead>
        <tbody id="jobs"></tbody>
      </table>
      <div id="empty" class="empty" hidden>No jobs yet. Run <code>python -m job_agent</code> to fetch listings.</div>
    </div>
    <p class="hint">Unavailable details are shown as “Not specified”. Status and notes are saved locally; deadlines depend on information published by each source.</p>
  </main>
  <script>
    const statusChoices = ["New", "Interested", "Applied", "Interview", "Offer", "Rejected", "Archived"];
    let allJobs = [];
    function element(tag, className) {
      const node = document.createElement(tag);
      if (className) node.className = className;
      return node;
    }
    function valueOrMissing(value) {
      return value || "Not specified";
    }
    function addCell(row, value, className) {
      const cell = element("td", className);
      cell.textContent = valueOrMissing(value);
      row.append(cell);
      return cell;
    }
    function safeJobLink(url) {
      try {
        const parsed = new URL(url);
        return ["https:", "http:"].includes(parsed.protocol) ? parsed.href : "";
      } catch {
        return "";
      }
    }
    function createRow(job) {
      const row = element("tr");
      addCell(row, job.first_seen_at?.slice(0, 10));
      addCell(row, job.posted_at?.slice(0, 10));
      addCell(row, job.source);
      addCell(row, job.title, "title");
      addCell(row, job.company, "company");
      addCell(row, job.location, "location");
      addCell(row, job.eligibility);
      addCell(row, job.job_type);
      addCell(row, job.salary);
      const tagsCell = element("td", "tags");
      for (const tag of job.tags || []) {
        const badge = element("span", "tag");
        badge.textContent = tag;
        tagsCell.append(badge);
      }
      if (!job.tags?.length) tagsCell.textContent = "Not specified";
      row.append(tagsCell);

      const linkCell = element("td");
      const href = safeJobLink(job.url);
      if (href) {
        const link = element("a");
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Open listing";
        linkCell.append(link);
      } else {
        linkCell.textContent = "Not specified";
      }
      row.append(linkCell);

      const statusCell = element("td", "status");
      const status = element("select");
      status.setAttribute("aria-label", `Status for ${job.title}`);
      for (const choice of statusChoices) {
        const option = element("option");
        option.value = choice;
        option.textContent = choice;
        option.selected = choice === job.status;
        status.append(option);
      }
      statusCell.append(status);
      row.append(statusCell);

      const notesCell = element("td", "notes");
      const notes = element("textarea");
      notes.maxLength = 2000;
      notes.setAttribute("aria-label", `Notes for ${job.title}`);
      notes.value = job.notes || "";
      const save = element("button", "save");
      save.type = "button";
      save.textContent = "Save";
      save.addEventListener("click", async () => {
        save.disabled = true;
        save.textContent = "Saving…";
        try {
          const response = await fetch("/api/jobs", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url: job.url, status: status.value, notes: notes.value })
          });
          if (!response.ok) {
            const result = await response.json();
            throw new Error(result.error || "Could not save changes.");
          }
          job.status = status.value;
          job.notes = notes.value;
          save.textContent = "Saved";
          setTimeout(() => { save.textContent = "Save"; }, 1200);
        } catch (error) {
          document.getElementById("error").textContent = error.message;
          save.textContent = "Retry";
        } finally {
          save.disabled = false;
        }
      });
      notesCell.append(notes, save);
      row.append(notesCell);
      addCell(row, job.application_end_date);
      addCell(row, job.listing_expires_at);
      return row;
    }
    function render() {
      const query = document.getElementById("search").value.trim().toLocaleLowerCase();
      const status = document.getElementById("status-filter").value;
      const filtered = allJobs.filter(job => {
        const searchable = [job.title, job.company, job.location, job.source, ...(job.tags || [])]
          .join(" ").toLocaleLowerCase();
        return (!query || searchable.includes(query)) && (!status || job.status === status);
      });
      const body = document.getElementById("jobs");
      body.replaceChildren(...filtered.map(createRow));
      document.getElementById("count").textContent = `${filtered.length} of ${allJobs.length} jobs`;
      document.getElementById("empty").hidden = filtered.length !== 0;
      document.getElementById("empty").textContent = allJobs.length && !filtered.length
        ? "No jobs match these filters."
        : "No jobs yet. Run python -m job_agent to fetch listings.";
    }
    async function loadJobs() {
      const error = document.getElementById("error");
      error.textContent = "";
      try {
        const response = await fetch("/api/jobs");
        if (!response.ok) throw new Error("Could not load jobs from the local database.");
        const result = await response.json();
        allJobs = result.jobs;
        const filter = document.getElementById("status-filter");
        const selectedStatus = filter.value;
        const allStatuses = element("option");
        allStatuses.value = "";
        allStatuses.textContent = "All statuses";
        const options = [];
        for (const choice of result.statuses) {
          const option = element("option");
          option.value = choice;
          option.textContent = choice;
          options.push(option);
        }
        filter.replaceChildren(allStatuses, ...options);
        filter.value = selectedStatus;
        render();
      } catch (loadError) {
        error.textContent = loadError.message;
      }
    }
    document.getElementById("search").addEventListener("input", render);
    document.getElementById("status-filter").addEventListener("change", render);
    document.getElementById("refresh").addEventListener("click", loadJobs);
    loadJobs();
  </script>
</body>
</html>
"""

MAX_UPDATE_BYTES = 16_384


class JobRequestHandler(BaseHTTPRequestHandler):
    database_path: Path

    def __init__(
        self,
        request: Any,
        client_address: Any,
        server: Any,
        database_path: Path,
    ) -> None:
        self.database_path = database_path
        super().__init__(request, client_address, server)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in {"/", "/index.html"}:
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path != "/api/jobs":
            self._send_json(404, {"error": "Not found."})
            return
        try:
            with closing(open_database(self.database_path)) as connection:
                jobs = get_jobs(connection)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self._send_json(500, {"error": f"Could not read jobs: {exc}"})
            return
        self._send_json(200, {"jobs": jobs, "statuses": STATUS_OPTIONS})

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/jobs":
            self._send_json(404, {"error": "Not found."})
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length."})
            return
        if content_length < 1 or content_length > MAX_UPDATE_BYTES:
            self._send_json(413, {"error": "Request body must be between 1 and 16384 bytes."})
            return
        try:
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "Request body must be a JSON object."})
            return

        url = payload.get("url")
        status = payload.get("status")
        notes = payload.get("notes")
        if (
            not isinstance(url, str)
            or not url.startswith(("https://", "http://"))
            or status not in STATUS_OPTIONS
            or not isinstance(notes, str)
            or len(notes) > 2000
        ):
            self._send_json(400, {"error": "Provide a valid job URL, status, and notes (max 2000 characters)."})
            return
        try:
            with closing(open_database(self.database_path)) as connection:
                updated = update_job_tracking(connection, url, status, notes)
        except (OSError, sqlite3.Error) as exc:
            self._send_json(500, {"error": f"Could not save job changes: {exc}"})
            return
        if not updated:
            self._send_json(404, {"error": "Job not found."})
            return
        self._send_json(200, {"saved": True})


def create_server(database_path: Path, port: int = 8000) -> ThreadingHTTPServer:
    handler = partial(JobRequestHandler, database_path=database_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server


def serve(database_path: Path, port: int = 8000) -> None:
    server = create_server(database_path, port)
    print(f"Job dashboard: http://127.0.0.1:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping job dashboard.")
    finally:
        server.server_close()
