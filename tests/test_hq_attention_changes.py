import unittest

from hq_attention import changes


class ChangeTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(slug="shared")
        stable = [dict(slug="same"), dict(slug="same", informational=True)]
        self.now = dict(needs_you=stable, hq=[self.row, dict(slug="new")])

    def test_membership(self):
        previous = dict(needs_you=self.now["needs_you"][::-1] + [self.row], hq=[dict(slug="gone")])
        self.assertEqual(changes(previous, self.now), [
            dict(slug="shared", kind="changed", fields=["groups"]),
            dict(slug="new", kind="entered", fields=[]),
            dict(slug="gone", kind="left", fields=[]),
        ])

    def test_cleared_deadline(self):
        old = dict(slug="task", deadline="2026-01-01", owner="HQ")
        new = dict(old, deadline=None, owner="Mark", reasons=["review"], extra=True)
        current = dict(hq=[new, dict(self.row, reasons=["updated"], extra=True)])
        expected = dict(slug="task", kind="changed", fields=["owner", "deadline"])
        self.assertEqual(changes(dict(hq=[old, self.row]), current), [expected])

    def test_wait_age_is_not_a_new_wait(self):
        wait = dict(matter="shared", what="Permit", counterparty="Office", days=1)
        previous = dict(self.now, open_waits=[wait])
        aged = dict(self.now, open_waits=[dict(wait, days=2)])
        self.assertEqual(changes(previous, aged), [])
        removed = dict(self.now, open_waits=[])
        self.assertEqual(changes(previous, removed), [dict(slug="shared", kind="changed", fields=["waits"])])
        self.assertEqual(changes(previous, self.now), [])

    def test_report(self):
        from hq_attention import render_changes

        previous = dict(hq=[dict(slug="gone", title="Private")])
        current = dict(hq=[dict(self.row, title="A & B")])
        report = render_changes(previous, current, as_of="2026-12-19")
        self.assertIn("A &amp; B", report)
        self.assertEqual(report.count("<article"), 2)
        self.assertNotIn("Private", report)

    def test_shared(self):
        from hq_attention import render_changes

        row = dict(self.row, next_action="Choose", title="x" * 500)
        current = dict(needs_you=[row], hq=[row], open_waits=[])
        report = render_changes({}, current, as_of="2026-12-19")
        article, = report.split("<article")[1:]
        self.assertIn("Mark decision", article)
        self.assertIn("HQ work", article)
        self.assertIn("Next action: Choose", article)
        self.assertIn("Waits were not fully compared", report)
        self.assertIn("overflow-wrap: anywhere", report)
