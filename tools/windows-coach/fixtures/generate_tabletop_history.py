"""Regenerate the synthetic archive with the exact historical renderer and writer."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


REVISIONS = {
    "tabletop-1": "65aa00d24b86a032a0aad224799e8a3452c6c2d6",
    "tabletop-8-seats": "3a12d19ea3265b5e9ba98e6bd45389f263047052",
}

# This child process imports only the files obtained from the selected revision.
GENERATE = """
import sys
from pathlib import Path
from unittest.mock import patch
from player_model import PlayerSession, save_evidence
from player_table import draw_frame

folder, scenario = Path(sys.argv[1]), sys.argv[2]
(folder / "frames").mkdir(parents=True)

def capture(state, index):
    with draw_frame(state) as image:
        image.save(folder / "frames" / f"{index:04d}.png")
    return state

if scenario == "tabletop-1":
    session = PlayerSession(capture)
    actions = (
        ("scout", {"board": "amber"}),
        ("scout", {"board": "violet"}),
        ("return", {}),
        ("move", {"from": "P1", "slot": "P3"}),
        ("buy", {"slot": 1}),
        ("move", {"from": "B2", "slot": "P3"}),
        ("equip", {"slot": "P3"}),
        ("roll", {}),
        ("xp", {}),
        ("sell", {"slot": "B2"}),
        ("wait", {}),
        ("wait", {}),
        ("choice", {"category": "reward", "choice": "coin"}),
    )
else:
    session = PlayerSession(capture, scenario)
    actions = (
        ("scout", {"board": "slate"}),
        ("return", {}),
        ("move", {"from": "P1", "slot": "P3"}),
    )

for n, (kind, target) in enumerate(actions, 1):
    row = session.perform({"id": f"input-{n}", "actor": "player", "kind": kind,
                           "target": {"board": "home", **target}, "revision": session.state["revision"],
                           "deadlineUs": 5000}, n)
    assert row["verdict"] == "matched", row
with patch.object(session, "now", return_value=100):
    session.close("operator_stop")
save_evidence(folder, session.rows)
"""


def main():
    target = Path(__file__).with_name("tabletop-audit-history.zip")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for scenario, revision in REVISIONS.items():
            source = root / revision
            source.mkdir()
            for name in ("player_model.py", "player_table.py"):
                file = f"tools/windows-coach/{name}"
                (source / name).write_bytes(subprocess.check_output(["git", "show", f"{revision}:{file}"]))
            subprocess.run([sys.executable, "-B", "-c", GENERATE, str(root / scenario), scenario],
                           cwd=source, check=True, env={**os.environ, "PYTHONPATH": str(source)})
        with ZipFile(target, "w") as archive:
            for scenario in REVISIONS:
                for path in sorted((root / scenario).rglob("*")):
                    if path.is_file():
                        member = ZipInfo(path.relative_to(root).as_posix())
                        archive.writestr(member, path.read_bytes(), compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    main()
