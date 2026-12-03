import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents" / "skills" / "tft-set19-vod-labeling"
CANONICAL = ROOT / "vod-labeling"
SNAPSHOTS = (
    "companions.py",
    "pack.py",
    "preflight.py",
    "score.py",
    "validate.py",
    "requirements.txt",
    "tft.vod.input.v1.schema.json",
)


def bash_blocks(text):
    return re.findall(r"```bash\n(.*?)```", text, flags=re.S)


def documented_files(text, skill_root):
    expanded = text.replace("$SKILL_DIR", str(skill_root))
    prefixes = (str(skill_root), "scripts/", ".agents/")
    for block in bash_blocks(expanded):
        for raw in block.split():
            token = raw.strip("\"'")
            if token.endswith((".py", ".txt", ".json")) and token.startswith(prefixes):
                yield token


class StandaloneSkillTests(unittest.TestCase):
    def test_packaged_scripts_match_canonical_sources(self):
        for name in SNAPSHOTS:
            self.assertEqual(
                (CANONICAL / name).read_bytes(),
                (SKILL / "scripts" / name).read_bytes(),
                name,
            )

    def test_extracted_skill_resolves_documented_paths(self):
        with TemporaryDirectory() as tmp:
            extracted = Path(tmp) / "tft-set19-vod-labeling"
            shutil.copytree(SKILL, extracted)
            for document in extracted.rglob("*.md"):
                for target in re.findall(r"\[[^\]]*\]\(([^)#\s]+)\)", document.read_text(encoding="utf-8")):
                    self.assertTrue((document.parent / target).is_file(), f"{document} -> {target}")
            for name in ("SKILL.md", "references/contract.md"):
                text = (extracted / name).read_text(encoding="utf-8")
                paths = list(documented_files(text, extracted))
                self.assertTrue(paths, name)
                for token in paths:
                    path = Path(token)
                    if not path.is_absolute():
                        path = extracted / path
                    self.assertTrue(path.is_file(), f"{name} missing {token}")
            cited = re.search(
                r"`([^`]*tft\.vod\.input\.v1\.schema\.json)`",
                (extracted / "references" / "contract.md").read_text(encoding="utf-8"),
            )
            self.assertIsNotNone(cited)
            self.assertTrue((extracted / cited.group(1)).is_file())

            example = json.loads((CANONICAL / "tests" / "vod-input-v1.example.json").read_text())
            source = example["source"]
            frame_map = {
                key: source[key]
                for key in ("media_sha256", "time_base", "stream_index", "width", "height")
            }
            frame_map["pts"] = list(range(0, 1500 * source["frame_count"], 1500))
            submission = Path(tmp) / "input.json"
            frame_map_path = Path(tmp) / "frame-map.json"
            submission.write_text(json.dumps(example), encoding="utf-8")
            frame_map_path.write_text(json.dumps(frame_map), encoding="utf-8")
            completed = subprocess.run(
                [
                    "python3",
                    str(extracted / "scripts" / "validate.py"),
                    str(submission),
                    "--frame-map",
                    str(frame_map_path),
                ],
                cwd=extracted,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("Valid Coach v1 input", completed.stdout)
            help_run = subprocess.run(
                ["python3", "scripts/pack.py", "--help"],
                cwd=extracted,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(help_run.returncode, 0, help_run.stderr)
            self.assertIn("--frame", help_run.stdout)
