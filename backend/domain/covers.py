from itertools import combinations


def occlusions(records):
    result = []
    for first, second in combinations(records, 2):
        hidden = min(first["right_cm"], second["right_cm"]) - max(first["left_cm"], second["left_cm"])
        if hidden > 0:
            result.append({"left_flag": first["flag_code"], "right_flag": second["flag_code"], "overlap_cm": hidden})
    return result
