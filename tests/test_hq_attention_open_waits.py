import json
import unittest

from hq_attention import project, render
from test_hq_attention_focus import Page


class OpenWaitTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "needs_you": [dict(slug="permit")],
            "hq_triage": [dict(slug="permit")],
            "stuck": [dict(matter="permit", what="Old form", counterparty="Registry")],
        }
        self.wait = dict(matter="permit", what="Signature", counterparty="Director",
                         days=2, days_kind="elapsed")

    def assert_search(self, term, matches):
        page = Page(render(self.data, as_of="today", query=term))
        expected = ["permit"] if matches else []
        self.assertEqual(page.cards, {"mark": expected, "hq": expected})
        self.assertEqual(list(page.details.values()), expected)

    def test_full_waits_replace_selected_in_shared_detail_and_search(self):
        self.data["open_waits"] = [self.wait]
        document = render(self.data, as_of="today")
        self.assertIn("Wait coverage · Full", document)
        self.assertNotIn("Selected waits only", document)
        self.assertIn("Signature · Director · 2 days waiting", document)
        self.assertNotRegex(document.lower(), "old form|registry")
        page = Page(document)
        detail, = page.details
        fields = json.loads(page.ids[detail][1]["data-fields"])
        for term in ("SIGNATURE", "Director"):
            self.assertIn(term.lower(), fields)
            self.assert_search(term, True)
        for term in ("Old form", "Registry"):
            self.assert_search(term, False)

    def test_empty_full_list_suppresses_selected(self):
        self.data["open_waits"] = []
        row, = project(self.data)
        self.assertEqual(row["waits"], [])
        document = render(self.data, as_of="today")
        self.assertIn("Wait coverage · Full", document)
        self.assertNotRegex(document.lower(), "waiting for|old form|registry")
        self.assert_search("Registry", False)

    def test_absent_full_list_uses_selected(self):
        document = render(self.data, as_of="today")
        self.assertIn("Wait coverage · Selected waits only", document)
        self.assertNotIn("Wait coverage · Full", document)
        self.assertIn("Old form · Registry", document)
        self.assert_search("OLD FORM", True)
        self.assert_search("Registry", True)

    def test_only_visible_matters_keep_distinct_waits_in_order_without_escalation(self):
        self.data["needs_you"] = [
            dict(slug="permit", informational=True), dict(slug="archive", status="closed"),
        ]
        self.data["open_waits"] = [
            self.wait, dict(self.wait, matter="archive", what="Closed file"),
            dict(self.wait, days_kind="overdue"), dict(self.wait),
            dict(self.wait, matter="unknown", what="Missing file"),
            dict(self.wait, what="Stamp"),
        ]
        row, = project(self.data)
        self.assertEqual(row["slug"], "permit")
        self.assertEqual(row["groups"], ["notice", "follow"])
        wait = dict(what="Signature", counterparty="Director", days=2, days_kind="elapsed")
        self.assertEqual(row["waits"], [wait, dict(wait, days_kind="overdue"),
                                        dict(wait, what="Stamp")])
        document = render(self.data, as_of="today")
        self.assertNotRegex(document, "Closed file|Missing file|Action needed")
        self.assertIn("Mark actions · 0", document)
        self.assertIn("Informational notice", document)
        self.assertIn("Follow-up · 1", document)
        self.assertEqual(document.count("Signature · Director · 2 days waiting"), 1)
        self.assertEqual(document.count("Signature · Director · 2 days overdue"), 1)
