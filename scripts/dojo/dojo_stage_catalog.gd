class_name DojoStageCatalog
extends RefCounted
## Handcrafted 12-Trial Vader Immortal-style Lightsaber Dojo campaign + Endless Mastery wave generator.
##
## Tiers:
##   Trials 1-3  (Initiate)   : Marksman-H Training Remotes — 360 deg blaster deflection & timing.
##   Trials 4-6  (Padawan)    : Introduces Sparring Sentinel Duelists (VR physical blade clash & parry)
##                              + mixed Remote + Duelist encounters.
##   Trials 7-9  (Knight)     : Heavy Shielded Remotes, Force-throwable Power Cells & Republic Crates,
##                              flanking 501st Clone Marksmen & Thermal Detonator catch-and-return.
##   Trials 10-12 (Master)    : Synchronized multi-duelist blade clashes, Crimson Unblockable pressure,
##                              360 deg Remote + Duelist + Clone gauntlets, and Grand Master Trial.
##   Endless Mode             : Infinite escalating sanctuary waves with persisted high-wave record.

const TOTAL_STAGES := 12

const TIER_NAMES := {
	1: "INITIATE",
	2: "INITIATE",
	3: "INITIATE",
	4: "PADAWAN",
	5: "PADAWAN",
	6: "PADAWAN",
	7: "JEDI KNIGHT",
	8: "JEDI KNIGHT",
	9: "JEDI KNIGHT",
	10: "JEDI MASTER",
	11: "JEDI MASTER",
	12: "GRAND MASTER",
}


static func get_stage_count() -> int:
	return TOTAL_STAGES


static func get_boss_trial_config(boss_id: String = "darth_jar_jar") -> Dictionary:
	match boss_id:
		_:
			return {
				"stage": 13,
				"boss_id": "darth_jar_jar",
				"tier": "SECRET SITH BOSS",
				"title": "BONUS TRIAL — DARTH JAR JAR",
				"par_time": 115.0,
				"props": ["power_cell", "crate", "power_cell", "crate"],
				"waves": [
					{"remotes": ["striker", "heavy"], "duelists": ["darth_jar_jar"], "troopers": []},
				],
			}


