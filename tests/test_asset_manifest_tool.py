import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "validate_asset_manifest.py"
MANIFEST = ROOT / "assets" / "asset_manifest.json"


class AssetManifestToolTests(unittest.TestCase):
    def test_default_manifest_is_valid(self):
        result = subprocess.run(
            [sys.executable, str(TOOL)],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("OK: asset_manifest valid.", result.stdout)
        self.assertIn("mode=placeholder", result.stdout)

    def test_json_output_reports_placeholder_mode(self):
        result = subprocess.run(
            [sys.executable, str(TOOL), "--json"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=True,
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["mode"], "placeholder")
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["references"]["missing"], 0)
        self.assertGreater(data["references"]["placeholder_files"], 0)
        self.assertEqual(data["references"]["production_files"], 0)

    def test_require_production_fails_until_manifest_uses_production_assets(self):
        result = subprocess.run(
            [sys.executable, str(TOOL), "--require-production"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("assets/placeholders", result.stderr)
        self.assertIn("requires manifest mode to be production", result.stderr)

    def test_missing_manifest_path_is_reported(self):
        manifest = json.loads(MANIFEST.read_text())
        manifest["tiles"]["grass"] = "res://assets/placeholders/tiles/missing_grass.svg"

        with tempfile.TemporaryDirectory() as tmp:
            temp_manifest = Path(tmp) / "asset_manifest.json"
            temp_manifest.write_text(json.dumps(manifest), encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(TOOL), "--manifest", str(temp_manifest)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing_grass.svg", result.stderr)

    def test_invalid_idle_motion_is_reported(self):
        manifest = json.loads(MANIFEST.read_text())
        manifest["sprite_layout"][0]["idle_motion"] = {
            "type": "pace",
            "points": [[0, 0], [80, 0]],
            "duration": 0.1,
            "pause": 4,
        }

        with tempfile.TemporaryDirectory() as tmp:
            temp_manifest = Path(tmp) / "asset_manifest.json"
            temp_manifest.write_text(json.dumps(manifest), encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(TOOL), "--manifest", str(temp_manifest)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("idle_motion.duration", result.stderr)
        self.assertIn("idle_motion.points[1]", result.stderr)
        self.assertIn("idle_motion.pause", result.stderr)

    def test_invalid_character_animation_and_reaction_are_reported(self):
        manifest = json.loads(MANIFEST.read_text())
        manifest["sprite_layout"][0]["walk_animation"] = {
            "frames": ["workshop", "missing_walk_frame"],
            "frame_duration": 0.01,
        }
        manifest["sprite_layout"][0]["growth_reaction"] = {
            "type": "route",
            "events": [],
            "offset": [80, 0],
            "travel_duration": 0.01,
            "pause": 4,
            "return_duration": 3,
        }
        manifest["sprite_layout"][0]["visible_when"] = {
            "latest_resident_message": "busy_day",
            "unknown": "value",
        }

        with tempfile.TemporaryDirectory() as tmp:
            temp_manifest = Path(tmp) / "asset_manifest.json"
            temp_manifest.write_text(json.dumps(manifest), encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(TOOL), "--manifest", str(temp_manifest)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("walk_animation.frame_duration", result.stderr)
        self.assertIn("missing_walk_frame", result.stderr)
        self.assertIn("growth_reaction.events", result.stderr)
        self.assertIn("growth_reaction.offset", result.stderr)
        self.assertIn("growth_reaction.travel_duration", result.stderr)
        self.assertIn("growth_reaction.pause", result.stderr)
        self.assertIn("growth_reaction.return_duration", result.stderr)
        self.assertIn("visible_when.latest_resident_message", result.stderr)
        self.assertIn("visible_when.unknown", result.stderr)


if __name__ == "__main__":
    unittest.main()
