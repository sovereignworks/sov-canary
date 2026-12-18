import unittest
from html import escape
from html.parser import HTMLParser

from hq_attention import render


class Handoffs(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.cards = []
        self.details = []
        self.card = self.detail = None
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article":
            self.card = {"slug": attrs["data-slug"], "links": []}
            self.cards.append(self.card)
        elif attrs.get("class") == "detail":
            self.detail = {"slug": attrs["data-slug"], "id": attrs["id"],
                           "links": [], "text": ""}
            self.details.append(self.detail)
        elif tag == "a":
            container = self.detail or self.card
            if container:
                container["links"].append(attrs["href"])

    def handle_data(self, data):
        if self.detail:
            self.detail["text"] += data + " "

    def handle_endtag(self, tag):
        if tag == "div":
            self.detail = None
        elif tag == "article":
            self.card = None


class HandoffTests(unittest.TestCase):
    def test_shared_targets_and_return_links(self):
        slugs = ['a b', 'a-b', 'a/b', '雪#%\r\n"<&\'']
        rows = [{"slug": slug} for slug in slugs]
        snapshot = {"needs_you": rows[:2] + [dict(rows[2], informational=True)],
                    "hq": rows[1:], "hq_triage": rows[1:2]}
        document = render(snapshot, as_of="today")
        self.assertEqual(document.encode(), render(snapshot, as_of="today").encode())
        board = Handoffs(document)
        self.assertCountEqual([c["slug"] for c in board.cards], slugs[:3] + slugs[1:])
        self.assertCountEqual([d["slug"] for d in board.details], slugs)
        targets = {}
        for detail in board.details:
            self.assertRegex(detail["id"], r"^detail-[a-zA-Z0-9_-]+$")
            self.assertCountEqual(detail["links"], ["#mark", "#hq"])
            targets[detail["slug"]] = "#" + detail["id"]
        self.assertEqual(len(set(targets.values())), len(slugs))
        for card in board.cards:
            self.assertIn(targets[card["slug"]], card["links"])

    def test_full_facts_and_merged_reasons(self):
        row = dict(slug="review", title="Draft", owner="HQ", next_actor="Mark",
                   next_action="Approve", priority="high", status="open",
                   due="2026-01-02", deadline="2026-01-05", reasons=["Read"])
        snapshot = {"needs_you": [row], "overdue": [row], "hq": [row],
                    "hq_triage": [dict(row, reasons=["Read", "Waiting"])]}
        document = render(snapshot, as_of="today")
        detail, = Handoffs(document).details
        for fact in ("Draft", "Slug review", "Owner HQ", "Next actor Mark",
                     "Approve", "Priority high", "Status open", "Due 2026-01-02",
                     "Deadline 2026-01-05", "Read Waiting", "action · overdue · hq · follow"):
            self.assertIn(fact, detail["text"])
        self.assertEqual(document.count("Approve"), 1)

    def test_notice_and_escaped_values(self):
        payload = '''"'><script>bad()</script>&'''
        notice = dict(slug=payload, informational=True, title=payload, owner=payload,
                      next_actor=payload, reasons=[payload], next_action="  ")
        document = render({"needs_you": [notice]}, as_of="2026-01-01")
        self.assertNotIn("<script>", document)
        self.assertIn(escape(payload), document)
        detail, = Handoffs(document).details
        self.assertEqual(detail["slug"], payload)
        self.assertEqual(detail["text"].count(payload), 5)
        self.assertIn("No next action supplied", detail["text"])
        self.assertIn("Groups notice", detail["text"])
        self.assertNotRegex(detail["text"], "Due|Deadline|2026|overdue|Action needed")

    def test_print_isolates_the_card_containing_the_target(self):
        document = render({"hq": [{"slug": "one"}, {"slug": "two"}]}, as_of="today")
        self.assertIn("@media print", document)
        css = document.split("@media print", 1)[1].split("</style>", 1)[0]
        self.assertRegex(css, r"main:has\(\.detail:target\) article:not\(:has\(\.detail:target\)\)"
                              r"[^{]*\{\s*display: none;")
        self.assertIn("nav, article > a { display: none;", css)
        self.assertIn(".detail:target { outline: none;", css)
