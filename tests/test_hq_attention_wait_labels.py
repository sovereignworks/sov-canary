import unittest
from copy import deepcopy
from html import escape

from hq_attention import project, render


class WaitLabelTests(unittest.TestCase):
    def test_explicit_age_does_not_make_a_notice_actionable(self):
        for kind, label in (("overdue", "overdue"), ("elapsed", "waiting")):
            for days, count in ((5, "5 days"), (1, "1 day"), (0, "0 days")):
                with self.subTest(kind=kind, days=days):
                    data = {
                        "needs_you": [dict(slug="a", informational=True)],
                        "stuck": [dict(matter="a", what="Permit", counterparty="Desk",
                                       days=days, days_kind=kind)],
                    }
                    document = render(data, as_of="today")
                    self.assertIn(f"<li>Permit · Desk · {count} {label}</li>", document)
                    self.assertIn("Informational notice", document)
                    self.assertIn("Mark actions · 0", document)
                    self.assertNotRegex(document, r"Action needed|Due |Deadline ")

    def test_legacy_and_unknown_basis_in_an_overdue_matter(self):
        legacy = dict(what="Reply", counterparty="Office", days=1)
        unknown = dict(legacy, days=0, days_kind="business")
        data = {
            "overdue": [dict(slug="a")],
            "stuck": [dict(legacy, matter="a"), dict(unknown, matter="a")],
        }
        row, = project(data)
        self.assertEqual(row["waits"], [legacy, unknown])
        document = render(data, as_of="today")
        for count in ("1 day", "0 days"):
            self.assertIn(f"<li>Reply · Office · {count} (basis unspecified)</li>", document)

    def test_kind_without_days_adds_nothing(self):
        data = {"hq": [dict(slug="a")], "stuck": [
            dict(matter="a", what="Permit", days_kind="overdue"),
            dict(matter="a", what="Copy", counterparty="Desk", days=None, days_kind="elapsed"),
        ]}
        document = render(data, as_of="today")
        self.assertIn("<li>Permit</li><li>Copy · Desk</li>", document)

    def test_distinct_bases_share_one_deterministic_detail(self):
        wait = dict(matter="a", what="Permit", days=5, days_kind="elapsed")
        data = {
            "needs_you": [dict(slug="a")],
            "hq_triage": [dict(slug="a")],
            "stuck": [wait, dict(wait, days_kind="overdue"), dict(wait)],
        }
        original = deepcopy(data)
        document = render(data, as_of="today")
        self.assertEqual(document, render(data, as_of="today"))
        self.assertEqual(data, original)
        self.assertIn("Mark actions · 1", document)
        self.assertIn("Follow-up · 1", document)
        self.assertEqual(document.count('class="detail"'), 1)
        self.assertIn("<ul><li>Permit · 5 days waiting</li><li>Permit · 5 days overdue</li></ul>",
                      document)

    def test_escape_wait_text_and_days_without_echoing_unknown_kind(self):
        wait = dict(matter="a", what="<proof>", counterparty="A & B",
                    days="<em>2</em>", days_kind="<script>bad()</script>")
        data = {"hq": [dict(slug="a")], "stuck": [wait]}
        document = render(data, as_of="today")
        text = escape("<proof> · A & B · <em>2</em> days (basis unspecified)")
        self.assertIn(f"<li>{text}</li>", document)
        self.assertNotIn("bad()", document)
