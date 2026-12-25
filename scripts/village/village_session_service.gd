extends RefCounted
class_name VillageSessionService

const GrowthRuleEngineScript = preload("res://scripts/village/growth_rule_engine.gd")
const ResidentMessageProviderScript = preload("res://scripts/dialogue/resident_message_provider.gd")
const UserSettingsScript = preload("res://scripts/config/user_settings.gd")

const MAX_STORED_EVENTS := 200

var growth_rule_engine
var resident_message_provider

func _init(custom_growth_rule_engine = null, custom_resident_message_provider = null) -> void:
	growth_rule_engine = custom_growth_rule_engine if custom_growth_rule_engine != null else GrowthRuleEngineScript.new()
	resident_message_provider = custom_resident_message_provider if custom_resident_message_provider != null else ResidentMessageProviderScript.new()

func apply_activity_events(
	save_data: Dictionary,
	village_state,
	activity_events: Array,
	max_history: int = MAX_STORED_EVENTS,
) -> Array:
	var growth_events: Array = growth_rule_engine.generate_growth_events(activity_events)
	var stored_activity: Array = Array(save_data.get("activity_events", []))
	var stored_growth: Array = Array(save_data.get("growth_events", []))

	for activity in activity_events:
		if activity != null and activity.has_method("to_dict"):
			stored_activity.push_front(activity.to_dict())

	for growth_event in growth_events:
		var message: String = resident_message_provider.message_for_growth_event(growth_event)
		village_state.apply_growth_event(growth_event, message)
		stored_growth.push_front(growth_event.to_dict())

	trim_array(stored_activity, max_history)
	trim_array(stored_growth, max_history)
	save_data["activity_events"] = stored_activity
	save_data["growth_events"] = stored_growth
	save_data["village_state"] = village_state.to_dict()
	return growth_events

func add_rest_message_if_needed(save_data: Dictionary, village_state) -> bool:
	var settings = UserSettingsScript.new().load_from_dict(Dictionary(save_data.get("settings", {})))
	if not settings.show_rest_day_messages:
		return false
	var latest: String = village_state.get_latest_resident_message()
	var rest_message: String = resident_message_provider.rest_day_message()
	if latest == rest_message:
		return false
	village_state.add_resident_message(rest_message)
	save_data["village_state"] = village_state.to_dict()
	return true

func trim_array(target: Array, max_size: int) -> void:
	while target.size() > max_size:
		target.pop_back()
