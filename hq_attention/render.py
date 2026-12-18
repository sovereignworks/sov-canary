"""Self-contained attention board for a projected HQ snapshot."""

import json
import re
from html import escape

from .project import project
from .styles import STYLE


# Fixed load handler keeps the document script-element free. Capture the original
# handoff host so clearing the controls restores both placements.
_FOCUS = """
const byId = id => document.getElementById(id);
const view = byId('view'), query = byId('query');
const prefix = byId('total').textContent.split(' · ').slice(0, -1).join(' · ') + ' · ';
const cards = Array.from(document.querySelectorAll('article'), card => {
  const detail = byId(card.querySelector('a').hash.slice(1));
  return {
    card, detail, fields: JSON.parse(detail.dataset.fields),
    side: card.parentElement.id, groups: card.dataset.lanes.split(' '),
    full: detail.parentElement === card,
    title: card.querySelector('h3'), other: card.querySelector('.other')
  };
});
function narrow() {
  const term = query.value.toLowerCase();
  const visible = new Set();
  const lanes = {mark: [], hq: [], action: [], notice: [], work: [], follow: []};
  for (const {card, side, groups, fields, detail, full, title, other} of cards) {
    card.hidden = (view.value !== 'all' && view.value !== side) ||
      !fields.some(value => value.includes(term));
    if (card.hidden) continue;
    visible.add(detail);
    for (const group of [side, ...groups]) lanes[group].push(card);
    if (other) other.hidden = view.value !== 'all';
    if (!full) title.hidden = view.value !== 'all';
    if ((full || view.value !== 'all') && detail.parentElement !== card)
      card.insertBefore(detail, other);
  }
  const jump = byId('first-action');
  if (jump) {
    const first = lanes.action[0];
    jump.hidden = !first;
    if (first) jump.href = '#' + first.id;
    else jump.removeAttribute('href');
  }
  const total = visible.size;
  byId('total').textContent = prefix + total + (total === 1 ? ' matter' : ' matters');
  byId('no-matches').hidden = total !== 0;
  for (const [lane, items] of Object.entries(lanes)) {
    const count = byId(lane + '-count');
    count.textContent = count.dataset.label + ' · ' + items.length;
    if (lane === 'notice' || lane === 'follow')
      count.href = '#' + (items[0]?.id || (lane === 'notice' ? 'mark' : 'hq'));
  }
  for (const side of ['mark', 'hq']) byId(side + '-empty').hidden = !!lanes[side].length;
}
view.addEventListener('change', narrow);
query.addEventListener('input', narrow);
byId('clear').addEventListener('click', () => {
  view.value = 'all';
  query.value = '';
  narrow();
  query.focus();
});
byId('controls').hidden = false;
"""


def _fields(row):
    values = [row[key] for key in ("title", "slug", "owner", "next_actor", "next_action")]
    values.extend(row["reasons"])
    for wait in row.get("waits", ()):
        values.extend((wait["what"], wait["counterparty"]))
    return [str(value).lower() for value in values if value is not None]


def _text(value, fallback=""):
    if value is None or not str(value).strip():
        return fallback
    return escape(str(value))


def _wait_age(wait):
    days = _text(wait["days"])
    if not days:
        return ""
    unit = "day" if days == "1" else "days"
    kind = wait.get("days_kind")
    if kind == "overdue":
        return f"{days} {unit} overdue"
    if kind == "elapsed":
        return f"{days} {unit} waiting"
    return f"{days} {unit} (basis unspecified)"


def _slug_attribute(slug):
    # Preserve line breaks through HTML attribute parsing.
    return escape(str(slug), quote=False).translate({
        ord('"'): "&#34;", ord("'"): "&#39;", ord("\r"): "&#13;", ord("\n"): "&#10;",
    })


def _display_reasons(reasons):
    redundant = set()
    for reason in reasons:
        if isinstance(reason, str):
            match = re.fullmatch(r"HQ is on it, (deadline [0-9]{4}-[0-9]{2}-[0-9]{2})", reason)
            if match:
                redundant.add(match[1])
    for reason in reasons:
        if not isinstance(reason, str) or reason not in redundant:
            yield _text(reason)


def _details(row, detail_id, slug, title):
    fields = escape(json.dumps(_fields(row), ensure_ascii=False))
    action = _text(row["next_action"], "No next action supplied")
    owner = _text(row["owner"], "Unspecified")
    actor = _text(row["next_actor"], "Unspecified")
    parts = [
        f'<div class="detail" data-slug="{slug}" id="{detail_id}" '
        f'data-fields="{fields}" role="region" aria-labelledby="title-{detail_id}">',
        f'<h3 id="title-{detail_id}">{title}</h3>',
        f"<p><strong>Next action</strong> {action}</p>",
        f'<p class="meta">Slug {_text(row["slug"])}</p>',
        f'<p class="meta">Owner {owner} · Next actor {actor}</p>',
    ]
    facts = []
    for field in ("due", "deadline", "priority", "status"):
        value = _text(row[field])
        if value:
            facts.append(f"{field.title()} {value}")
    if facts:
        parts.append(f'<p class="meta">{" · ".join(facts)}</p>')
    reasons = _display_reasons(row["reasons"])
    items = "".join(f"<li>{reason}</li>" for reason in reasons if reason)
    if items:
        parts.append(f"<p><strong>Reasons</strong></p><ul>{items}</ul>")
    if row.get("waits"):
        parts.append("<p><strong>Waiting for</strong></p><ul>")
        for wait in row["waits"]:
            facts = [_text(wait["what"]), _text(wait["counterparty"]), _wait_age(wait)]
            parts.append("<li>" + " · ".join(filter(None, facts)) + "</li>")
        parts.append("</ul>")
    groups = " · ".join(_text(group) for group in row["groups"])
    parts.append(f'<p class="meta">Groups {groups}</p>')
    parts.append('<nav><a href="#mark">Back to Mark</a><a href="#hq">Back to HQ</a></nav>')
    return "".join(parts) + "</div>"


