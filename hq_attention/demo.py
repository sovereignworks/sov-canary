"""Run python3 -m hq_attention.demo > demo.html for a synthetic smoke check.

For live use, pass HQ's snapshot and local date to render(snapshot, as_of=date)
and serve the returned HTML as UTF-8. HQ supplies urgency and lane membership.
Use project(snapshot) to inspect the merged matters before rendering.
"""

from .render import render


def snapshot():
    """Build eleven fictional matters with two shared placements."""
    actions = [
        ("wait", "Approve the exhibit plan"),
        ("review", "Review the floor map"),
        ("sign", "Sign the venue agreement"),
        ("call", "Call the lighting team"),
        ("plan", "Plan the opening"),
        ("book", "Book the rehearsal room"),
        ("reply", "Reply to the curator"),
    ]
    return {
        "needs_you": [
            dict(slug=slug, title=action, next_actor="Mark", next_action=action)
            for slug, action in actions
        ] + [dict(slug="news", title="Gallery hours updated", informational=True)],
        "overdue": [dict(slug="sign")],
        "hq": [
            dict(slug="news"),
            dict(slug="research", title="Research display cases"),
            dict(slug="draft", title="Draft the program"),
        ],
        "hq_triage": [
            dict(slug="wait", reasons=["Confirm installation access"]),
            dict(slug="track", title="Track the delivery"),
        ],
        "stuck": [
            dict(matter="wait", what="Access confirmation", counterparty="Venue team", days=3),
            dict(matter="track", what="Delivery window", counterparty="Courier"),
        ],
    }


if __name__ == "__main__":
    document = render(snapshot(), as_of="2026-04-03")
    print(document.replace("<h1>", "<h1>Synthetic demo · ", 1))
