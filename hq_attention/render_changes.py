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


def _article(change, titles):
    slug = _text(change["slug"])
    kind = change["kind"]
    if kind == "left":
        heading = slug
        detail = "<p>Absence from attention does not mean the matter is closed.</p>"
    else:
        title = titles[change["slug"]]
        heading = _text(title) if title and str(title).strip() else slug
        fields = ", ".join(_LABELS[field] for field in change["fields"])
        detail = f"<p>Changed fields: {fields}</p>" if fields else ""
    return f"""<article data-slug="{slug}">
<h2><span class="lane">{kind.capitalize()}</span> · {heading}</h2>
{detail}
</article>"""


def render_changes(previous: dict, current: dict, *, as_of: str) -> str:
    """Show each change once, using only current titles."""
    results = changes(previous, current)
    titles = {row["slug"]: row["title"] for row in project(current)}
    counts = Counter(change["kind"] for change in results)
    articles = "\n".join(_article(change, titles) for change in results)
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
</header>
{articles or "<p>No changes in attention.</p>"}
</main>
</body>
</html>"""