def _article(row, index, view, label, lanes, *, shared, full):
    slug = _slug_attribute(row["slug"])
    title = _text(row["title"], _text(row["slug"]))
    detail_id = f"detail-{index}"
    style = "lane late" if "overdue" in row["groups"] and view == "mark" else "lane"
    parts = [
        f'<article data-slug="{slug}" id="{view}-{index}" data-lanes="{lanes}">',
        f'<div class="{style}">{label}</div>',
    ]
    if not full:
        parts.append(f"<h3>{title}</h3>")
    link = "View handoff" if full else "Full details"
    parts.append(f'<a href="#{detail_id}">{link}</a>')
    if full:
        parts.append(_details(row, detail_id, slug, title))
    if shared:
        other = "hq" if view == "mark" else "mark"
        name = "HQ" if other == "hq" else "Mark"
        parts.append(f'<a class="other" href="#{other}-{index}">Also in {name}</a>')
    return "".join(parts) + "</article>"


def render(snapshot: dict, *, as_of: str, view: str = "all", query: str = "") -> str:
    """Display supplied lane memberships without deriving urgency from dates."""
    if view not in ("all", "mark", "hq"):
        raise ValueError(f"Unknown view: {view!r}")
    coverage = ""
    if "open_waits" in snapshot:
        coverage = '<p class="meta">Wait coverage · Full (all open waits)</p>'
    elif "stuck" in snapshot:
        coverage = '<p class="meta">Wait coverage · Selected waits only</p>'
    term = query.lower()
    total = 0
    actions, notices, work, follow = [], [], [], []
    jump = ""
    follow_count = 0
    notice_target, follow_target = "mark", "hq"
    for index, row in enumerate(project(snapshot)):
        groups = row["groups"]
        actionable = "action" in groups or "overdue" in groups
        mark = view != "hq" and (actionable or "notice" in groups)
        hq = view != "mark" and ("hq" in groups or "follow" in groups)
        if not (mark or hq) or (term and not any(term in value for value in _fields(row))):
            continue
        total += 1
        # Mark decisions take precedence over HQ work, then informational notices.
        if mark:
            label = "Action needed" if actionable else "Informational notice"
            if "overdue" in groups:
                label += " · Overdue"
            if actionable and not actions:
                jump = f'<a id="first-action" href="#mark-{index}">Jump to first action</a>'
            if not actionable and not notices:
                notice_target = f"mark-{index}"
            lane = actions if actionable else notices
            kind = "action" if actionable else "notice"
            lane.append(_article(row, index, "mark", label, kind,
                                 shared=hq, full=actionable or not hq))
        if hq:
            labels, kinds = [], []
            if "hq" in groups:
                labels.append("HQ work")
                kinds.append("work")
            if "follow" in groups:
                labels.append("Follow-up")
                kinds.append("follow")
                if not follow_count:
                    follow_target = f"hq-{index}"
                follow_count += 1
            lane = work if "hq" in groups else follow
            lane.append(_article(row, index, "hq", " · ".join(labels), " ".join(kinds),
                                 shared=mark, full=not (mark and actionable)))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Attention board</title>
<style>{STYLE}</style>
</head>
<body onload="{escape(_FOCUS)}">
<main>
<header>
<h1>Attention board</h1>
<div role="status" aria-live="polite" aria-atomic="true">
<p class="meta" id="total">As of {_text(as_of)} · {total} {"matter" if total == 1 else "matters"}</p>
<p id="no-matches"{" hidden" if total else ""}>No matches.</p>
</div>
{coverage}
<div class="controls" id="controls" hidden>
<label for="view">View<select id="view">
<option value="all">All shown</option><option value="mark">Mark</option><option value="hq">HQ</option>
</select></label>
<label for="query">Search<input id="query" type="search"></label>
<button id="clear" type="button">Clear</button>
</div>
<nav aria-label="Attention by lane">
<a href="#mark" id="action-count" data-label="Mark actions">Mark actions · {len(actions)}</a>
<a href="#{notice_target}" id="notice-count" data-label="Notices">Notices · {len(notices)}</a>
<a href="#hq" id="work-count" data-label="HQ work">HQ work · {len(work)}</a>
<a href="#{follow_target}" id="follow-count" data-label="Follow-up">Follow-up · {follow_count}</a>
{jump}
</nav>
</header>
<section id="mark" aria-labelledby="mark-count">
<h2 id="mark-count" data-label="Mark">Mark · {len(actions) + len(notices)}</h2>
{"".join(actions + notices)}
<p id="mark-empty"{" hidden" if actions or notices else ""}>No actions or notices for Mark.</p>
</section>
<section id="hq" aria-labelledby="hq-count">
<h2 id="hq-count" data-label="HQ">HQ · {len(work) + len(follow)}</h2>
{"".join(work + follow)}
<p id="hq-empty"{" hidden" if work or follow else ""}>No HQ work or follow-up.</p>
</section>
</main>
</body>
</html>"""
