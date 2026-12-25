extends Node2D

const ActivityEventScript = preload("res://scripts/activity/activity_event.gd")
const ClaudeCodeActivityIngestorScript = preload("res://scripts/activity/claude_code_activity_ingestor.gd")
const ClaudeInboxCoordinatorScript = preload("res://scripts/activity/claude_inbox_coordinator.gd")
const GitActivityScannerScript = preload("res://scripts/activity/git_activity_scanner.gd")
const RepositoryConfigScript = preload("res://scripts/config/repository_config.gd")
const ResidentMessageProviderScript = preload("res://scripts/dialogue/resident_message_provider.gd")
const SaveManagerScript = preload("res://scripts/save/save_manager.gd")
const UserSettingsScript = preload("res://scripts/config/user_settings.gd")
const GrowthRuleEngineScript = preload("res://scripts/village/growth_rule_engine.gd")
const VillageSessionServiceScript = preload("res://scripts/village/village_session_service.gd")
const VillageStateScript = preload("res://scripts/village/village_state.gd")

const CLAUDE_INBOX_POLL_INTERVAL := 10.0

@onready var village_view = $Village
@onready var hud = $MainHud

var save_manager
var claude_ingestor = ClaudeCodeActivityIngestorScript.new()
var claude_inbox_coordinator = ClaudeInboxCoordinatorScript.new(claude_ingestor)
var scanner = GitActivityScannerScript.new()
var growth_rule_engine = GrowthRuleEngineScript.new()
var resident_message_provider = ResidentMessageProviderScript.new()
var village_session_service = VillageSessionServiceScript.new(growth_rule_engine, resident_message_provider)
var save_data: Dictionary = {}
var village_state = VillageStateScript.new()
var claude_inbox_timer: Timer

func _ready() -> void:
	randomize()
	save_manager = SaveManagerScript.new()
	add_child(save_manager)
	save_data = save_manager.load_game()
	village_state = VillageStateScript.new().load_from_dict(Dictionary(save_data.get("village_state", {})))

	hud.repository_submitted.connect(_on_repository_submitted)
	hud.claude_code_import_requested.connect(_import_claude_code_events)
	hud.scan_requested.connect(_scan_registered_repositories)
	hud.tests_passed_requested.connect(_add_tests_passed)
	hud.manual_session_requested.connect(_add_manual_coding_session)
	hud.manual_reflection_requested.connect(_add_manual_reflection)
	hud.repository_removed_requested.connect(_remove_current_repository)
	hud.save_deleted_requested.connect(_delete_local_save)
	hud.onboarding_dismiss_requested.connect(_dismiss_onboarding_guide)
	hud.auto_import_toggled.connect(_set_auto_import_claude_events)

	_setup_claude_inbox_auto_import()
	_refresh_views()
	_show_save_recovery_status_if_needed()
	_import_claude_code_events(false)

func _on_repository_submitted(path: String) -> void:
	if path == "":
		hud.set_status("Path is empty.")
		return
	if not scanner.can_scan_path(path):
		hud.set_status("登録できません。ローカル Git repo path を指定してください。")
		return

	var repo = RepositoryConfigScript.new().setup_from_path(path).to_dict()
	var repositories: Array = Array(save_data.get("repositories", []))
	for existing in repositories:
		if String(Dictionary(existing).get("local_path", "")) == String(repo.get("local_path", "")):
			hud.set_status("この repo は登録済みです。")
			return

	repositories.append(repo)
	save_data["repositories"] = repositories
	var project_event = ActivityEventScript.new().setup(ActivityEventScript.TYPE_PROJECT_ADDED, "manual", String(repo["id"]))
	_apply_activity_events([project_event])
	_save()
	hud.set_status("Repo registered locally.")
	_scan_registered_repositories()

func _scan_registered_repositories() -> void:
	var repositories: Array = Array(save_data.get("repositories", []))
	if repositories.is_empty():
		hud.set_status("まずローカル Git repo を登録してください。")
		return

	var all_activity_events: Array = []
	var errors: Array[String] = []
	for index in range(repositories.size()):
		var repo := Dictionary(repositories[index])
		var result = scanner.scan_repository(repo)
		if result["ok"]:
			var metadata := Dictionary(result["metadata"])
			repo["last_scanned_at"] = String(metadata.get("scanned_at", Time.get_datetime_string_from_system(true)))
			repo["last_scan_metadata"] = metadata
			repositories[index] = repo
			all_activity_events.append_array(Array(result["events"]))
		errors.append_array(Array(result["errors"]))

	save_data["repositories"] = repositories
	if all_activity_events.is_empty():
		_add_rest_message_if_needed()
		hud.set_status("Scan complete. 大きな変化はありません。")
	else:
		_apply_activity_events(all_activity_events)
		hud.set_status("Scan complete. %d event(s)." % all_activity_events.size())

	if not errors.is_empty():
		hud.set_status("Scan finished with warning: %s" % String(errors[0]))

	_save()
	_refresh_views()

func _add_manual_coding_session() -> void:
	var event = ActivityEventScript.new().setup(ActivityEventScript.TYPE_CLAUDE_CODE_SESSION, "manual")
	_apply_activity_events([event])
	hud.set_status("Claude Code use logged.")
	_save()
	_refresh_views()

