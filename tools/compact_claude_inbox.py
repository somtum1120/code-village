#!/usr/bin/env python3
"""Deduplicate and compact the local Code Village Claude Code activity inbox.

This tool is local-only and privacy-safe. It never prints event contents,
raw paths, prompts, responses, or raw session IDs. It keeps only allowlisted
metadata fields, removes duplicate event IDs, drops malformed/oversized/invalid
lines, caps retained events to keep long-running inboxes small, and writes
atomically via a temporary file in the same directory.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

DEFAULT_INBOX = Path.home() / "Library/Application Support/Code Village/activity_inbox/claude_code_events.jsonl"
DEFAULT_MAX_EVENTS = 400
DEFAULT_MAX_LINE_CHARS = 8192
ALLOWED_TYPES = {"claude_code_session", "claude_code_turn_completed"}
ALLOWED_METADATA_KEYS = {"source", "project_label", "hook_event", "session_hash"}


@dataclass
class CompactionReport:
    ok: bool
    inbox_path: str
    exists: bool
    dry_run: bool
    rewritten: bool
    total_lines: int = 0
    kept_events: int = 0
    deduped_events: int = 0
    dropped_empty: int = 0
    dropped_oversized: int = 0
    dropped_malformed: int = 0
    dropped_invalid: int = 0
    dropped_by_limit: int = 0
    sanitized_lines: int = 0
    bytes_before: int = 0
    bytes_after: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compact_inbox(
    inbox_path: Path,
    *,
    max_events: int = DEFAULT_MAX_EVENTS,
    max_line_chars: int = DEFAULT_MAX_LINE_CHARS,
    dry_run: bool = False,
    force: bool = False,
) -> CompactionReport:
    resolved = inbox_path.expanduser()
    report = CompactionReport(
        ok=True,
        inbox_path=str(resolved),
        exists=resolved.exists(),
        dry_run=dry_run,
        rewritten=False,
    )
    if not resolved.exists():
        return report

    raw_bytes = resolved.read_bytes()
    report.bytes_before = len(raw_bytes)
    text = raw_bytes.decode("utf-8", errors="replace")

    kept_lines: list[str] = []
    seen_ids: set[str] = set()
    changed = False

    for raw_line in text.splitlines():
        report.total_lines += 1
        stripped = raw_line.strip()
        if not stripped:
            report.dropped_empty += 1
            changed = True
            continue
        if len(stripped) > max_line_chars:
            report.dropped_oversized += 1
            changed = True
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            report.dropped_malformed += 1
            changed = True
            continue
        if not isinstance(parsed, dict):
            report.dropped_malformed += 1
            changed = True
            continue

        sanitized, was_sanitized = sanitize_event(parsed)
        if sanitized is None:
            report.dropped_invalid += 1
            changed = True
            continue

        event_id = sanitized["id"]
        if event_id in seen_ids:
            report.deduped_events += 1
            changed = True
            continue
        seen_ids.add(event_id)

        encoded = json.dumps(sanitized, ensure_ascii=False, separators=(",", ":"))
        if was_sanitized or encoded != raw_line:
            changed = True
        if was_sanitized:
            report.sanitized_lines += 1
        kept_lines.append(encoded)

    if max_events > 0 and len(kept_lines) > max_events:
        report.dropped_by_limit = len(kept_lines) - max_events
        kept_lines = kept_lines[-max_events:]
        changed = True

    output_text = ("\n".join(kept_lines) + "\n") if kept_lines else ""
    output_bytes = output_text.encode("utf-8")
    report.kept_events = len(kept_lines)
    report.bytes_after = len(output_bytes)

    if output_bytes != raw_bytes:
        changed = True

    if dry_run or (not changed and not force):
        return report

    original_mode: int | None = None
    try:
        original_mode = resolved.stat().st_mode & 0o777
    except OSError:
        original_mode = None

    fd, tmp_name = tempfile.mkstemp(
        prefix=".code-village-compact-",
        suffix=".tmp",
        dir=str(resolved.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(output_bytes)
            handle.flush()
            os.fsync(handle.fileno())
        if original_mode is not None:
            tmp_path.chmod(original_mode)
        os.replace(tmp_path, resolved)
        report.rewritten = True
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return report


def sanitize_event(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    raw_id = raw.get("id")
    raw_type = raw.get("type")
    if not isinstance(raw_id, str) or not isinstance(raw_type, str):
        return None, False
    event_id = raw_id.strip()
    event_type = raw_type.strip()
    if not event_id or event_type not in ALLOWED_TYPES:
        return None, False

    was_sanitized = False
    allowed_top = {
        "schema_version",
        "id",
        "type",
        "occurred_at",
        "source",
        "repository_id",
        "metadata",
        "privacy_level",
    }
    if any(str(key) not in allowed_top for key in raw):
        was_sanitized = True

    raw_metadata = raw.get("metadata", {})
    metadata: dict[str, str] = {}
    if isinstance(raw_metadata, dict):
        for key, value in raw_metadata.items():
            key_str = str(key)
            if key_str not in ALLOWED_METADATA_KEYS:
                was_sanitized = True
                continue
            cleaned = _sanitize_metadata_value(key_str, value)
            if cleaned != str(value):
                was_sanitized = True
            if cleaned:
                metadata[key_str] = cleaned
    elif raw_metadata is not None:
        was_sanitized = True

    raw_occurred_at = raw.get("occurred_at", "")
    occurred_at = raw_occurred_at[:40] if isinstance(raw_occurred_at, str) else ""
    if not isinstance(raw_occurred_at, str) and "occurred_at" in raw:
        was_sanitized = True
    if raw.get("source") != "claude_code_hook" or raw.get("repository_id", "") not in ("", None) or raw.get("privacy_level") != "metadata_only":
        was_sanitized = True

    sanitized: dict[str, Any] = {
        "schema_version": 1,
        "id": event_id,
        "type": event_type,
        "occurred_at": occurred_at,
        "source": "claude_code_hook",
        "repository_id": "",
        "metadata": metadata,
        "privacy_level": "metadata_only",
    }
    return sanitized, was_sanitized


def _sanitize_metadata_value(key: str, value: Any) -> str:
    raw = str(value).strip()
    if key == "project_label":
        normalized = raw.replace("\\", "/")
        if "/" in normalized:
            return Path(normalized).name[:80]
        return normalized[:80]
    return raw[:120]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deduplicate and compact the local Code Village Claude Code activity inbox."
    )
    parser.add_argument(
        "--inbox",
        type=Path,
        default=Path(os.environ.get("CODE_VILLAGE_ACTIVITY_INBOX", str(DEFAULT_INBOX))),
        help="Path to the Claude Code activity JSONL inbox.",
    )
    parser.add_argument(
        "--max-events",
        type=int,
        default=DEFAULT_MAX_EVENTS,
        help="Maximum recent unique events to keep (0 disables the cap). Default aligns under the 500-ID save cache.",
    )
    parser.add_argument(
        "--max-line-chars",
        type=int,
        default=DEFAULT_MAX_LINE_CHARS,
        help="Drop JSONL lines longer than this character limit.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Report planned compaction without modifying the file.")
    parser.add_argument("--force", action="store_true", help="Rewrite even when no lines changed.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable summary.")
    args = parser.parse_args(argv)

    report = compact_inbox(
        args.inbox,
        max_events=max(0, args.max_events),
        max_line_chars=max(1, args.max_line_chars),
        dry_run=args.dry_run,
        force=args.force,
    )
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        status = "dry-run" if report.dry_run else ("rewritten" if report.rewritten else "unchanged")
        if not report.exists:
            status = "missing"
        print(
            f"OK: inbox compaction {status}. "
            f"kept={report.kept_events} deduped={report.deduped_events} "
            f"dropped_malformed={report.dropped_malformed} dropped_oversized={report.dropped_oversized} "
            f"dropped_invalid={report.dropped_invalid} dropped_by_limit={report.dropped_by_limit} "
            f"sanitized={report.sanitized_lines} bytes={report.bytes_before}->{report.bytes_after}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