static func get_stage_config(stage_num: int, endless: bool = false, endless_wave: int = 1) -> Dictionary:
	if endless:
		return _build_endless_wave(maxi(1, endless_wave))
	var idx := clampi(stage_num, 1, TOTAL_STAGES)
	match idx:
		1:
			return {
				"stage": 1,
				"tier": "INITIATE",
				"title": "TRIAL I — FIRST DEFLECTION",
				"par_time": 42.0,
				"props": [],
				"waves": [
					{"remotes": ["scout", "scout"], "duelists": [], "troopers": []},
					{"remotes": ["scout", "scout", "scout"], "duelists": [], "troopers": []},
				],
			}
		2:
			return {
				"stage": 2,
				"tier": "INITIATE",
				"title": "TRIAL II — SURROUNDED",
				"par_time": 52.0,
				"props": ["crate"],
				"waves": [
					{"remotes": ["scout", "scout", "striker"], "duelists": [], "troopers": []},
					{"remotes": ["scout", "striker", "striker"], "duelists": [], "troopers": []},
				],
			}
		3:
			return {
				"stage": 3,
				"tier": "INITIATE",
				"title": "TRIAL III — SHIELD BREAKER",
				"par_time": 58.0,
				"props": ["crate", "power_cell"],
				"waves": [
					{"remotes": ["scout", "heavy"], "duelists": [], "troopers": []},
					{"remotes": ["striker", "striker", "heavy"], "duelists": [], "troopers": []},
				],
			}
		4:
			return {
				"stage": 4,
				"tier": "PADAWAN",
				"title": "TRIAL IV — BLADE TO BLADE",
				"par_time": 62.0,
				"props": ["crate"],
				"waves": [
					{"remotes": ["scout"], "duelists": ["sentinel_padawan"], "troopers": []},
					{"remotes": ["scout", "scout"], "duelists": ["guardian_duelist"], "troopers": []},
				],
			}
		5:
			return {
				"stage": 5,
				"tier": "PADAWAN",
				"title": "TRIAL V — CROSSFIRE FORM",
				"par_time": 68.0,
				"props": ["crate", "power_cell"],
				"waves": [
					{"remotes": ["striker", "scout"], "duelists": ["sentinel_padawan"], "troopers": []},
					{"remotes": ["striker", "striker"], "duelists": ["guardian_duelist"], "troopers": []},
				],
			}
		6:
			return {
				"stage": 6,
				"tier": "PADAWAN",
				"title": "TRIAL VI — TWIN SHADOWS",
				"par_time": 75.0,
				"props": ["crate", "crate", "power_cell"],
				"waves": [
					{"remotes": ["scout", "heavy"], "duelists": ["sentinel_padawan"], "troopers": []},
					{"remotes": ["striker"], "duelists": ["sentinel_padawan", "shadow_duelist"], "troopers": []},
				],
			}
		7:
			return {
				"stage": 7,
				"tier": "JEDI KNIGHT",
				"title": "TRIAL VII — 501ST BREACH",
				"par_time": 72.0,
				"props": ["crate", "power_cell", "power_cell"],
				"waves": [
					{"remotes": ["scout", "scout"], "duelists": [], "troopers": ["501st", "501st"]},
					{"remotes": ["striker", "heavy"], "duelists": [], "troopers": ["501st", "501st", "501st"]},
				],
			}
		8:
			return {
				"stage": 8,
				"tier": "JEDI KNIGHT",
				"title": "TRIAL VIII — TELEKINETIC TEMPEST",
				"par_time": 78.0,
				"props": ["power_cell", "power_cell", "crate", "crate"],
				"waves": [
					{"remotes": ["heavy", "heavy", "striker"], "duelists": [], "troopers": ["501st", "501st"]},
					{"remotes": ["striker", "heavy"], "duelists": ["consular_duelist"], "troopers": ["501st", "501st"]},
				],
			}
		9:
			return {
				"stage": 9,
				"tier": "JEDI KNIGHT",
				"title": "TRIAL IX — TEMPLE GUARDIAN",
				"par_time": 85.0,
				"props": ["crate", "power_cell", "crate"],
				"waves": [
					{"remotes": ["striker", "striker"], "duelists": ["guardian_duelist"], "troopers": ["501st"]},
					{"remotes": ["heavy", "striker"], "duelists": ["temple_master"], "troopers": ["501st", "501st"]},
				],
			}
		10:
			return {
				"stage": 10,
				"tier": "JEDI MASTER",
				"title": "TRIAL X — CRIMSON GAUNTLET",
				"par_time": 92.0,
				"props": ["power_cell", "crate", "power_cell", "crate"],
				"waves": [
					{"remotes": ["striker", "heavy"], "duelists": ["shadow_duelist", "guardian_duelist"], "troopers": []},
					{"remotes": ["heavy", "striker", "striker"], "duelists": ["sith_construct"], "troopers": ["501st", "501st"]},
				],
			}
		11:
			return {
				"stage": 11,
				"tier": "JEDI MASTER",
				"title": "TRIAL XI — ORDER 66 SIMULATION",
				"par_time": 98.0,
				"props": ["power_cell", "power_cell", "crate", "crate"],
				"waves": [
					{"remotes": ["heavy", "striker"], "duelists": ["consular_duelist"], "troopers": ["501st", "501st", "501st"]},
					{"remotes": ["heavy", "heavy"], "duelists": ["sith_construct", "shadow_duelist"], "troopers": ["501st", "501st"]},
				],
			}
		_:
			return {
				"stage": 12,
				"tier": "GRAND MASTER",
				"title": "TRIAL XII — SANCTUM GRAND MASTER",
				"par_time": 115.0,
				"props": ["power_cell", "power_cell", "crate", "crate"],
				"waves": [
					{"remotes": ["striker", "striker", "heavy"], "duelists": ["guardian_duelist", "consular_duelist"], "troopers": ["501st"]},
					{"remotes": ["heavy", "heavy"], "duelists": ["temple_master", "sith_construct"], "troopers": ["501st", "501st"]},
					{"remotes": ["striker", "heavy", "heavy"], "duelists": ["grand_construct", "shadow_duelist"], "troopers": ["501st", "501st"]},
				],
			}


