"""Moi script dung tft_goat de sinh so hoac du lieu phai goi lop chan EQUIP (M3).

Kiem tren AST, khong chay script. Ba script chan doan do hanh vi thô cua EQUIP
duoc giu khong chan co chu y: chung do dung thuc te, khong phai so lieu huan luyen.
"""
import ast
import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

GUARDED = [
    "aug_engine_dev.py",
    "cem_item.py",
    "collect_v3.py",
    "clone17_eval.py",
    "collect_v4.py",
    "control_refund.py",
    "distill_macro_pilot.py",
    "engine_arena.py",
    "engine_check.py",
    "engine_eval.py",
    "gate0_tftgoat.py",
    "gateway_distillation.py",
    "heldout_aug_engine.py",
    "item_mechanism.py",
    "item_target_probe.py",
    "local_arena_pilot.py",
    "play_v4.py",
    "tool_student.py",
    "pos_probe.py",
    "public_policy_pilot.py",
    "roll_tool_skill.py",
    "scout_phase_b_pair.py",
    "sieve_v4_engine.py",
    "combined_tool_student.py",
    "distill_hud_student.py",
]

RAW_ON_PURPOSE = [
    "diag_equip_guard_raw18.py",
    "diag_equip_real.py",
    "diag_real_items.py",
    # Do thô EQUIP (đọc đầu file): không cài guard có chủ đích.
    "diag_equip.py", "diag_equip2.py", "diag_equip3.py", "diag_equip_b.py",
    "diag_equip_real18.py", "diag_real_equip.py",
]


GUARD_NEW = [
    "diag_aug.py", "diag_bb.py", "diag_cap.py", "diag_headroom.py", "diag_levers.py",
    "diag_sell.py", "diag_sell2.py", "diag_rule.py", "diag_why.py", "diag_clone.py",
]
# Chay qua tftgoat.play (play() bọc guarded_engine), khong co vong env rieng.
VIA_PLAY = [
    "bc_run.py", "big_eval.py", "big_eval_tiers.py", "cem_stage3.py", "closed_loop.py",
    "collect_b.py", "collect_real.py", "collect_tiers.py", "collect_train.py", "diag_steps.py",
    "diag_wrapper.py", "endgame_dev.py", "heldout.py", "heldout_swap.py", "known_answer_scripted.py",
    "null_check.py", "play_clone_v2.py", "play_real.py", "rules_dev.py", "rules_swap_dev.py",
    "stage1_close.py", "stage1_exit.py", "stage1_replicate.py", "stage1_types.py",
]
# Chi doc du lieu da thu (npz/json) hoac tep mo hinh, khong goi engine: khong can guard.
CONSUMER = [
    "aug_train.py", "bc_v2.py", "bc_v4.py", "transfer_prep.py", "transfer_real.py",
    "transfer_run.py", "transfer_seeds.py", "teacher_critic.py", "teacher_vod_compare.py",
    "vod_action_audit.py", "replay_tool_student.py",
]
# Thu vien (khong chay truc tiep); script import no co guard.
LIBRARY = ["item_target_probe_rules.py"]
ENGINE_TOKENS = re.compile(r"tft_goat|tftgoat|tft_sim|legal_mask")
ENV_LOOP = re.compile(r"env\.step\(|env\.reset\(|scripted_action|_play_impl|legal_mask|TftEnv")


def _guard_wired(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"install_equip_guard", "guarded_engine"}:
                return True
    return False


def test_guarded_scripts_exist_and_install_guard():
    absent = [name for name in GUARDED if not (SCRIPTS / name).exists()]
    assert not absent, absent
    missing = [name for name in GUARDED if not _guard_wired(SCRIPTS / name)]
    assert not missing, missing


def test_raw_diagnostics_stay_unguarded_on_purpose():
    wired = [name for name in RAW_ON_PURPOSE if _guard_wired(SCRIPTS / name)]
    assert not wired, wired


