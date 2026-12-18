from copy import deepcopy


_FIELDS = (
    "slug", "title", "owner", "next_actor", "next_action",
    "due", "deadline", "priority", "status",
)
_LANES = (
    ("needs_you", "action"),
    ("overdue", "overdue"),
    ("hq", "hq"),
    ("hq_triage", "follow"),
)


def project(snapshot: dict) -> list[dict]:
    """Keep the first open row per slug and merge memberships and reasons in order."""
    records = {}
    for lane, default_group in _LANES:
        for row in snapshot.get(lane, ()):
            if row.get("status") == "closed":
                continue

            slug = row["slug"]
            if slug not in records:
                records[slug] = {
                    **{field: deepcopy(row.get(field)) for field in _FIELDS},
                    "groups": [],
                    "reasons": [],
                }

            record = records[slug]
            group = default_group
            if lane == "needs_you" and row.get("informational"):
                group = "notice"
            if group not in record["groups"]:
                record["groups"].append(group)
            for reason in row.get("reasons", ()):
                if reason not in record["reasons"]:
                    record["reasons"].append(reason)

    return list(records.values())
