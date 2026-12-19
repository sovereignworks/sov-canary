from .project import project


def changes(previous: dict, current: dict) -> list[dict]:
    """Report attention membership changes. Leaving attention does not imply closure."""
    before = {row["slug"]: row for row in project(previous)}
    after = {row["slug"]: row for row in project(current)}
    result = []

    for slug, row in after.items():
        if slug not in before:
            result.append({"slug": slug, "kind": "entered", "fields": []})
        elif set(before[slug]["groups"]) != set(row["groups"]):
            result.append({"slug": slug, "kind": "changed", "fields": ["groups"]})

    for slug in before:
        if slug not in after:
            result.append({"slug": slug, "kind": "left", "fields": []})

    return result
