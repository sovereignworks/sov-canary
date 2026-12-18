import unittest
from copy import deepcopy

from hq_attention import project


def matter(slug, **fields):
    return {"slug": slug, "title": slug.title(), "status": "open", **fields}


class ProjectTests(unittest.TestCase):
    def test_mark_and_hq_placements_share_details(self):
        actions = ["wait", "review", "sign", "call", "plan", "book", "reply"]
        snapshot = {
            "hq_triage": [matter("wait"), matter("track")],
            "hq": [matter("news"), matter("research"), matter("draft")],
            "overdue": [matter("sign")],
            "needs_you": [matter(slug) for slug in actions]
            + [matter("news", informational="yes")],
        }
        records = project(snapshot)
        self.assertEqual(records, project(snapshot))
        self.assertEqual(len(records), 11)
        self.assertEqual(
            [row["slug"] for row in records],
            actions + ["news", "research", "draft", "track"],
        )
        groups = {row["slug"]: row["groups"] for row in records}
        mark = [slug for slug, lanes in groups.items() if "action" in lanes or "notice" in lanes]
        hq = [slug for slug, lanes in groups.items() if "hq" in lanes or "follow" in lanes]
        self.assertEqual(mark, actions + ["news"])
        self.assertEqual(hq, ["wait", "news", "research", "draft", "track"])
        self.assertEqual(set(mark) & set(hq), {"wait", "news"})
        self.assertEqual([slug for slug in mark if "notice" in groups[slug]], ["news"])
        self.assertEqual(groups["news"], ["notice", "hq"])
        self.assertEqual(groups["wait"], ["action", "follow"])
        self.assertEqual(groups["sign"], ["action", "overdue"])

    def test_first_facts_and_stable_unions(self):
        facts = matter(
            "urgent", owner="HQ", next_actor="Mark", next_action="",
            due=None, deadline="", priority="urgent",
        )
        snapshot = {
            "needs_you": [
                dict(facts, extra="private", informational=False, reasons=["z", "a", "z"]),
                matter("urgent", title="Changed", owner="Mark", reasons=["a", "b"]),
                matter("urgent", informational=True),
            ],
            "overdue": [matter("urgent", due="2026-01-01", reasons=["c"])],
            "hq": [matter("urgent", next_action="Call", reasons=["b", "d"])],
            "hq_triage": [matter("urgent", reasons=["e"]), matter("urgent")],
        }
        self.assertEqual(project(snapshot), [{
            **facts,
            "groups": ["action", "notice", "overdue", "hq", "follow"],
            "reasons": ["z", "a", "b", "c", "d", "e"],
        }])

    def test_closed_rows_and_stuck_do_not_contribute(self):
        self.assertEqual(project({}), [])
        closed = matter("late", status="closed", reasons=["ignored"])
        records = project({
            "needs_you": [closed, matter("gone", status="closed")],
            "overdue": [matter("late", next_action=None), matter("other")],
            "hq": [closed, matter("new", informational=True)],
            "stuck": [matter("late", reasons=["stuck"]), matter("hidden")],
        })
        self.assertEqual([row["slug"] for row in records], ["late", "other", "new"])
        self.assertEqual(records[0]["groups"], ["overdue"])
        self.assertEqual(records[0]["reasons"], [])
        self.assertIsNone(records[0]["next_action"])
        self.assertEqual(records[2]["groups"], ["hq"])

    def test_output_is_independent_of_snapshot(self):
        row = matter("review", owner={"names": ["HQ"]}, reasons=["first"])
        snapshot = {"hq": [row], "hq_triage": [matter("review", reasons=["second"])]}
        original = deepcopy(snapshot)
        record = project(snapshot)[0]
        self.assertEqual(snapshot, original)
        record["owner"]["names"].append("Mark")
        record["reasons"].clear()
        record["groups"].clear()
        record["title"] = "Edited"
        self.assertEqual(snapshot, original)
