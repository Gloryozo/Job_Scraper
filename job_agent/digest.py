from __future__ import annotations

from datetime import date
from pathlib import Path

from .matching import Match


def write_digest(matches: list[Match], output_dir: Path, run_date: date) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{run_date.isoformat()}.md"
    if not matches and path.exists():
        return path
    lines = [f"# Daily job matches — {run_date.isoformat()}", ""]
    if not matches:
        lines.extend(["No new matching jobs found today.", ""])
    else:
        lines.extend([f"Found **{len(matches)}** new matching job(s).", ""])
        for match in matches:
            job = match.job
            lines.extend(
                [
                    f"## [{job.title}]({job.url})",
                    "",
                    f"- **Company:** {job.company}",
                    f"- **Location:** {job.location or 'Not specified'}",
                    f"- **Source:** {job.source}",
                    f"- **Match:** {match.explanation} (score {match.score}/100)",
                ]
            )
            if job.posted_at:
                lines.append(f"- **Posted:** {job.posted_at}")
            if job.application_end_date:
                lines.append(f"- **Application end date:** {job.application_end_date}")
            if job.listing_expires_at:
                lines.append(f"- **Listing expiry:** {job.listing_expires_at}")
            if job.description:
                excerpt = job.description[:360].rsplit(" ", 1)[0]
                lines.extend(["", f"> {excerpt}"])
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
