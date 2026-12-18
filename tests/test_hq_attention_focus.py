import json
import unittest
from html.parser import HTMLParser

from hq_attention import render


SNAPSHOT = {
    "needs_you": [
        dict(slug="case-42", title="Launch Plan", owner="Alice", next_actor="Boris",
             next_action="Review Draft", priority="urgent", reasons=["Budget"]),
        dict(slug="memo", informational=True, next_action="Read memo"),
        dict(slug="personal"),
    ],
    "hq": [dict(slug="memo"), dict(slug="internal"), dict(slug="case-42")],
    "hq_triage": [dict(slug="case-42", reasons=["Waiting .*+?"])],
}


class Page(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.ids = {}
        self.links = []
        self.cards = {"mark": [], "hq": []}
        self.details = {}
        self.tags = []
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if "id" in attrs:
            self.ids[attrs["id"]] = (tag, attrs)
        if tag == "section":
            self.side = attrs["id"]
        elif tag == "article":
            self.cards[self.side].append(attrs["data-slug"])
        elif tag == "a":
            self.links.append(attrs["href"])
        elif attrs.get("class") == "detail":
            self.details[attrs["id"]] = attrs["data-slug"]
        elif tag == "body":
            self.handler = attrs["onload"]


class FocusTests(unittest.TestCase):
    def board(self, **filters):
        document = render(SNAPSHOT, as_of="today", **filters)
        page = Page(document)
        for side in ("mark", "hq"):
            self.assertEqual(page.ids[side][0], "section")
            self.assertIn("#" + side, page.links)
        for link in page.links:
            self.assertTrue(link.startswith("#"))
            self.assertIn(link[1:], page.ids)
        self.assertCountEqual(page.details.values(), set(page.cards["mark"] + page.cards["hq"]))
        return document, page

    def test_views_keep_one_handoff_and_count_visible_memberships(self):
        document, page = self.board(view="mark")
        self.assertEqual(page.cards, {"mark": ["case-42", "personal", "memo"], "hq": []})
        self.assertNotIn("internal", document)
        for text in ("3 matters", "Mark actions · 2", "Notices · 1", "HQ work · 0",
                     "Follow-up · 0", "Informational notice", "Read memo"):
            self.assertIn(text, document)

        document, page = self.board(view="hq")
        self.assertEqual(page.cards, {"mark": [], "hq": ["case-42", "memo", "internal"]})
        self.assertNotIn("personal", document)
        for text in ("3 matters", "Mark actions · 0", "Notices · 0", "HQ work · 3",
                     "Follow-up · 1", "HQ · 3", "Review Draft"):
            self.assertIn(text, document)

    def test_literal_fields_and_shared_reason(self):
        for term in ("SE-4", "CH pl", "LiCe", "bOR", "w DRA", "BUD", "ITING .*+?"):
            with self.subTest(term=term):
                document, page = self.board(query=term)
                self.assertEqual(page.cards, {"mark": ["case-42"], "hq": ["case-42"]})
                self.assertIn("1 matter</p>", document)
                self.assertIn("hidden", page.ids["no-matches"][1])
                detail, = page.details
                self.assertEqual(page.links.count("#" + detail), 2)
                fields = json.loads(page.ids[detail][1]["data-fields"])
                self.assertTrue(any(term.lower() in field for field in fields))
                self.assertNotIn("memo", document)
        _, page = self.board(view="mark", query=".*+?")
        self.assertEqual(page.cards, {"mark": ["case-42"], "hq": []})

    def test_empty_and_invalid(self):
        with self.assertRaises(ValueError):
            render({}, as_of="today", view="unknown")
        for term in ("internal", "urgent", ".*$", "Alice Boris"):
            document, page = self.board(view="mark", query=term)
            self.assertEqual(page.cards, {"mark": [], "hq": []})
            self.assertNotIn("hidden", page.ids["no-matches"][1])
            for text in ("0 matters", "Mark · 0", "HQ · 0", "No matches"):
                self.assertIn(text, document)

    def test_offline_controls_and_fixed_handler(self):
        document, page = self.board()
        self.assertEqual(document, render(SNAPSHOT, as_of="today", view="all", query=""))
        for name, tag, kind in (("view", "select", None), ("query", "input", "search"),
                                ("clear", "button", "button")):
            actual, attrs = page.ids[name]
            self.assertEqual(actual, tag)
            self.assertEqual(attrs.get("type"), kind)
        for name in ("view", "query"):
            self.assertIn(f'<label for="{name}">', document)
        self.assertRegex(document, r"select, input, button\s*\{[^}]*min-height: 44px")
        self.assertNotIn("form", page.tags)
        for forbidden in ("innerHTML", "fetch", "localStorage", "sessionStorage",
                          "location.search", "URLSearchParams", ".submit("):
            self.assertNotIn(forbidden, document)
        for feature in ("'input'", "'change'", "'click'", ".hidden", ".textContent", ".includes("):
            self.assertIn(feature, page.handler)
        payload = '"><script>bad()</script>&'
        hostile = render({"hq": [dict(slug=payload)]}, as_of=payload, query=payload)
        self.assertEqual(Page(hostile).handler, page.handler)
        self.assertNotIn("script", Page(hostile).tags)
        self.assertNotIn(payload, hostile)

    def test_deterministic_filtered_output(self):
        document, _ = self.board(view="hq", query=".*+?")
        self.assertEqual(document, render(SNAPSHOT, as_of="today", view="hq", query=".*+?"))
