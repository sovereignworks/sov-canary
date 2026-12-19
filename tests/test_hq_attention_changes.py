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
