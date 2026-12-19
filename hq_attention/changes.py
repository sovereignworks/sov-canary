from .project import project


_MATERIAL_FIELDS = (
    "title", "owner", "next_actor", "next_action", "due", "deadline", "priority", "status",
)


def changes(previous: dict, current: dict) -> list[dict]:
    """Report membership and material edits. Leaving attention does not imply closure."""
    before = {row["slug"]: row for row in project(previous)}
    after = {row["slug"]: row for row in project(current)}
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
        if fields:
            result.append({"slug": slug, "kind": "changed", "fields": fields})

    for slug in before:
        if slug not in after:
            result.append({"slug": slug, "kind": "left", "fields": []})

    return result
