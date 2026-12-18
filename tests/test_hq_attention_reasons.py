import json
import re
import unittest
from html import unescape

from hq_attention import project, render

class ReasonTests(unittest.TestCase):
    def test_shared_deadline_hidden_only_in_display(self):
        short = "deadline 2026-01-02"
        full = "HQ is on it, " + short
        data = {"needs_you": [dict(slug="a", reasons=[short, "Review"])],
                "hq": [dict(slug="a", reasons=[full]), dict(slug="b")]}
        for view in ("all", "mark", "hq"):
            page = render(data, as_of="today", view=view, query=short)
            self.assertEqual(page.count('class="detail"'), 1)
            self.assertIn(f"<ul><li>Review</li><li>{full}</li></ul>", page)
            fields = json.loads(unescape(page.split('data-fields="')[1].split('"')[0]))
            self.assertIn(short, fields)
        self.assertEqual(project(data)[0]["reasons"], [short, "Review", full])

    def test_different_dates_and_near_matches_survive(self):
        reasons = ["HQ is on it, deadline 2026-01-02", "deadline 2026-01-03",
                   "Deadline 2026-01-02", "deadline today", "HQ is on it, deadline today"]
        page = render({"hq": [dict(slug="a", reasons=reasons)]}, as_of="today")
        self.assertEqual(re.findall(r"<li>(.*?)</li>", page), reasons)
