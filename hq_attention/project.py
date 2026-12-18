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
                    record["reasons"].append(deepcopy(reason))

    # Keep the original record shape for snapshots without follow-up evidence.
    source = "open_waits" if "open_waits" in snapshot else "stuck"
    if source in snapshot:
        for record in records.values():
            record["waits"] = []
        for entry in snapshot[source] or ():
            record = records.get(entry.get("matter"))
            if record is None:
                continue
            wait = {key: entry.get(key) for key in ("what", "counterparty", "days")}
            if "days_kind" in entry:
                wait["days_kind"] = entry["days_kind"]
            if wait not in record["waits"]:
                record["waits"].append(deepcopy(wait))

    return list(records.values())
