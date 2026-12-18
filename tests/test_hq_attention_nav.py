import unittest
from html.parser import HTMLParser

from hq_attention import render


BOARD = {
    "needs_you": [
        dict(slug="memo", informational=True, due="2001-01-01", next_action="Read"),
        dict(slug="plan", title="Exhibit", next_action="Approve plan"),
    ],
    "overdue": [dict(slug="permit", next_action="Renew")],
    "hq_triage": [dict(slug="plan")],
}


class Navigation(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.in_header = False
        self.jumps = []
        self.cards = []
        self.details = []
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "header":
            self.in_header = True
        elif self.in_header and tag == "a" and attrs.get("id") == "first-action":
            self.jumps.append(attrs["href"])
        elif tag == "article":
            self.cards.append(attrs)
        elif attrs.get("class") == "detail":
            self.details.append(attrs["data-slug"])

    def handle_endtag(self, tag):
        if tag == "header":
            self.in_header = False


class NavigationTests(unittest.TestCase):
    def test_first_action_skips_notice_and_preserves_shared_handoff(self):
        document = render(BOARD, as_of="today")
        page = Navigation(document)
        self.assertEqual([card["data-slug"] for card in page.cards],
                         ["plan", "permit", "memo", "plan"])
        self.assertCountEqual(page.details, ["memo", "permit", "plan"])
        self.assertEqual(page.jumps, ["#" + page.cards[0]["id"]])
        self.assertIn(">Jump to first action</a>", document)
        self.assertEqual(document.count("Approve plan"), 1)
        self.assertLess(document.index("Approve plan"), document.index("Slug plan"))

    def test_search_leaves_only_overdue_action(self):
        page = Navigation(render(BOARD, as_of="today", query="Renew"))
        card, = page.cards
        self.assertEqual(card["data-slug"], "permit")
        self.assertEqual(page.jumps, ["#" + card["id"]])

    def test_no_jump_without_visible_mark_action(self):
        for snapshot, filters in (({}, {}), (BOARD, {"query": "memo"}),
                                  (BOARD, {"query": "absent"}), (BOARD, {"view": "hq"})):
            with self.subTest(filters=filters):
                page = Navigation(render(snapshot, as_of="today", **filters))
                self.assertEqual(page.jumps, [])

    def test_phone_layout_and_tap_targets(self):
        document = render(BOARD, as_of="today")
        css = document.split("<style>")[1].split("</style>")[0]
        for selector in ("select, input, button", "a"):
            rule = css.split("\n" + selector + " {")[1].split("}")[0]
            for declaration in ("min-height: 44px", "min-width: 44px", "max-width: 100%"):
                self.assertIn(declaration, rule)
        self.assertIn("box-sizing: border-box", css)
        self.assertIn("overflow-wrap: anywhere", css)
        self.assertIn("grid-template-columns: auto minmax(44px, 1fr) auto", css)
        self.assertRegex(css, r"label \{[^}]*min-width: 0")
        phone = css.split("@media (max-width: 47.99rem)")[1].split("@media")[0]
        self.assertIn("h1 { font-size: 1.5rem", phone)
        self.assertRegex(phone, r"header nav \{[^}]*repeat\(2, minmax\(0, 1fr\)\)")
        self.assertIn("#first-action { grid-column: 1 / -1", phone)