def test_every_engine_script_is_classified():
    classified = GUARDED + GUARD_NEW + RAW_ON_PURPOSE + VIA_PLAY + CONSUMER + LIBRARY
    dupes = sorted({n for n in classified if classified.count(n) > 1})
    assert not dupes, dupes
    touching = [p.name for p in sorted(SCRIPTS.glob("*.py"))
                if ENGINE_TOKENS.search(p.read_text(encoding="utf-8", errors="ignore"))]
    unclassified = [n for n in touching if n not in classified]
    assert not unclassified, unclassified


def test_play_and_consumer_scripts_have_no_own_engine_loop():
    for name in VIA_PLAY + CONSUMER:
        text = (SCRIPTS / name).read_text(encoding="utf-8", errors="ignore")
        assert not ENV_LOOP.search(text), name


def test_new_guard_and_raw_scripts_follow_their_class():
    assert all(_guard_wired(SCRIPTS / n) for n in GUARD_NEW)
    assert not any(_guard_wired(SCRIPTS / n) for n in RAW_ON_PURPOSE)


# Script chi import tool_student/roll_tool_skill ma khong goi engine (kiem bang grep: khong legal_mask/play/env).
IMPORT_ONLY = ["replay_tool_student.py"]


def test_importers_of_guarded_modules_are_wired_or_listed():
    stems = {n[:-3] for n in GUARDED + GUARD_NEW}
    listed = set(GUARDED + GUARD_NEW + IMPORT_ONLY)
    importers = []
    for p in sorted(SCRIPTS.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            elif isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            if any(m in stems and p.stem != m for m in mods):
                importers.append(p.name)
                break
    unlisted = sorted({n for n in importers if n not in listed})
    assert not unlisted, unlisted


def _play_script_violations(src: str) -> list[str]:
    """Loi cua mot script nhom VIA_PLAY, doc tren chuoi nguon (khong chay script)."""
    tree = ast.parse(src)
    problems = []
    imports_play = any(isinstance(x, ast.ImportFrom) and (x.module or "").endswith("tftgoat")
                       and any(a.name == "play" for a in x.names) for x in ast.walk(tree))
    calls_play = any(isinstance(x, ast.Call) and (
        (isinstance(x.func, ast.Name) and x.func.id == "play")
        or (isinstance(x.func, ast.Attribute) and x.func.attr == "play")) for x in ast.walk(tree))
    if not imports_play:
        problems.append("khong import play tu tftgoat")
    if not calls_play:
        problems.append("import nhung khong goi play")
    if any(isinstance(x, ast.Attribute) and x.attr == "step" for x in ast.walk(tree)):
        problems.append("co vong .step rieng")
    if "_play_impl" in src:
        problems.append("goi _play_impl (bo qua guard)")
    return problems


def test_via_play_scripts_import_and_call_play():
    for name in VIA_PLAY:
        src = (SCRIPTS / name).read_text(encoding="utf-8", errors="ignore")
        assert _play_script_violations(src) == [], name


def test_play_checker_catches_each_bypass():
    ok = "from tft_sim.tftgoat import play\nplay(env, 1, a, b)\n"
    assert _play_script_violations(ok) == []
    assert _play_script_violations("from tft_sim.tftgoat import play\n") == ["import nhung khong goi play"]
    assert "co vong .step rieng" in _play_script_violations(ok + "env.step(a)\n")
    assert "goi _play_impl (bo qua guard)" in _play_script_violations(
        "from tft_sim.tftgoat import play, _play_impl\nplay(env, 1, a, b)\n_play_impl(env, 1, a, b)\n")
    assert "khong import play tu tftgoat" in _play_script_violations("play(env, 1, a, b)\n")


def test_only_raw_diagnostics_reference_play_impl():
    users = [p.name for p in sorted(SCRIPTS.glob("*.py"))
             if "_play_impl" in p.read_text(encoding="utf-8", errors="ignore")]
    assert set(users) <= set(RAW_ON_PURPOSE), sorted(set(users) - set(RAW_ON_PURPOSE))
