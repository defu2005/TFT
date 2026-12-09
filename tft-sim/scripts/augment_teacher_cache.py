"""Retrieve a teacher's augment choice for the same visible stage and offer."""
import hashlib
import json
import re


def normalize_title(title):
    if not isinstance(title, str) or not title.strip():
        return None
    # The OCR frequently reads the final Roman II as capital I + lower-case l.
    text = re.sub(r"(?<=\s)Il$", "II", " ".join(title.split()))
    return text.casefold()


def offer_key(stage, titles):
    if not isinstance(stage, str) or not re.fullmatch(r"[1-9]-[1-9]", stage):
        return None
    names = [normalize_title(title) for title in titles]
    if len(names) != 3 or None in names or len(set(names)) != 3:
        return None
    return stage, tuple(sorted(names))


class AugmentTeacherCache:
    def __init__(self, path):
        raw = path.read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        content = json.loads(raw)
        if not isinstance(content, dict) or content.get("schema") != "set19-augment-teacher-v1":
            raise ValueError("Unknown augment teacher cache schema")
        self.entries = {}
        for entry in content.get("entries", ()):
            key = offer_key(entry["stage"], entry["offers"])
            pick = normalize_title(entry["pick"])
            if key is None or key in self.entries or pick not in key[1]:
                raise ValueError("Invalid or duplicate augment offer in teacher cache")
            self.entries[key] = pick, entry

    def propose(self, stage, choices):
        if not choices:
            return None
        key = offer_key(stage, [choice["title"] for choice in choices])
        entry = self.entries.get(key)
        if entry is None:
            return None
        pick, label = entry
        choice = next(choice for choice in choices if normalize_title(choice["title"]) == pick)
        return {"slot": choice["slot"], "point": choice["point"], "title": label["pick"],
                "source": "augment_teacher_cache", "cacheSha256": self.sha256,
                "rationale": label.get("rationale"), "uncertainty": label.get("uncertainty")}
