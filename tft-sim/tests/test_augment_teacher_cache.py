import json

from augment_teacher_cache import AugmentTeacherCache


def test_teacher_uses_visible_slot_order_and_requires_matching_stage_and_offer(tmp_path):
    cache_path = tmp_path / "teacher.json"
    cache_path.write_text(json.dumps({
        "schema": "set19-augment-teacher-v1",
        "entries": [{"stage": "2-1", "offers": ["Cheat Code II", "Stats On Stats II", "Bonus Gifts"],
                     "pick": "Stats On Stats II", "rationale": "fixture"}],
    }), encoding="utf-8")
    cache = AugmentTeacherCache(cache_path)
    choices = [
        {"slot": 1, "title": "Stats On Stats Il", "point": [10, 10]},
        {"slot": 2, "title": "Bonus Gifts", "point": [20, 10]},
        {"slot": 3, "title": "Cheat Code II", "point": [30, 10]},
    ]
    assert cache.propose("2-1", choices)["point"] == [10, 10]
    assert cache.propose("4-2", choices) is None
    assert cache.propose("2-1", [*choices[:2], dict(choices[2], title="Cheat Code I")]) is None
    assert cache.propose("2-1", [*choices[:2], dict(choices[2], title=None)]) is None
