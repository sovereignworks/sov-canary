from .project import project


_MATERIAL_FIELDS = (
    "title", "owner", "next_actor", "next_action", "due", "deadline", "priority", "status",
)


def _waits_changed(old: dict, new: dict) -> bool:
    # Compare membership in both directions because counterparties can be lists.
    before = [(wait["what"], wait["counterparty"]) for wait in old["waits"]]
    after = [(wait["what"], wait["counterparty"]) for wait in new["waits"]]
    return any(pair not in after for pair in before) or any(pair not in before for pair in after)


def changes(previous: dict, current: dict) -> list[dict]:
    """Report membership and material edits. Leaving attention does not imply closure."""
    before = {row["slug"]: row for row in project(previous)}
    after = {row["slug"]: row for row in project(current)}
    full_wait_coverage = "open_waits" in previous and "open_waits" in current
    result = []

    for slug, row in after.items():
        if slug not in before:
            result.append({"slug": slug, "kind": "entered", "fields": []})
            continue

        old = before[slug]
        fields = []
        if set(old["groups"]) != set(row["groups"]):
            fields.append("groups")
        fields.extend(field for field in _MATERIAL_FIELDS if old[field] != row[field])
        if full_wait_coverage and _waits_changed(old, row):
            fields.append("waits")
        if fields:
            result.append({"slug": slug, "kind": "changed", "fields": fields})

    for slug in before:
        if slug not in after:
            result.append({"slug": slug, "kind": "left", "fields": []})

    return result
