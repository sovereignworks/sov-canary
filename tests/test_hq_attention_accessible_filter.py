import unittest

from hq_attention import render
from hq_attention.demo import snapshot
from test_hq_attention_focus import Page


class AccessibleFilterTests(unittest.TestCase):
    def setUp(self):
        # Two distinct matters, one of which also has an HQ follow-up.
        self.document = render(snapshot(), as_of="today", query="team")
        self.page = Page(self.document)

    def test_polite_status_counts_shared_matter_once_and_reports_empty(self):
        for query, count, empty in (("team", "2 matters", False),
                                    ("Venue team", "1 matter", False),
                                    ("missing", "0 matters", True)):
            with self.subTest(query=query):
                document = render(snapshot(), as_of="today", query=query)
                status = document.split('<div role="status"', 1)[1].split("</div>", 1)[0]
                self.assertIn('aria-live="polite"', status)
                self.assertIn('aria-atomic="true"', status)
                self.assertIn(f'id="total">As of today · {count}</p>', status)
                self.assertIn('id="no-matches"', status)
                self.assertIn("No matches.", status)
                self.assertEqual("hidden" in Page(document).ids["no-matches"][1], not empty)
        self.assertIn("visible.add(detail)", self.page.handler)
        self.assertIn("const total = visible.size", self.page.handler)
        self.assertIn("byId('no-matches').hidden = total !== 0", self.page.handler)

    def test_without_js_only_filters_are_hidden(self):
        self.assertIn("hidden", self.page.ids["controls"][1])
        controls = self.document.split('id="controls"', 1)[1].split("</div>", 1)[0]
        for name in ("view", "query", "clear"):
            self.assertIn(f'id="{name}"', controls)
        self.assertIn("[hidden] { display: none !important;", self.document)
        self.assertEqual(self.page.cards, {"mark": ["wait", "call"], "hq": ["wait"]})
        for link in self.page.links:
            self.assertTrue(link.startswith("#"))
            self.assertNotIn("hidden", self.page.ids[link[1:]][1])
        handler = self.page.handler
        self.assertGreater(handler.index("byId('controls').hidden = false"),
                           handler.rindex("addEventListener"))

    def test_keyboard_focus_and_clear_restore_server_subset(self):
        for tag in ("a", "select", "input", "button"):
            self.assertRegex(self.document, rf"{tag}:focus-visible[^{{]*\{{[^}}]*outline: 3px solid")
        handler = " ".join(self.page.handler.split())
        self.assertIn("byId('clear').addEventListener('click', () => { "
                      "view.value = 'all'; query.value = ''; narrow(); query.focus();", handler)
        self.assertIn("view.value !== 'all' && view.value !== side", handler)
        self.assertIn("!fields.some(value => value.includes(term))", handler)
        self.assertNotIn("Review the floor map", self.document)

    def test_hq_shared_handoff_and_target_printing(self):
        detail, = [key for key, slug in self.page.details.items() if slug == "wait"]
        self.assertEqual(self.page.links.count("#" + detail), 2)
        self.assertIn("card.insertBefore(detail, other)", self.page.handler)
        hq = render(snapshot(), as_of="today", query="team", view="hq")
        self.assertEqual(Page(hq).details, {detail: "wait"})
        self.assertIn("Approve the exhibit plan", hq)
        self.assertIn("3 days (basis unspecified)", hq)
        self.assertIn("Mark actions · 0", hq)
        css = hq.split("@media print")[1].split("</style>")[0]
        self.assertIn(".controls, nav, article > a { display: none;", css)
        for selector in ("> header", "> section:not(:has(.detail:target))", "h2",
                         "article:not(:has(.detail:target))", ".lane"):
            self.assertIn("main:has(.detail:target) " + selector, css)

    def test_deterministic_offline_enhancement(self):
        self.assertEqual(self.document, render(snapshot(), as_of="today", query="team"))
        self.assertFalse({"form", "script", "link", "iframe", "img"} & set(self.page.tags))
        for forbidden in ("innerHTML", "fetch", "XMLHttpRequest", "localStorage",
                          "sessionStorage", "indexedDB", "location.search", "URLSearchParams"):
            self.assertNotIn(forbidden, self.document)
