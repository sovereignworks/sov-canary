import json
import subprocess
import sys
import unittest
from copy import deepcopy
from html import escape

from hq_attention import project, render
from hq_attention.demo import snapshot
from test_hq_attention_focus import Page
from test_hq_attention_handoff import Handoffs


class WaitTests(unittest.TestCase):
    def test_only_visible_matters_receive_ordered_distinct_waits(self):
        first = dict(matter="a", what="Permit", counterparty="Office", days=2)
        data = {
            "needs_you": [dict(slug="a"), dict(slug="closed", status="closed")],
            "hq": [dict(slug="b"), dict(slug="c")],
            "stuck": [
                first, dict(first, matter="closed", what="Archived permit"),
                dict(first, matter="b"), dict(first, days=0),
                dict(first, matter="unknown", what="Unlisted"),
                dict(first, extra="ignored"), dict(first, what="Receipt"),
                dict(first, counterparty="Desk"),
            ],
        }
        original = deepcopy(data)
        a, b, c = project(data)
        self.assertEqual([a["slug"], b["slug"], c["slug"]], ["a", "b", "c"])
        self.assertEqual(a["groups"], ["action"])
        wait = dict(what="Permit", counterparty="Office", days=2)
        self.assertEqual(a["waits"], [
            wait, dict(wait, days=0), dict(wait, what="Receipt"), dict(wait, counterparty="Desk"),
        ])
        self.assertEqual(b["waits"], [wait])
        self.assertEqual(c["waits"], [])
        self.assertEqual(project(data), [a, b, c])
        document = render(data, as_of="today")
        self.assertNotRegex(document.lower(), "archived permit|unlisted|ignored")
        self.assertIn("0 days", document)
        a["waits"][0]["days"] = 99
        self.assertEqual(b["waits"], [wait])
        self.assertEqual(data, original)
        self.assertEqual(project({"stuck": [first]}), [])

    def test_nested_evidence_is_detached(self):
        data = {"hq": [dict(slug="a")], "stuck": [
            dict(matter="a", what="Reply", counterparty=["Desk"]),
        ]}
        original = deepcopy(data)
        project(data)[0]["waits"][0]["counterparty"].append("Other")
        self.assertEqual(data, original)

    def test_missing_and_null_days_supply_no_age_or_date(self):
        data = {"needs_you": [dict(slug="memo", informational=True)], "stuck": [
            dict(matter="memo", what="Proof", counterparty="Press"),
            dict(matter="memo", what="Copy", counterparty="Editor", days=None),
        ]}
        row, = project(data)
        self.assertEqual(row["groups"], ["notice"])
        self.assertEqual([wait.get("days") for wait in row["waits"]], [None, None])
        detail, = Handoffs(render(data, as_of="2026-01-01")).details
        self.assertIn("Proof · Press", detail["text"])
        self.assertIn("Copy · Editor", detail["text"])
        self.assertNotRegex(detail["text"], r"(?i)day|due|deadline|none|[0-9]")

    def test_literal_evidence_in_one_shared_detail(self):
        data = snapshot()
        what = '<a href="bad">Proof & notes</a>'
        who = "O'Brien <desk@example.test> +1 555 0100"
        wait = dict(matter="wait", what=what, counterparty=who, days="<em>2</em>")
        data["stuck"].extend([wait, dict(wait)])
        document = render(data, as_of="today")
        for value in (what, who, wait["days"]):
            self.assertIn(escape(value), document)
        self.assertNotRegex(document.lower(), "mailto:|tel:|<em>")
        self.assertTrue(all(link.startswith("#") for link in Page(document).links))
        detail, = [d for d in Handoffs(document).details if d["slug"] == "wait"]
        self.assertIn("Access confirmation · Venue team · 3 days", detail["text"])
        self.assertEqual(detail["text"].count(f"{what} · {who} · <em>2</em> days"), 1)

    def test_wait_search_matches_both_placements_and_client_fields(self):
        data = snapshot()
        data["stuck"].append(dict(matter="wait", what="Badge .*", counterparty="North Desk"))
        page = Page(render(data, as_of="today"))
        target, = [key for key, slug in page.details.items() if slug == "wait"]
        fields = json.loads(page.ids[target][1]["data-fields"])
        for term in ("BADGE .*", "north DESK", "Access confirmation", "Venue TEAM"):
            with self.subTest(term=term):
                self.assertIn(term.lower(), fields)
                result = Page(render(data, as_of="today", query=term))
                self.assertEqual(result.cards, {"mark": ["wait"], "hq": ["wait"]})
                detail, = result.details
                self.assertEqual(result.links.count("#" + detail), 2)

    def test_synthetic_module_and_cumulative_board(self):
        result = subprocess.run(
            [sys.executable, "-m", "hq_attention.demo"], check=True, capture_output=True, text=True,
        )
        document = result.stdout
        self.assertIn("<h1>Synthetic demo", document)
        self.assertNotIn("synthetic", render(snapshot(), as_of="today").lower())
        page = Page(document)
        mark, hq = page.cards["mark"], page.cards["hq"]
        self.assertEqual(len(mark) + len(hq), 13)
        self.assertEqual(set(mark) & set(hq), {"wait", "news"})
        self.assertEqual(len(set(mark + hq)), 11)
        self.assertCountEqual(page.details.values(), set(mark + hq))
        for count in ("11 matters", "Mark · 8", "Mark actions · 7", "Notices · 1",
                      "HQ · 5", "HQ work · 3", "Follow-up · 2"):
            self.assertIn(count, document)
        self.assertEqual(mark[-1], "news")
        self.assertEqual(document.count("Informational notice"), 1)
        self.assertIn("Action needed · Overdue", document)
        self.assertIn("Access confirmation · Venue team · 3 days", document)
        self.assertIn("Delivery window · Courier", document)
