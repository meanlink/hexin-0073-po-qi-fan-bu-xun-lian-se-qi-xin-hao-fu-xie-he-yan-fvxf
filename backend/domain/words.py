from collections import Counter


def tokens(marks):
    occurrences = Counter()
    for i, mark in enumerate(marks, 1):
        for field in ("hue", "emblem"):
            occurrences[f"{field}:{mark[field]}"] += 1
            occurrences[f"position-{i}-{field}:{mark[field]}"] += 1
    for left, right in zip(marks, marks[1:]):
        occurrences[f"follow:{left['hue']}>{right['hue']}"] += 1
    return dict(occurrences)
