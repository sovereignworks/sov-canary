"""Standalone HTML report of changes in HQ attention."""

from collections import Counter
from html import escape

from .changes import changes
from .project import project
from .styles import STYLE


_LABELS = {
    "groups": "Placement",
    "title": "Title",
    "owner": "Owner",
    "next_actor": "Next actor",
    "next_action": "Next action",
    "due": "Due date",
    "deadline": "Deadline",
    "priority": "Priority",
    "status": "Status",
    "waits": "Open waits",
}


def _text(value):
    return escape(str(value), quote=True)


def _current_details(row):
    groups = row["groups"]
    placements = []
    if "overdue" in groups:
        placements.append("Mark decision (overdue)")
    elif "action" in groups:
        placements.append("Mark decision")
    if "notice" in groups:
        placements.append("Mark informational notice")
    if "hq" in groups:
        placements.append("HQ work")
    if "follow" in groups:
        placements.append("HQ follow-up")

    parts = [f'<p class="lane">{" · ".join(placements)}</p>']
    for field in ("next_actor", "next_action", "due", "deadline"):
        value = row[field]
        if value is None or not str(value).strip():
            if field in ("due", "deadline"):
                continue
            value = "Not set"
        parts.append(f"<p>{_LABELS[field]}: {_text(value)}</p>")
    return "\n".join(parts)


def _article(change, rows):
    slug = _text(change["slug"])
    kind = change["kind"]
    if kind == "left":
        heading = slug
        detail = "<p>Absence from attention does not mean the matter is closed.</p>"
    else:
        row = rows[change["slug"]]
        title = row["title"]
        heading = _text(title) if title and str(title).strip() else slug
        fields = ", ".join(_LABELS[field] for field in change["fields"])
        detail = _current_details(row)
        if fields:
            detail += f"\n<p>Changed fields: {fields}</p>"
    return f"""<article data-slug="{slug}">
<h2><span class="lane">{kind.capitalize()}</span> · {heading}</h2>
{detail}
</article>"""


def render_changes(previous: dict, current: dict, *, as_of: str) -> str:
    """Show each change once, using only current matter details."""
    results = changes(previous, current)
    rows = {row["slug"]: row for row in project(current)}
    counts = Counter(change["kind"] for change in results)
    articles = "\n".join(_article(change, rows) for change in results)
    wait_notice = ""
    if "open_waits" not in previous or "open_waits" not in current:
        wait_notice = "<p>Waits were not fully compared because at least one snapshot lacks open wait data.</p>"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Attention changes</title>
<style>{STYLE}
header {{ margin-bottom: 1rem; }}
article h2 {{ margin: 0; font-size: 1.2rem; }}
@media print {{ article {{ break-inside: avoid; }} }}
</style>
</head>
<body>
<main>
<header>
<h1>Attention changes</h1>
<p class="meta">As of {_text(as_of)}</p>
<p>Entered: {counts["entered"]} · Changed: {counts["changed"]} · Left: {counts["left"]}</p>
{wait_notice}
</header>
{articles or "<p>No changes in attention.</p>"}
</main>
</body>
</html>"""
