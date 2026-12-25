extends RefCounted
class_name ClaudeInboxCoordinator

const ClaudeCodeActivityIngestorScript = preload("res://scripts/activity/claude_code_activity_ingestor.gd")
const UserSettingsScript = preload("res://scripts/config/user_settings.gd")

const MAX_RECENT_IMPORTED_IDS := 500

var ingestor

func _init(custom_ingestor = null) -> void:
	ingestor = custom_ingestor if custom_ingestor != null else ClaudeCodeActivityIngestorScript.new()

func import_into_save(save_data: Dictionary, show_empty_status: bool = true) -> Dictionary:
	var settings = UserSettingsScript.new().load_from_dict(Dictionary(save_data.get("settings", {})))
	if not settings.auto_import_claude_events and not show_empty_status:
		return {
			"ok": true,
			"skipped_by_setting": true,
			"events": [],
			"errors": [],
			"checkpoint_changed": false,
			"inbox_path": "",
		}

	var imported_ids: Array = Array(save_data.get("imported_activity_event_ids", []))
	var known_ids := known_event_ids(save_data)
	var checkpoint := Dictionary(save_data.get("claude_activity_import_checkpoint", {}))
	var result: Dictionary = ingestor.import_events(known_ids, checkpoint)
	if not result["ok"]:
		return {
			"ok": false,
			"skipped_by_setting": false,
			"events": [],
			"errors": Array(result.get("errors", [])),
			"checkpoint_changed": false,
			"inbox_path": String(result.get("inbox_path", "")),
		}

	var events := Array(result.get("events", []))
	var new_ids := Array(result.get("imported_ids", []))
	var checkpoint_changed := bool(result.get("checkpoint_changed", false))
	if checkpoint_changed:
		save_data["claude_activity_import_checkpoint"] = Dictionary(result.get("checkpoint", {}))
	if not events.is_empty():
		save_data["imported_activity_event_ids"] = push_recent_imported_ids(imported_ids, new_ids)

	return {
		"ok": true,
		"skipped_by_setting": false,
		"events": events,
		"errors": Array(result.get("errors", [])),
		"checkpoint_changed": checkpoint_changed,
		"inbox_path": String(result.get("inbox_path", "")),
	}

func known_event_ids(save_data: Dictionary) -> Array:
	var lookup := {}
	var result: Array = []
	for id in Array(save_data.get("imported_activity_event_ids", [])):
		_add_known_id(result, lookup, String(id))
	for activity in Array(save_data.get("activity_events", [])):
		var activity_dict := Dictionary(activity)
		if String(activity_dict.get("source", "")) == "claude_code_hook":
			_add_known_id(result, lookup, String(activity_dict.get("id", "")))
	for growth_event in Array(save_data.get("growth_events", [])):
		var growth_dict := Dictionary(growth_event)
		var activity_event_id := String(growth_dict.get("activity_event_id", ""))
		if activity_event_id.begins_with("claude-"):
			_add_known_id(result, lookup, activity_event_id)
	return result

func push_recent_imported_ids(imported_ids: Array, new_ids: Array, max_ids: int = MAX_RECENT_IMPORTED_IDS) -> Array:
	var result := imported_ids.duplicate()
	for id in new_ids:
		var id_string := String(id)
		if id_string == "":
			continue
		while result.has(id_string):
			result.erase(id_string)
		result.push_front(id_string)
	while result.size() > max_ids:
		result.pop_back()
	return result

func _add_known_id(target: Array, lookup: Dictionary, id: String) -> void:
	if id == "" or lookup.has(id):
		return
	lookup[id] = true
	target.append(id)
