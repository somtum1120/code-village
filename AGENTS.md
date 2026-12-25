# code-village

Godot 4 local-first 2D village game where development activity can grow a small village.

## Key pointers

- `README.md`
- `project.godot`
- `scripts/`
- `scenes/`
- `tests/`

## Verification

- One-command check (compact agent output): `bash scripts/check.sh --agent`
- Standard check (full output): `bash scripts/check.sh`
- Without Godot (matches GitHub Actions CI): `bash scripts/check.sh --agent --skip-godot --require-ruff`
- Include unsigned macOS debug export smoke: `bash scripts/check.sh --with-export`
- Underlying checks: `ruff check tools tests`, `pyright tools tests`, `python3 tools/dev_debug.py`, `tests/test_dev_debug_tool.py`, and `tests/run_start_village_test.gd` (with temporary save/inbox paths).

## Module layout

- `scripts/main.gd`: thin scene orchestrator (signals, timers, save/view refresh)
- `scripts/activity/`: `activity_event.gd`, `claude_code_activity_ingestor.gd` (tail-read + header-hash checkpoint), `claude_inbox_coordinator.gd` (ID cache + import orchestration), `git_activity_scanner.gd`
- `scripts/village/`: `growth_event.gd`, `growth_rule_engine.gd`, `village_session_service.gd` (activity -> growth -> state + rest-day messages), `village_state.gd`, `village_view.gd`, `village_tile_layer.gd`, `village_sprite_layer.gd`
- `scripts/ui/main_hud.gd`: HUD, Workshop Settings, and two-step Delete Save confirmation
- `scripts/save/save_manager.gd`: local JSON save & recovery
- `scripts/config/`: `repository_config.gd`, `user_settings.gd`
- `scripts/assets/asset_catalog.gd`: `assets/asset_manifest.json` loader
- `scripts/dialogue/resident_message_provider.gd`: resident dialogue copy
- `tools/`: `code_village_event.py`, `compact_claude_inbox.py`, `claude_hook_self_test.py`, `claude_hook_status.py`, `validate_asset_manifest.py`, `dev_debug.py`, `verify_macos_export.py`, `capture_mvp_screenshots.py`
- `.github/workflows/ci.yml`: secret-free Python / manifest / lint CI on `ubuntu-latest`
- `docs/examples/claude_settings.example.json`: Claude Code hook settings template (do not commit `.claude/`, `.agents/`, or `CLAUDE.md` in this public repo)

## Project rules

- Check `README.md` for MVP scope before editing.
- Keep Godot generated imports/cache and local activity data out of source control and durable documentation.
- Run `bash scripts/check.sh --agent` (or `--skip-godot` when Godot is unavailable) before committing behavior changes.
