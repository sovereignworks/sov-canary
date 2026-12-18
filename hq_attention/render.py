"""Self-contained attention board for a projected HQ snapshot."""

from html import escape

from .project import project


_STYLE = """
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #f4f6f5;
  color: #172f36;
  font: 1rem/1.55 system-ui, sans-serif;
  overflow-wrap: anywhere;
}
main { max-width: 46rem; margin: auto; padding: 1rem; }
h1, h2, h3 { line-height: 1.25; margin: 0; }
h1 { font-size: 2rem; letter-spacing: -.035em; }
h2 { margin: 2rem 0 .75rem; }
h3 { font-size: 1.2rem; margin-top: .3rem; }
p, ul { margin: .5rem 0 0; }
ul { padding-left: 1.25rem; }
nav { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1rem; }
a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  max-width: 100%;
  padding: .5rem .85rem;
  border-radius: 1.5rem;
  background: #dceee9;
  color: #09544b;
  font-weight: 600;
  text-underline-offset: .2em;
}
a:hover { background: #c7e4dc; }
a:focus-visible, article:target { outline: 3px solid #1164ad; outline-offset: 3px; }
article {
  margin-bottom: .85rem;
  padding: 1rem;
  background: white;
  border: 1px solid #d5dfdd;
  border-radius: .9rem;
  scroll-margin: 1rem;
}
article a { margin-top: .8rem; font-size: .9rem; }
.lane { color: #166054; font-weight: 700; font-size: .9rem; }
.late { color: #963812; }
.meta { color: #485e65; }
@media (min-width: 48rem) {
  main { padding: 2rem; }
  article { padding: 1.35rem; }
}
"""


def _text(value, fallback=""):
    if value is None or not str(value).strip():
        return fallback
    return escape(str(value))


def _details(row):
    action = _text(row["next_action"], "No next action supplied")
    owner = _text(row["owner"], "Unspecified")
    actor = _text(row["next_actor"], "Unspecified")
    parts = [
        f"<p><strong>Next action</strong> {action}</p>",
        f'<p class="meta">Owner {owner} · Next actor {actor}</p>',
    ]
    facts = []
    for field in ("due", "deadline", "priority", "status"):
        value = _text(row[field])
        if value:
            facts.append(f"{field.title()} {value}")
    if facts:
        parts.append(f'<p class="meta">{" · ".join(facts)}</p>')
    reasons = [_text(reason) for reason in row["reasons"]]
    items = "".join(f"<li>{reason}</li>" for reason in reasons if reason)
    if items:
        parts.append(f"<p><strong>Reasons</strong></p><ul>{items}</ul>")
    return "".join(parts)


def _article(row, index, view, label, *, shared, full):
    slug = _text(row["slug"])
    title = _text(row["title"], slug)
    style = "lane late" if "overdue" in row["groups"] and view == "mark" else "lane"
    parts = [
        f'<article data-slug="{slug}" id="{view}-{index}">',
        f'<div class="{style}">{label}</div>',
        f"<h3>{title}</h3>",
    ]
    if full:
        parts.append(_details(row))
    if shared:
        other = "hq" if view == "mark" else "mark"
        name = "HQ" if other == "hq" else "Mark"
        link = f"Also in {name}" if full else f"Full details in {name}"
        parts.append(f'<a href="#{other}-{index}">{link}</a>')
    return "".join(parts) + "</article>"


def render(snapshot: dict, *, as_of: str) -> str:
    """Display supplied lane memberships without deriving urgency from dates."""
    rows = project(snapshot)
    actions, notices, work, follow = [], [], [], []
    follow_count = 0
    notice_target, follow_target = "mark", "hq"
    for index, row in enumerate(rows):
        groups = row["groups"]
        actionable = "action" in groups or "overdue" in groups
        mark = actionable or "notice" in groups
        hq = "hq" in groups or "follow" in groups
        # Mark decisions take precedence over HQ work, then informational notices.
        if mark:
            label = "Action needed" if actionable else "Informational notice"
            if "overdue" in groups:
                label += " · Overdue"
            if not actionable and not notices:
                notice_target = f"mark-{index}"
            lane = actions if actionable else notices
            lane.append(_article(row, index, "mark", label, shared=hq, full=actionable or not hq))
        if hq:
            labels = []
            if "hq" in groups:
                labels.append("HQ work")
            if "follow" in groups:
                labels.append("Follow-up")
                if not follow_count:
                    follow_target = f"hq-{index}"
                follow_count += 1
            lane = work if "hq" in groups else follow
            lane.append(_article(row, index, "hq", " · ".join(labels), shared=mark, full=not actionable))

    mark_cards = "".join(actions + notices) or "<p>No actions or notices for Mark.</p>"
    hq_cards = "".join(work + follow) or "<p>No HQ work or follow-up.</p>"
    total = len(rows)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Attention board</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<header>
<h1>Attention board</h1>
<p class="meta">As of {_text(as_of)} · {total} {"matter" if total == 1 else "matters"}</p>
<nav aria-label="Attention by lane">
<a href="#mark">Mark actions · {len(actions)}</a>
<a href="#{notice_target}">Notices · {len(notices)}</a>
<a href="#hq">HQ work · {len(work)}</a>
<a href="#{follow_target}">Follow-up · {follow_count}</a>
</nav>
</header>
<section id="mark" aria-labelledby="mark-heading">
<h2 id="mark-heading">Mark · {len(actions) + len(notices)}</h2>
{mark_cards}
</section>
<section id="hq" aria-labelledby="hq-heading">
<h2 id="hq-heading">HQ · {len(work) + len(follow)}</h2>
{hq_cards}
</section>
</main>
</body>
</html>"""