static func _build_endless_wave(wave_num: int) -> Dictionary:
	var w := maxi(1, wave_num)
	var remotes: Array = []
	var duelists: Array = []
	var troopers: Array = []
	var props: Array = ["power_cell", "crate"]
	if w >= 3:
		props.append("power_cell")
	if w >= 5:
		props.append("crate")

	var remote_count := mini(2 + int((w + 1) / 2), 6)
	for i in remote_count:
		if w >= 4 and (i % 3 == 2):
			remotes.append("heavy")
		elif w >= 2 and (i % 2 == 1):
			remotes.append("striker")
		else:
			remotes.append("scout")

	if w >= 2:
		var duel_pool := ["sentinel_padawan", "guardian_duelist", "shadow_duelist", "consular_duelist", "temple_master", "sith_construct", "grand_construct"]
		var duel_count := 1 if w < 5 else (2 if w < 10 else 3)
		for j in duel_count:
			var max_idx := mini(duel_pool.size() - 1, 1 + int(w / 2))
			var pick_idx := clampi((w + j * 2) % (max_idx + 1), 0, duel_pool.size() - 1)
			duelists.append(duel_pool[pick_idx])

	if w >= 3:
		var t_count := mini(1 + int((w - 2) / 2), 4)
		for _k in t_count:
			troopers.append("501st")

	return {
		"stage": w,
		"tier": "ENDLESS WAVE %d" % w,
		"title": "ENDLESS MASTERY — WAVE %d" % w,
		"par_time": 48.0 + float(w) * 6.0,
		"props": props,
		"waves": [
			{"remotes": remotes, "duelists": duelists, "troopers": troopers},
		],
	}


## Returns JediAppearance + combat tuning spec for a Dojo Sparring Duelist archetype.
static func get_duelist_spec(archetype: String) -> Dictionary:
	match archetype:
		"sentinel_padawan":
			return {
				"hp": 115.0,
				"posture": 70.0,
				"profile": {
					"body": "sentinel",
					"head": "jedi_armored_helmet",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 2,
					"tunic_tint_index": 1,
					"blade_color": "yellow",
					"hilt": "sentinel",
					"saber_preset": "custom",
				},
			}
		"guardian_duelist":
			return {
				"hp": 150.0,
				"posture": 95.0,
				"profile": {
					"body": "armored",
					"head": "jedi_armored_helmet",
					"hood": "down",
					"wear_robe": false,
					"robe_tint_index": 1,
					"tunic_tint_index": 2,
					"blade_color": "orange",
					"hilt": "guardian",
					"saber_preset": "custom",
				},
			}
		"consular_duelist":
			return {
				"hp": 145.0,
				"posture": 85.0,
				"profile": {
					"body": "male",
					"head": "keldor",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 0,
					"tunic_tint_index": 0,
					"blade_color": "green",
					"hilt": "consular",
					"saber_preset": "custom",
				},
			}
		"shadow_duelist":
			return {
				"hp": 140.0,
				"posture": 90.0,
				"profile": {
					"body": "sentinel",
					"head": "jedi_armored_helmet",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 3,
					"tunic_tint_index": 3,
					"blade_color": "white",
					"hilt": "sentinel",
					"saber_preset": "custom",
				},
			}
		"temple_master":
			return {
				"hp": 210.0,
				"posture": 125.0,
				"profile": {
					"body": "armored",
					"head": "jedi_armored_helmet",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 2,
					"tunic_tint_index": 1,
					"blade_color": "purple",
					"hilt": "master",
					"saber_preset": "custom",
				},
			}
		"sith_construct":
			return {
				"hp": 225.0,
				"posture": 130.0,
				"profile": {
					"body": "armored",
					"head": "zabrak",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 3,
					"tunic_tint_index": 3,
					"blade_color": "red",
					"blade_style": "unstable",
					"hilt": "guardian",
					"saber_preset": "custom",
				},
			}
		"darth_jar_jar":
			return {
				"hp": 420.0,
				"posture": 185.0,
				"hero_glb": "res://assets/characters/darth_jar_jar.glb",
				"double_blade": true,
				"profile": {
					"body": "sentinel",
					"head": "zabrak",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 3,
					"tunic_tint_index": 3,
					"blade_color": "red",
					"blade_style": "unstable",
					"hilt": "master",
					"saber_preset": "custom",
				},
			}
		_:
			# grand_construct
			return {
				"hp": 280.0,
				"posture": 155.0,
				"profile": {
					"body": "armored",
					"head": "jedi_armored_helmet",
					"hood": "up",
					"wear_robe": true,
					"robe_tint_index": 3,
					"tunic_tint_index": 3,
					"blade_color": "red",
					"blade_style": "darksaber",
					"hilt": "master",
					"saber_preset": "custom",
				},
			}


## Computes 1..3 Dojo Mastery Stars upon clearing a stage.
static func compute_stage_stars(hp_ratio: float, elapsed_sec: float, par_time: float, deflect_or_parry_count: int) -> int:
	var stars := 1
	if hp_ratio >= 0.65:
		stars += 1
	if (elapsed_sec <= par_time and hp_ratio >= 0.50) or (deflect_or_parry_count >= 2 and hp_ratio >= 0.80):
		stars += 1
	return clampi(stars, 1, 3)
