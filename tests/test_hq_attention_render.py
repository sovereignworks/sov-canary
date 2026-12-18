import unittest
from copy import deepcopy
from html import escape
from html.parser import HTMLParser

from hq_attention import render


DATE = "2026-04-03"


def matter(slug, **fields):
    return {"slug": slug, "title": slug.title(), **fields}


class Board(HTMLParser):
    """Read placements, visible card text and internal links from the document."""

    def __init__(self, document):
        super().__init__()
        self.cards = {"mark": [], "hq": []}
        self.ids = []
        self.links = []
        self.tags = []
        self.card = None
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "section":
            self.view = attrs["id"]
        if tag == "article":
            self.card = {"slug": attrs["data-slug"], "id": attrs["id"], "text": ""}
            self.cards[self.view].append(self.card)
        if tag == "a":
            self.links.append(attrs["href"])
            if self.card is not None:
                self.card["link"] = attrs["href"]

    def handle_data(self, data):
        if self.card is not None:
            self.card["text"] += data + " "

    def handle_endtag(self, tag):
        if tag == "article":
            self.card = None


class RenderTests(unittest.TestCase):
    def test_counts_order_and_shared_details(self):
        actions = ["wait", "review", "sign", "call", "plan", "book", "reply"]
        snapshot = {
            "needs_you": [
                matter("news", informational=True, next_action="Publish bulletin"),
                matter("wait", next_action="Approve draft", reasons=["Review"]),
                *[matter(slug) for slug in actions[1:]],
            ],
            "overdue": [matter("sign")],
            "hq": [matter("news"), matter("research"), matter("draft")],
            "hq_triage": [matter("wait", reasons=["Pending"]), matter("track")],
        }
        original = deepcopy(snapshot)
        document = render(snapshot, as_of=DATE)
        self.assertEqual(document, render(snapshot, as_of=DATE))
        self.assertEqual(snapshot, original)
        board = Board(document)
        mark, hq = board.cards["mark"], board.cards["hq"]
        self.assertEqual([c["slug"] for c in mark], actions + ["news"])
        self.assertEqual([c["slug"] for c in hq], ["news", "research", "draft", "wait", "track"])
        self.assertEqual(len({c["slug"] for c in mark + hq}), 11)
        for count in ("11 matters", "Mark actions · 7", "Notices · 1", "HQ work · 3",
                      "Follow-up · 2", "Mark · 8", "HQ · 5"):
            self.assertIn(count, document)
        self.assertEqual(board.links[1], "#" + mark[-1]["id"])
        self.assertEqual(board.links[3], "#" + hq[3]["id"])
        self.assertIn("Overdue", mark[2]["text"])
        self.assertIn("Informational", mark[-1]["text"])
        self.assertIn("Follow-up", hq[-1]["text"])
        for full, compact, detail in ((mark[0], hq[3], "Approve draft"),
                                      (hq[0], mark[-1], "Publish bulletin")):
            self.assertIn(detail, full["text"])
            self.assertEqual(document.count(detail), 1)
            self.assertEqual(compact["link"], "#" + full["id"])
            self.assertEqual(full["link"], "#" + compact["id"])
            self.assertIn("Full details", compact["text"])
        self.assertIn("Review Pending", mark[0]["text"])
        self.assertEqual(len(board.ids), len(set(board.ids)))
        for link in board.links:
            self.assertIn(link, ["#" + value for value in board.ids])

    def test_overdue_alone_and_missing_facts(self):
        snapshot = {
            "needs_you": [matter("memo", informational=True, due="2020-01-01")],
            "overdue": [matter("late", next_action="  ", due=None, deadline="")],
            "hq": [matter("closed", status="closed")],
        }
        document = render(snapshot, as_of=DATE)
        late, memo = Board(document).cards["mark"]
        self.assertEqual(late["slug"], "late")
        self.assertIn("Action needed", late["text"])
        self.assertIn("No next action supplied", late["text"])
        self.assertNotRegex(late["text"], "Due|Deadline|None|[0-9]")
        self.assertIn("Due 2020-01-01", memo["text"])
        self.assertNotIn("Overdue", memo["text"])
        self.assertIn("Mark actions · 1", document)
        self.assertIn("No HQ work or follow-up", document)
        self.assertEqual(document.replace(DATE, "2019-01-01"),
                         render(snapshot, as_of="2019-01-01"))

    def test_escaping_and_supplied_facts(self):
        payload = '''"><script>alert('x')</script> & onfocus="bad'''
        row = matter(payload, title=payload, owner=payload, next_actor=payload,
                     next_action=payload, reasons=[payload], due=payload,
                     deadline=payload, status=payload, priority=payload)
        document = render({"hq": [row]}, as_of=payload)
        board = Board(document)
        self.assertNotIn("script", board.tags)
        self.assertEqual(document.count(escape(payload)), 11)
        card, = board.cards["hq"]
        self.assertEqual(card["slug"], payload)
        self.assertIn(f"Owner {payload} · Next actor {payload}", card["text"])
        self.assertIn(f"Due {payload} · Deadline {payload}", card["text"])

    def test_empty_board(self):
        document = render({}, as_of=DATE)
        self.assertIn("As of 2026-04-03 · 0 matters", document)
        self.assertIn("No actions or notices for Mark", document)
        self.assertIn("No HQ work or follow-up", document)
        self.assertNotIn("synthetic", document.lower())
        self.assertEqual(Board(document).cards, {"mark": [], "hq": []})

    def test_responsive_self_contained_document(self):
        document = render({"hq": [matter("long", title="x" * 500)],
                           "hq_triage": [matter("long")]}, as_of=DATE)
        board = Board(document)
        self.assertEqual(len(board.cards["hq"]), 1)
        self.assertIn("HQ work · Follow-up", board.cards["hq"][0]["text"])
        self.assertIn("Follow-up · 1", document)
        self.assertTrue(document.lower().startswith("<!doctype html>"))
        self.assertIn('<html lang="en">', document)
        self.assertIn("width=device-width", document)
        self.assertFalse({"script", "link", "iframe", "img"} & set(board.tags))
        self.assertNotRegex(document, r"@import|url\(")
        for rule in ("overflow-wrap: anywhere", "flex-wrap: wrap", "max-width: 46rem",
                     "min-height: 44px", "min-width: 44px", ":focus-visible",
                     "@media (min-width: 48rem)"):
            self.assertIn(rule, document)
