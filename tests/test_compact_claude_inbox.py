import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPACTOR = ROOT / "tools" / "compact_claude_inbox.py"


class CompactClaudeInboxTests(unittest.TestCase):
    def _event(
        self,
        event_id: str,
        event_type: str = "claude_code_session",
        *,
        project_label: str = "code-village",
        extra: dict | None = None,
        metadata_extra: dict | None = None,
    ) -> dict:
        metadata = {
            "source": "claude_code_hook",
            "project_label": project_label,
            "hook_event": "Stop",
            "session_hash": "abc123",
        }
        if metadata_extra:
            metadata.update(metadata_extra)
        event = {
            "schema_version": 1,
            "id": event_id,
            "type": event_type,
            "occurred_at": "2026-07-01T00:00:00Z",
            "source": "claude_code_hook",
            "repository_id": "",
            "metadata": metadata,
            "privacy_level": "metadata_only",
        }
        if extra:
            event.update(extra)
        return event

    def test_dedupes_drops_bad_lines_and_sanitizes_private_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "events.jsonl"
            lines = [
                json.dumps(self._event("claude-1", project_label="/Users/example/private-project", extra={"prompt": "secret prompt"}, metadata_extra={"cwd": "/Users/example/private-project"})),
                "",
                "{not-json",
                json.dumps(["array-not-object"]),
                "{" + ("x" * 9000),
                json.dumps(self._event("claude-1")),
                json.dumps(self._event("claude-invalid", event_type="unknown_type")),
                json.dumps({"id": None, "type": "claude_code_session"}),
                json.dumps(self._event("claude-2", event_type="claude_code_turn_completed")),
            ]
            inbox.write_text("\n".join(lines) + "\n", encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(inbox), "--json"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )
            report = json.loads(result.stdout)
            self.assertTrue(report["ok"])
            self.assertTrue(report["rewritten"])
            self.assertEqual(report["kept_events"], 2)
            self.assertEqual(report["deduped_events"], 1)
            self.assertEqual(report["dropped_empty"], 1)
            self.assertEqual(report["dropped_oversized"], 1)
            self.assertEqual(report["dropped_malformed"], 2)
            self.assertEqual(report["dropped_invalid"], 2)
            self.assertEqual(report["sanitized_lines"], 1)
            self.assertNotIn("secret prompt", result.stdout + result.stderr)
            self.assertNotIn("/Users/example/private-project", result.stdout + result.stderr)

            compacted_text = inbox.read_text(encoding="utf-8")
            self.assertNotIn("secret prompt", compacted_text)
            self.assertNotIn("/Users/example/private-project", compacted_text)
            compacted = [json.loads(line) for line in compacted_text.splitlines() if line.strip()]
            self.assertEqual([item["id"] for item in compacted], ["claude-1", "claude-2"])
            self.assertEqual(compacted[0]["metadata"]["project_label"], "private-project")

            second = subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(inbox), "--json"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )
            second_report = json.loads(second.stdout)
            self.assertFalse(second_report["rewritten"])
            self.assertEqual(second_report["kept_events"], 2)

    def test_max_events_keeps_most_recent_unique_events_and_dry_run_skips_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "events.jsonl"
            inbox.write_text(
                "\n".join(json.dumps(self._event(f"claude-{idx:03d}")) for idx in range(10)) + "\n",
                encoding="utf-8",
            )
            original = inbox.read_text(encoding="utf-8")

            dry_run = subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(inbox), "--max-events", "4", "--dry-run", "--json"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )
            dry_report = json.loads(dry_run.stdout)
            self.assertTrue(dry_report["dry_run"])
            self.assertFalse(dry_report["rewritten"])
            self.assertEqual(dry_report["kept_events"], 4)
            self.assertEqual(dry_report["dropped_by_limit"], 6)
            self.assertEqual(inbox.read_text(encoding="utf-8"), original)

            applied = subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(inbox), "--max-events", "4", "--json"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )
            applied_report = json.loads(applied.stdout)
            self.assertTrue(applied_report["rewritten"])
            kept = [json.loads(line)["id"] for line in inbox.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(kept, ["claude-006", "claude-007", "claude-008", "claude-009"])

    def test_missing_inbox_is_reported_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.jsonl"
            result = subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(missing), "--json"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )
            report = json.loads(result.stdout)
            self.assertTrue(report["ok"])
            self.assertFalse(report["exists"])
            self.assertFalse(report["rewritten"])

    def test_compaction_followed_by_godot_startup_prevents_duplicate_growth(self):
        if shutil.which("godot") is None:
            self.skipTest("Godot CLI is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            inbox = tmp_dir / "events.jsonl"
            save_path = tmp_dir / "save.json"
            lines = [
                json.dumps(self._event("claude-dup-1", "claude_code_session")),
                json.dumps(self._event("claude-dup-2", "claude_code_turn_completed")),
                json.dumps(self._event("claude-dup-1", "claude_code_session")),
            ]
            inbox.write_text("\n".join(lines) + "\n", encoding="utf-8")

            env = os.environ.copy()
            env["CODE_VILLAGE_ACTIVITY_INBOX"] = str(inbox)
            env["CODE_VILLAGE_SAVE_PATH"] = str(save_path)
            subprocess.run(
                ["godot", "--headless", "--path", ".", "--quit-after", "1"],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=True,
                timeout=20,
            )
            first_save = json.loads(save_path.read_text(encoding="utf-8"))
            self.assertEqual(len(first_save["activity_events"]), 2)
            first_village = first_save["village_state"]

            subprocess.run(
                [sys.executable, str(COMPACTOR), "--inbox", str(inbox), "--max-events", "400"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=True,
            )

            subprocess.run(
                ["godot", "--headless", "--path", ".", "--quit-after", "1"],
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=True,
                timeout=20,
            )
            second_save = json.loads(save_path.read_text(encoding="utf-8"))
            self.assertEqual(len(second_save["activity_events"]), 2)
            self.assertEqual(second_save["village_state"], first_village)


if __name__ == "__main__":
    unittest.main()