func _setup_claude_inbox_auto_import() -> void:
	claude_inbox_timer = Timer.new()
	claude_inbox_timer.wait_time = CLAUDE_INBOX_POLL_INTERVAL
	claude_inbox_timer.one_shot = false
	claude_inbox_timer.autostart = true
	claude_inbox_timer.timeout.connect(_on_claude_inbox_timer_timeout)
	add_child(claude_inbox_timer)

func _on_claude_inbox_timer_timeout() -> void:
	_import_claude_code_events(false)

func _import_claude_code_events(show_empty_status: bool = true) -> void:
	var result: Dictionary = claude_inbox_coordinator.import_into_save(save_data, show_empty_status)
	if bool(result.get("skipped_by_setting", false)):
		return
	if not bool(result.get("ok", false)):
		if show_empty_status:
			hud.set_status("Claude inbox import failed: %s" % String(Array(result.get("errors", [])).front()))
		return
	var events := Array(result.get("events", []))
	if events.is_empty():
		if bool(result.get("checkpoint_changed", false)):
			_save()
		if show_empty_status:
			_add_rest_message_if_needed()
			_save()
			_refresh_views()
			hud.set_status("No new Claude Code events. Inbox: %s" % String(result.get("inbox_path", "")))
		return
	_apply_activity_events(events)
	var prefix := "Imported" if show_empty_status else "Auto imported"
	hud.set_status("%s %d Claude Code event(s)." % [prefix, events.size()])
	_save()
	_refresh_views()

func _add_tests_passed() -> void:
	var event = ActivityEventScript.new().setup(ActivityEventScript.TYPE_TESTS_PASSED, "manual")
	_apply_activity_events([event])
	hud.set_status("Passing tests logged.")
	_save()
	_refresh_views()

func _add_manual_reflection(note: String) -> void:
	if note == "":
		hud.set_status("短い振り返りを書いてください。")
		return
	var safe_note := note.substr(0, 160)
	var event = ActivityEventScript.new().setup(
		ActivityEventScript.TYPE_MANUAL_REFLECTION_ADDED,
		"manual",
		"",
		{"note": safe_note},
		ActivityEventScript.PRIVACY_MANUAL_NOTE,
	)
	_apply_activity_events([event])
	hud.set_status("Diary line added.")
	_save()
	_refresh_views()

func _remove_current_repository() -> void:
	var repositories: Array = Array(save_data.get("repositories", []))
	if repositories.is_empty():
		hud.set_status("登録済み repo はありません。")
		return
	var removed_repo := Dictionary(repositories.pop_front())
	save_data["repositories"] = repositories
	_save()
	_refresh_views()
	hud.set_status("Removed local repo: %s" % String(removed_repo.get("display_name", "local repo")))

func _delete_local_save() -> void:
	if not save_manager.delete_save():
		hud.set_status("保存データを削除できませんでした。")
		return
	save_data = save_manager.get_default_save()
	village_state = VillageStateScript.new().load_from_dict(Dictionary(save_data.get("village_state", {})))
	_refresh_views()
	hud.set_status("Local save deleted. 村は新しい朝に戻りました。")

func _dismiss_onboarding_guide() -> void:
	var was_dismissed := bool(save_data.get("onboarding_guide_dismissed", false))
	save_data["onboarding_guide_dismissed"] = true
	if not was_dismissed:
		var event = ActivityEventScript.new().setup(
			ActivityEventScript.TYPE_VILLAGE_STARTED,
			"onboarding",
			"",
			{"trigger": "start_village_button"},
		)
		_apply_activity_events([event])
	_save()
	_refresh_views()
	hud.set_status("Village started. 広場に小さな目印が置かれました。")

func _set_auto_import_claude_events(enabled: bool) -> void:
	var settings = UserSettingsScript.new().load_from_dict(Dictionary(save_data.get("settings", {})))
	settings.auto_import_claude_events = enabled
	save_data["settings"] = settings.to_dict()
	_save()
	_refresh_views()
	hud.set_status("Claude auto import %s." % ("on" if enabled else "off"))
	if enabled:
		_import_claude_code_events(false)

func _show_save_recovery_status_if_needed() -> void:
	if save_manager == null:
		return
	if String(save_manager.last_load_warning) == "":
		return
	hud.set_status("Local save recovered. Using safe defaults.")

func _apply_activity_events(activity_events: Array) -> void:
	var growth_events: Array = village_session_service.apply_activity_events(save_data, village_state, activity_events)
	if not growth_events.is_empty():
		call_deferred("_show_growth_events", growth_events.duplicate())

func _show_growth_events(growth_events: Array) -> void:
	if village_view != null and village_view.has_method("show_growth_events"):
		village_view.show_growth_events(growth_events)

func _add_rest_message_if_needed() -> void:
	village_session_service.add_rest_message_if_needed(save_data, village_state)

func _save() -> void:
	save_data["village_state"] = village_state.to_dict()
	save_manager.save_game(save_data)

func _refresh_views() -> void:
	village_view.set_village_state(village_state)
	hud.update_state(village_state, save_data)
