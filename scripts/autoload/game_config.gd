extends Node
## Global configuration, weighted Jedi randomization tables, customization catalogs, player settings,
## gameplay input blocking and atomic profile/settings persistence.

## Emitted after apply_settings() pushed the current settings to window, audio and viewport.
signal settings_changed()
## Emitted whenever the aggregated gameplay input block state flips.
signal gameplay_input_block_changed(blocked: bool)
## Emitted whenever Left-Handed Mode, VR dominant hand, or VR thumbstick swap changes.
signal handedness_changed(is_left_handed: bool)

const PROFILE_PATH := "user://jedi_profile.json"
const SETTINGS_PATH := "user://settings.json"
const PROFILE_SCHEMA_VERSION := 2
const SETTINGS_SCHEMA_VERSION := 6
const DEFAULT_TROOPER_KILL_TARGET := 50
const TOTAL_JEDI_SLOTS := 4
const TOTAL_TROOPER_SLOTS := 28
const MIN_TROOPER_COUNT := 4
const DEFAULT_TROOPER_COUNT := 8
const MAX_TROOPER_COUNT := 28

## Weighted NPC Jedi lightsaber blade colors (weights sum to 100):
## Blue 45%, Green 45%, Yellow 5%, Orange 4%, White 1%.
## Cyan, Purple, Indigo, Magenta & Red carry weight 0 (player-customizable Fallen Order Kyber crystals
## without altering canon NPC Temple Jedi blade rolls).
const BLADE_COLOR_WEIGHTS := [
	{"id": "blue",    "name": "Guardian Blue",       "weight": 45, "color": Color(0.18, 0.56, 1.00)},
	{"id": "cyan",    "name": "Classic Cyan",        "weight": 0,  "color": Color(0.24, 0.88, 1.00)},
	{"id": "green",   "name": "Consular Green",      "weight": 45, "color": Color(0.16, 0.96, 0.30)},
	{"id": "yellow",  "name": "Sentinel Yellow",     "weight": 5,  "color": Color(1.00, 0.86, 0.14)},
	{"id": "orange",  "name": "Sunset Orange",       "weight": 4,  "color": Color(1.00, 0.42, 0.08)},
	{"id": "purple",  "name": "Mace Windu Purple",   "weight": 0,  "color": Color(0.62, 0.16, 1.00)},
	{"id": "indigo",  "name": "Fallen Order Indigo", "weight": 0,  "color": Color(0.32, 0.24, 1.00)},
	{"id": "magenta", "name": "Amethyst Magenta",    "weight": 0,  "color": Color(0.94, 0.14, 0.74)},
	{"id": "white",   "name": "Ahsoka White",        "weight": 1,  "color": Color(0.92, 0.96, 1.00)},
	{"id": "red",     "name": "Crimson Red",         "weight": 0,  "color": Color(0.98, 0.08, 0.08)},
]

const KYBER_CRYSTAL_GLB_PATH := "res://assets/weapons/saber_parts/kyber_crystal.glb"

## Canon-inspired acoustic signatures per Kyber crystal (distinct ignite, hum, overtone layer, retract & swing pitch).
const KYBER_ACOUSTIC_PROFILES := {
	"blue":    {"ignite_pitch": 1.00, "retract_pitch": 1.00, "hum_pitch": 1.00, "swing_pitch": 1.00, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 0.98, "overtone_db": -25.0, "select_sfx": "kyber_select_blue"},
	"cyan":    {"ignite_pitch": 1.13, "retract_pitch": 1.11, "hum_pitch": 1.09, "swing_pitch": 1.08, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 1.12, "overtone_db": -17.5, "select_sfx": "kyber_select_cyan"},
	"green":   {"ignite_pitch": 1.11, "retract_pitch": 1.04, "hum_pitch": 0.96, "swing_pitch": 1.04, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 1.04, "overtone_db": -22.0, "select_sfx": "kyber_select_green"},
	"yellow":  {"ignite_pitch": 1.04, "retract_pitch": 1.02, "hum_pitch": 1.03, "swing_pitch": 1.02, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 0.92, "overtone_db": -19.0, "select_sfx": "kyber_select_yellow"},
	"orange":  {"ignite_pitch": 0.87, "retract_pitch": 0.88, "hum_pitch": 0.86, "swing_pitch": 0.90, "overtone_sfx": "saber_hum_deep",     "overtone_pitch": 0.96, "overtone_db": -17.0, "select_sfx": "kyber_select_orange"},
	"purple":  {"ignite_pitch": 0.89, "retract_pitch": 0.90, "hum_pitch": 0.89, "swing_pitch": 0.92, "overtone_sfx": "saber_hum_deep",     "overtone_pitch": 1.04, "overtone_db": -16.5, "select_sfx": "kyber_select_purple"},
	"indigo":  {"ignite_pitch": 0.94, "retract_pitch": 0.93, "hum_pitch": 0.93, "swing_pitch": 0.95, "overtone_sfx": "saber_hum_deep",     "overtone_pitch": 1.12, "overtone_db": -18.5, "select_sfx": "kyber_select_indigo"},
	"magenta": {"ignite_pitch": 1.09, "retract_pitch": 1.07, "hum_pitch": 1.07, "swing_pitch": 1.06, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 1.08, "overtone_db": -19.5, "select_sfx": "kyber_select_magenta"},
	"white":   {"ignite_pitch": 1.19, "retract_pitch": 1.16, "hum_pitch": 1.16, "swing_pitch": 1.14, "overtone_sfx": "saber_hum_bright",   "overtone_pitch": 1.24, "overtone_db": -15.5, "select_sfx": "kyber_select_white"},
	"red":     {"ignite_pitch": 0.79, "retract_pitch": 0.81, "hum_pitch": 0.81, "swing_pitch": 0.85, "overtone_sfx": "saber_hum_deep",     "overtone_pitch": 0.86, "overtone_db": -14.5, "select_sfx": "kyber_select_red"},
}

const HILT_CATALOG := [
	{"id": "guardian", "name": "Temple Guardian Hilt", "path": "res://assets/weapons/hilt_guardian.glb"},
	{"id": "sentinel", "name": "Sentinel Ribbed Hilt", "path": "res://assets/weapons/hilt_sentinel.glb"},
	{"id": "consular", "name": "Consular Emitter Hilt", "path": "res://assets/weapons/hilt_consular.glb"},
	{"id": "master",   "name": "Master Thin-Neck Hilt", "path": "res://assets/weapons/hilt_master.glb"},
]

## Jedi: Fallen Order / Survivor-Grade Modular Lightsaber Forge Catalogs
## 46 combinable sculpted parts (13 Emitters + 11 Switches + 11 Sleeves + 11 Pommels = 17,303 combinations),
## 12 PBR Metals, 8 Grip Materials, 4 Wear Conditions, 4 Blade Styles (incl. Mandalorian Darksaber!), and 10 Iconic Presets.
const SABER_EMITTER_CATALOG := [
	{"id": "anakin_graflex",  "name": "Anakin Graflex Shroud",     "path": "res://assets/weapons/saber_parts/emitter_anakin_graflex.glb",  "has_crossguard": false},
	{"id": "graflex_hero",    "name": "Skywalker Hero Graflex",    "path": "res://assets/weapons/saber_parts/emitter_graflex_hero.glb",    "has_crossguard": false},
	{"id": "darksaber",       "name": "Mandalorian Darksaber",     "path": "res://assets/weapons/saber_parts/emitter_darksaber.glb",       "has_crossguard": false, "is_darksaber": true},
	{"id": "sovereign",       "name": "Sovereign Electrum Hood",   "path": "res://assets/weapons/saber_parts/emitter_sovereign.glb",       "has_crossguard": false},
	{"id": "obiwan_thinneck", "name": "Obi-Wan Thin-Neck",         "path": "res://assets/weapons/saber_parts/emitter_obiwan_thinneck.glb", "has_crossguard": false},
	{"id": "luke_v2",         "name": "Luke ROTJ Copper-Neck",     "path": "res://assets/weapons/saber_parts/emitter_luke_v2.glb",         "has_crossguard": false},
	{"id": "mace_electrum",   "name": "Mace Windu Electrum",       "path": "res://assets/weapons/saber_parts/emitter_mace_electrum.glb",   "has_crossguard": false},
	{"id": "rey_scavenger",   "name": "Rey Scavenger Cog",         "path": "res://assets/weapons/saber_parts/emitter_rey_scavenger.glb",   "has_crossguard": false},
	{"id": "kylo_crossguard", "name": "Kylo Ren Crossguard",       "path": "res://assets/weapons/saber_parts/emitter_kylo_crossguard.glb", "has_crossguard": true},
	{"id": "kanan_shroud",    "name": "Kanan Jarrus Guard",        "path": "res://assets/weapons/saber_parts/emitter_kanan_shroud.glb",    "has_crossguard": false},
	{"id": "ahsoka_fluted",   "name": "Ahsoka Fluted Crown",       "path": "res://assets/weapons/saber_parts/emitter_ahsoka_fluted.glb",   "has_crossguard": false},
	{"id": "sentinel_temple", "name": "Temple Guard Crest",        "path": "res://assets/weapons/saber_parts/emitter_sentinel_temple.glb", "has_crossguard": false},
	{"id": "high_republic",   "name": "High Republic Cross",       "path": "res://assets/weapons/saber_parts/emitter_high_republic.glb",   "has_crossguard": false},
]

const SABER_SWITCH_CATALOG := [
	{"id": "graflex_clamp",      "name": "Graflex Activation Clamp",  "path": "res://assets/weapons/saber_parts/switch_graflex_clamp.glb"},
	{"id": "graflex_knurled",    "name": "Graflex Knurled PCB Box",   "path": "res://assets/weapons/saber_parts/switch_graflex_knurled.glb"},
	{"id": "darksaber",          "name": "Darksaber Beskar Switch",   "path": "res://assets/weapons/saber_parts/switch_darksaber.glb"},
	{"id": "sovereign",          "name": "Sovereign Collar & Rail",   "path": "res://assets/weapons/saber_parts/switch_sovereign.glb"},
	{"id": "obiwan_clamp",       "name": "Kenobi Bubble-Card Box",    "path": "res://assets/weapons/saber_parts/switch_obiwan_clamp.glb"},
	{"id": "luke_control",       "name": "ROTJ Arrow Control Box",    "path": "res://assets/weapons/saber_parts/switch_luke_control.glb"},
	{"id": "mace_gold_band",     "name": "Electrum Gold Collar",      "path": "res://assets/weapons/saber_parts/switch_mace_gold_band.glb"},
	{"id": "rey_twist_gear",     "name": "Scavenger Twist Gear",      "path": "res://assets/weapons/saber_parts/switch_rey_twist_gear.glb"},
	{"id": "kylo_vented",        "name": "Ren Scorched Conduit Box",  "path": "res://assets/weapons/saber_parts/switch_kylo_vented.glb"},
	{"id": "kanan_emitter_lock", "name": "Kanan Bayonet Coupler",     "path": "res://assets/weapons/saber_parts/switch_kanan_emitter_lock.glb"},
	{"id": "consular_plate",     "name": "Temple Consular Plate",     "path": "res://assets/weapons/saber_parts/switch_consular_plate.glb"},
]

const SABER_SLEEVE_CATALOG := [
	{"id": "t_track_grips",      "name": "Graflex 7-Fin T-Tracks",    "path": "res://assets/weapons/saber_parts/sleeve_t_track_grips.glb"},
	{"id": "darksaber",          "name": "Darksaber Stepped Beskar",  "path": "res://assets/weapons/saber_parts/sleeve_darksaber.glb"},
	{"id": "sovereign",          "name": "Sovereign 16-Ring Fluted",  "path": "res://assets/weapons/saber_parts/sleeve_sovereign.glb"},
	{"id": "rotj_grenade",       "name": "ROTJ Grenade & Brushed",    "path": "res://assets/weapons/saber_parts/sleeve_rotj_grenade.glb"},
	{"id": "grenade_ribbed",     "name": "Kenobi Grenade Section",    "path": "res://assets/weapons/saber_parts/sleeve_grenade_ribbed.glb"},
	{"id": "mace_rubber_bars",   "name": "Windu Ribbed Grip",         "path": "res://assets/weapons/saber_parts/sleeve_mace_rubber_bars.glb"},
	{"id": "rey_cloth_wrap",     "name": "Jakku Cloth Wrap",          "path": "res://assets/weapons/saber_parts/sleeve_rey_cloth_wrap.glb"},
	{"id": "kylo_scarred_steel", "name": "Ren Scarred Forged Steel",  "path": "res://assets/weapons/saber_parts/sleeve_kylo_scarred_steel.glb"},
	{"id": "kanan_ridged",       "name": "Kanan Tactical Ridges",     "path": "res://assets/weapons/saber_parts/sleeve_kanan_ridged.glb"},
	{"id": "leather_wrap",       "name": "Coruscant Leather Wrap",    "path": "res://assets/weapons/saber_parts/sleeve_leather_wrap.glb"},
	{"id": "wood_brylark",       "name": "Wookiee Brylark Wood",      "path": "res://assets/weapons/saber_parts/sleeve_wood_brylark.glb"},
]

const SABER_POMMEL_CATALOG := [
	{"id": "graflex_dring",     "name": "Graflex D-Ring Base",      "path": "res://assets/weapons/saber_parts/pommel_graflex_dring.glb"},
	{"id": "darksaber",         "name": "Darksaber Beskar Cap",     "path": "res://assets/weapons/saber_parts/pommel_darksaber.glb"},
	{"id": "sovereign",         "name": "Sovereign Riveted Dome",   "path": "res://assets/weapons/saber_parts/pommel_sovereign.glb"},
	{"id": "rotj_lug_cap",      "name": "ROTJ 6-Lug Weathered Cap", "path": "res://assets/weapons/saber_parts/pommel_rotj_lug_cap.glb"},
	{"id": "obiwan_gear_cube",  "name": "Kenobi 8-Cube Gear Cap",   "path": "res://assets/weapons/saber_parts/pommel_obiwan_gear_cube.glb"},
	{"id": "luke_beveled_cap",  "name": "ROTJ Tri-Ring Pommel",     "path": "res://assets/weapons/saber_parts/pommel_luke_beveled_cap.glb"},
	{"id": "mace_electrum_cap", "name": "Electrum Stepped Cap",     "path": "res://assets/weapons/saber_parts/pommel_mace_electrum_cap.glb"},
	{"id": "rey_lug_cap",       "name": "Scavenger Lug Pommel",     "path": "res://assets/weapons/saber_parts/pommel_rey_lug_cap.glb"},
	{"id": "kylo_jagged_vent",  "name": "Ren Jagged Vent Pommel",   "path": "res://assets/weapons/saber_parts/pommel_kylo_jagged_vent.glb"},
	{"id": "kanan_flat_cap",    "name": "Kanan Covertec Cap",       "path": "res://assets/weapons/saber_parts/pommel_kanan_flat_cap.glb"},
	{"id": "spiked_crown",      "name": "High Republic Crown",      "path": "res://assets/weapons/saber_parts/pommel_spiked_crown.glb"},
]

const SABER_METAL_CATALOG := [
	{"id": "alloy_chrome",    "name": "Alloy Chrome",         "color": Color(0.84, 0.86, 0.90), "metallic": 0.96, "roughness": 0.16, "detail": "brushed"},
	{"id": "beskar_steel",    "name": "Beskar Steel",         "color": Color(0.58, 0.62, 0.67), "metallic": 0.92, "roughness": 0.24, "detail": "brushed"},
	{"id": "durasteel_matte", "name": "Matte Durasteel",      "color": Color(0.42, 0.44, 0.47), "metallic": 0.84, "roughness": 0.42, "detail": "brushed"},
	{"id": "electrum_gold",   "name": "Electrum Gold",        "color": Color(0.91, 0.74, 0.30), "metallic": 0.96, "roughness": 0.18, "detail": "brushed"},
	{"id": "imperial_black",  "name": "Imperial Black",       "color": Color(0.11, 0.115, 0.13), "metallic": 0.78, "roughness": 0.32, "detail": "brushed"},
	{"id": "bronzed_copper",  "name": "Bronzed Copper",       "color": Color(0.76, 0.44, 0.24), "metallic": 0.92, "roughness": 0.26, "detail": "brushed"},
	{"id": "coruscant_bronze","name": "Coruscant Bronze",     "color": Color(0.62, 0.48, 0.28), "metallic": 0.88, "roughness": 0.30, "detail": "brushed"},
	{"id": "pearl_silver",    "name": "Pearl Silver",         "color": Color(0.92, 0.93, 0.95), "metallic": 0.94, "roughness": 0.12, "detail": "brushed"},
	{"id": "titanium_slate",  "name": "Titanium Slate",       "color": Color(0.28, 0.32, 0.38), "metallic": 0.86, "roughness": 0.34, "detail": "brushed"},
	{"id": "doonium_dark",    "name": "Scorched Doonium",     "color": Color(0.16, 0.15, 0.16), "metallic": 0.82, "roughness": 0.46, "detail": "brushed"},
	{"id": "brylark_wood",    "name": "Brylark Wood",         "color": Color(0.42, 0.26, 0.14), "metallic": 0.04, "roughness": 0.56, "detail": "wood"},
	{"id": "ceramic_white",   "name": "Temple Ceramic White", "color": Color(0.88, 0.86, 0.81), "metallic": 0.08, "roughness": 0.22, "detail": "none"},
]

const SABER_GRIP_CATALOG := [
	{"id": "matte_rubber",         "name": "Matte Black Rubber",   "color": Color(0.032, 0.034, 0.038), "metallic": 0.02, "roughness": 0.82, "detail": "none"},
	{"id": "bantha_leather_brown", "name": "Bantha Leather Brown", "color": Color(0.24, 0.12, 0.06),    "metallic": 0.02, "roughness": 0.74, "detail": "leather"},
	{"id": "bantha_leather_black", "name": "Bantha Leather Black", "color": Color(0.045, 0.042, 0.042), "metallic": 0.03, "roughness": 0.70, "detail": "leather"},
	{"id": "jakku_cloth_tan",      "name": "Jakku Cloth Wrap",     "color": Color(0.52, 0.44, 0.33),    "metallic": 0.01, "roughness": 0.88, "detail": "cloth"},
	{"id": "obsidian_weave",       "name": "Obsidian Weave",       "color": Color(0.065, 0.070, 0.082), "metallic": 0.18, "roughness": 0.58, "detail": "leather"},
	{"id": "brylark_wood",         "name": "Carved Brylark Wood",  "color": Color(0.36, 0.20, 0.10),    "metallic": 0.02, "roughness": 0.62, "detail": "wood"},
	{"id": "electrum_gold",        "name": "Electrum Filigree",    "color": Color(0.88, 0.72, 0.28),    "metallic": 0.94, "roughness": 0.22, "detail": "brushed"},
	{"id": "scorched_iron",        "name": "Scorched Forged Iron", "color": Color(0.11, 0.105, 0.115),  "metallic": 0.76, "roughness": 0.50, "detail": "brushed"},
]

const SABER_WEAR_CATALOG := [
	{"id": "pristine",       "name": "Pristine",       "rough_add": -0.05, "dark_mul": 1.02, "metal_mul": 1.00, "normal_depth": 0.35},
	{"id": "well_kept",      "name": "Well Kept",      "rough_add":  0.00, "dark_mul": 1.00, "metal_mul": 1.00, "normal_depth": 0.65},
	{"id": "worn",           "name": "Field Worn",     "rough_add":  0.10, "dark_mul": 0.90, "metal_mul": 0.92, "normal_depth": 1.05},
	{"id": "battle_scarred", "name": "Battle-Scarred", "rough_add":  0.20, "dark_mul": 0.78, "metal_mul": 0.82, "normal_depth": 1.45},
]

const SABER_BLADE_STYLE_CATALOG := [
	{"id": "standard",      "name": "Standard Plasma"},
	{"id": "unstable",      "name": "Unstable Cracked Kyber"},
	{"id": "high_republic", "name": "High Republic Pure"},
	{"id": "darksaber",     "name": "Darksaber (Black Katana)"},
]

const SABER_PRESET_CATALOG := [
	{"id": "custom", "name": "Custom Build"},
	{
		"id": "anakin", "name": "Anakin Skywalker (Graflex)",
		"saber_emitter": "graflex_hero",   "saber_switch": "graflex_knurled",
		"saber_sleeve": "t_track_grips",   "saber_pommel": "graflex_dring",
		"saber_primary_mat": "alloy_chrome", "saber_secondary_mat": "bronzed_copper",
		"saber_grip_mat": "matte_rubber",    "saber_wear": "well_kept",
		"blade_color": "blue", "blade_style": "standard", "hilt": "guardian",
	},
	{
		"id": "darksaber", "name": "Mandalorian Darksaber",
		"saber_emitter": "darksaber",      "saber_switch": "darksaber",
		"saber_sleeve": "darksaber",       "saber_pommel": "darksaber",
		"saber_primary_mat": "imperial_black", "saber_secondary_mat": "titanium_slate",
		"saber_grip_mat": "bantha_leather_black", "saber_wear": "well_kept",
		"blade_color": "white", "blade_style": "darksaber", "hilt": "sentinel",
	},
	{
		"id": "sovereign", "name": "Sovereign Electrum Master",
		"saber_emitter": "sovereign",      "saber_switch": "sovereign",
		"saber_sleeve": "sovereign",       "saber_pommel": "sovereign",
		"saber_primary_mat": "pearl_silver", "saber_secondary_mat": "electrum_gold",
		"saber_grip_mat": "matte_rubber",     "saber_wear": "pristine",
		"blade_color": "red", "blade_style": "standard", "hilt": "consular",
	},
	{
		"id": "obiwan", "name": "Obi-Wan Kenobi (Ep. III)",
		"saber_emitter": "obiwan_thinneck", "saber_switch": "obiwan_clamp",
		"saber_sleeve": "grenade_ribbed",   "saber_pommel": "obiwan_gear_cube",
		"saber_primary_mat": "alloy_chrome", "saber_secondary_mat": "coruscant_bronze",
		"saber_grip_mat": "matte_rubber",    "saber_wear": "well_kept",
		"blade_color": "blue", "blade_style": "standard", "hilt": "master",
	},
	{
		"id": "luke", "name": "Luke Skywalker (ROTJ)",
		"saber_emitter": "luke_v2",       "saber_switch": "luke_control",
		"saber_sleeve": "rotj_grenade",   "saber_pommel": "rotj_lug_cap",
		"saber_primary_mat": "alloy_chrome",   "saber_secondary_mat": "bronzed_copper",
		"saber_grip_mat": "matte_rubber",      "saber_wear": "well_kept",
		"blade_color": "green", "blade_style": "standard", "hilt": "master",
	},
	{
		"id": "mace", "name": "Mace Windu (Electrum)",
		"saber_emitter": "mace_electrum",    "saber_switch": "mace_gold_band",
		"saber_sleeve": "mace_rubber_bars",  "saber_pommel": "mace_electrum_cap",
		"saber_primary_mat": "pearl_silver", "saber_secondary_mat": "electrum_gold",
		"saber_grip_mat": "matte_rubber",    "saber_wear": "pristine",
		"blade_color": "purple", "blade_style": "standard", "hilt": "consular",
	},
	{
		"id": "rey", "name": "Rey Skywalker (Scavenger)",
		"saber_emitter": "rey_scavenger",  "saber_switch": "rey_twist_gear",
		"saber_sleeve": "rey_cloth_wrap",  "saber_pommel": "rey_lug_cap",
		"saber_primary_mat": "imperial_black", "saber_secondary_mat": "titanium_slate",
		"saber_grip_mat": "jakku_cloth_tan",   "saber_wear": "worn",
		"blade_color": "yellow", "blade_style": "standard", "hilt": "sentinel",
	},
	{
		"id": "kylo", "name": "Kylo Ren (Crossguard)",
		"saber_emitter": "kylo_crossguard",    "saber_switch": "kylo_vented",
		"saber_sleeve": "kylo_scarred_steel",  "saber_pommel": "kylo_jagged_vent",
		"saber_primary_mat": "doonium_dark",   "saber_secondary_mat": "titanium_slate",
		"saber_grip_mat": "scorched_iron",     "saber_wear": "battle_scarred",
		"blade_color": "red", "blade_style": "unstable", "hilt": "sentinel",
	},
	{
		"id": "kanan", "name": "Kanan Jarrus (Ezra's Master)",
		"saber_emitter": "kanan_shroud",       "saber_switch": "kanan_emitter_lock",
		"saber_sleeve": "kanan_ridged",        "saber_pommel": "kanan_flat_cap",
		"saber_primary_mat": "beskar_steel",   "saber_secondary_mat": "imperial_black",
		"saber_grip_mat": "bantha_leather_black", "saber_wear": "worn",
		"blade_color": "cyan", "blade_style": "standard", "hilt": "guardian",
	},
	{
		"id": "temple_guard", "name": "Jedi Temple Guard",
		"saber_emitter": "sentinel_temple",  "saber_switch": "consular_plate",
		"saber_sleeve": "wood_brylark",      "saber_pommel": "spiked_crown",
		"saber_primary_mat": "ceramic_white", "saber_secondary_mat": "electrum_gold",
		"saber_grip_mat": "electrum_gold",    "saber_wear": "pristine",
		"blade_color": "yellow", "blade_style": "high_republic", "hilt": "consular",
	},
]

const BODY_CATALOG := [
	{"id": "male",     "name": "Male Jedi Robes",     "path": "res://assets/characters/jedi_body_male.glb"},
	{"id": "female",   "name": "Female Jedi Robes",   "path": "res://assets/characters/jedi_body_female.glb"},
	{"id": "armored",  "name": "Armored Jedi Knight", "path": "res://assets/characters/jedi_body_armored.glb"},
	{"id": "sentinel", "name": "Jedi Sentinel Coat",  "path": "res://assets/characters/jedi_body_sentinel.glb"},
]

const HEAD_CATALOG := [
	{"id": "human_male_a",        "name": "Obi-Wan Kenobi",         "species": "human",  "gender": "male",   "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_human_male_a.glb"},
	{"id": "human_male_b",        "name": "Anakin Skywalker",       "species": "human",  "gender": "male",   "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_human_male_b.glb"},
	{"id": "human_male_c",        "name": "Mace Windu",             "species": "human",  "gender": "male",   "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_human_male_c.glb"},
	{"id": "jedi_armored_helmet", "name": "Armored Jedi Helmet",    "species": "helmet", "gender": "unisex", "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_jedi_armored_helmet.glb"},
	{"id": "mh_female_caucasian", "name": "Jedi Knight (Woman A)",  "species": "human",  "gender": "female", "supports_modular_hair": true,  "default_hair": "braid_guardian",    "default_hair_color_index": 2, "path": "res://assets/characters/jedi_heads/head_mh_female_caucasian.glb"},
	{"id": "mh_female_asian",     "name": "Jedi Consular (Woman B)","species": "human",  "gender": "female", "supports_modular_hair": true,  "default_hair": "bob_consular",      "default_hair_color_index": 0, "path": "res://assets/characters/jedi_heads/head_mh_female_asian.glb"},
	{"id": "mh_female_african",   "name": "Jedi Sentinel (Woman C)","species": "human",  "gender": "female", "supports_modular_hair": true,  "default_hair": "afro_knight",       "default_hair_color_index": 0, "path": "res://assets/characters/jedi_heads/head_mh_female_african.glb"},
	{"id": "mh_male_young",       "name": "Jedi Padawan (Man A)",   "species": "human",  "gender": "male",   "supports_modular_hair": true,  "default_hair": "messy_padawan",     "default_hair_color_index": 1, "path": "res://assets/characters/jedi_heads/head_mh_male_young.glb"},
	{"id": "mh_male_asian",       "name": "Jedi Guardian (Man B)",  "species": "human",  "gender": "male",   "supports_modular_hair": true,  "default_hair": "short_knight",      "default_hair_color_index": 0, "path": "res://assets/characters/jedi_heads/head_mh_male_asian.glb"},
	{"id": "mh_male_elder",       "name": "Jedi Master (Elder)",    "species": "human",  "gender": "male",   "supports_modular_hair": true,  "default_hair": "long_master",       "default_hair_color_index": 5, "path": "res://assets/characters/jedi_heads/head_mh_male_elder.glb"},
	{"id": "togruta",             "name": "Togruta Jedi",           "species": "togruta","gender": "female", "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_togruta.glb"},
	{"id": "zabrak",              "name": "Iridonian Zabrak",       "species": "zabrak", "gender": "male",   "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_zabrak.glb"},
	{"id": "keldor",              "name": "Kel Dor Master",         "species": "keldor", "gender": "male",   "supports_modular_hair": false, "path": "res://assets/characters/jedi_heads/head_keldor.glb"},
]

const JEDI_BEARD_CATALOG := [
	{"id": "none",   "name": "Clean Shaven",       "path": ""},
	{"id": "obiwan", "name": "Ep. III Full Beard", "path": "res://assets/characters/jedi_facial/beard_obiwan.glb"},
	{"id": "quigon", "name": "Master Goatee",      "path": "res://assets/characters/jedi_facial/beard_quigon.glb"},
	{"id": "short",  "name": "Knight Short Beard", "path": "res://assets/characters/jedi_facial/beard_short.glb"},
]

const JEDI_SCAR_CATALOG := [
	{"id": "none",       "name": "No Scar"},
	{"id": "eye_scar",   "name": "Skywalker Eye Scar"},
	{"id": "cheek_scar", "name": "Veteran Cheek Scar"},
]

const JEDI_SKIN_TONES := [
	{"id": "default", "name": "Natural Default", "tint": Color(1.00, 1.00, 1.00)},
	{"id": "fair",    "name": "Fair Porcelain",  "tint": Color(1.06, 1.03, 1.01)},
	{"id": "warm",    "name": "Tatooine Warm",   "tint": Color(0.96, 0.88, 0.80)},
	{"id": "olive",   "name": "Coruscant Olive", "tint": Color(0.88, 0.80, 0.68)},
	{"id": "bronze",  "name": "Sun-Kissed Tan",  "tint": Color(0.76, 0.62, 0.50)},
	{"id": "deep",    "name": "Deep Umber",      "tint": Color(0.56, 0.44, 0.36)},
]

const JEDI_BRAID_CATALOG := [
	{"id": "none",  "name": "None",          "path": ""},
	{"id": "braid", "name": "Padawan Braid", "path": "res://assets/characters/jedi_facial/padawan_braid.glb"},
]

const HAIR_CATALOG := [
	{"id": "default",           "name": "Default / Head Hair",    "path": "",                                                           "opaque": false},
	{"id": "short_knight",      "name": "Short Jedi Crop",        "path": "res://assets/characters/jedi_hair/hair_short_knight.glb",      "opaque": false},
	{"id": "messy_padawan",     "name": "Messy Padawan Cut",      "path": "res://assets/characters/jedi_hair/hair_messy_padawan.glb",     "opaque": false},
	{"id": "bob_consular",      "name": "Consular Sleek Bob",     "path": "res://assets/characters/jedi_hair/hair_bob_consular.glb",      "opaque": false},
	{"id": "braid_guardian",    "name": "Guardian Hair Bun",      "path": "res://assets/characters/jedi_hair/hair_braid_guardian.glb",    "opaque": true},
	{"id": "ponytail_sentinel", "name": "Sentinel High Ponytail", "path": "res://assets/characters/jedi_hair/hair_ponytail_sentinel.glb", "opaque": false},
	{"id": "long_master",       "name": "Master Long Flow",       "path": "res://assets/characters/jedi_hair/hair_long_master.glb",       "opaque": false},
	{"id": "afro_knight",       "name": "Coiled Natural Afro",    "path": "res://assets/characters/jedi_hair/hair_afro_knight.glb",       "opaque": false},
]

const HAIR_COLORS := [
	Color(0.11, 0.10, 0.10),  # Obsidian Black
	Color(0.28, 0.19, 0.12),  # Dark Brown
	Color(0.50, 0.25, 0.13),  # Chestnut Auburn
	Color(0.80, 0.66, 0.38),  # Warm Blonde
	Color(0.56, 0.42, 0.26),  # Sandy Light Brown
	Color(0.76, 0.77, 0.80),  # Elder Silver
]
const HAIR_COLOR_NAMES := ["Obsidian Black", "Dark Brown", "Chestnut Auburn", "Warm Blonde", "Sandy Brown", "Elder Silver"]

const HOOD_CATALOG := [
	{"id": "up",   "name": "Hood Up",   "path": "res://assets/characters/jedi_hood_up.glb"},
	{"id": "down", "name": "Hood Down", "path": "res://assets/characters/jedi_hood_down.glb"},
	{"id": "none", "name": "No Hood",   "path": ""},
]

const OUTER_ROBE_CATALOG := [
	{"id": "on",  "name": "Worn (Full Cloak)",    "wear_robe": true},
	{"id": "off", "name": "No Robe (Tunic Only)", "wear_robe": false},
]

const CLONE_SKINS_MANIFEST_PATH := "res://assets/characters/clone_skins/clone_skins_manifest.json"

## Battlefront II (2017) Modular Phase II Clone Trooper Customization Catalogs.
## Helmet, Torso, and Legs each support independent Marking patterns + Legion/Shiny colors,
## plus film-grade 3D tactical gear (Visor, Backpack, Kama waist cape, Shoulder Pauldron).
const CLONE_LEGION_COLORS := [
	{"id": "shiny",           "name": "Shiny White",      "color": Color(0.92, 0.93, 0.91), "is_shiny": true},
	{"id": "501st",           "name": "501st Blue",       "color": Color(0.09, 0.27, 0.64), "is_shiny": false},
	{"id": "coruscant_guard", "name": "Coruscant Red",    "color": Color(0.62, 0.055, 0.085), "is_shiny": false},
	{"id": "212th",           "name": "212th Orange",     "color": Color(0.86, 0.45, 0.04), "is_shiny": false},
	{"id": "41st",            "name": "41st Green",       "color": Color(0.24, 0.42, 0.13), "is_shiny": false},
	{"id": "327th",           "name": "327th Yellow",     "color": Color(0.82, 0.64, 0.08), "is_shiny": false},
	{"id": "104th",           "name": "104th Grey",       "color": Color(0.32, 0.36, 0.41), "is_shiny": false},
	{"id": "187th",           "name": "187th Purple",     "color": Color(0.36, 0.10, 0.44), "is_shiny": false},
	{"id": "shadow",          "name": "Shadow Black",     "color": Color(0.09, 0.10, 0.12), "is_shiny": false},
]

const CLONE_HELMET_MARKINGS := [
	{"id": "none",        "name": "Clean / Shiny",          "pattern_idx": 0},
	{"id": "501st",       "name": "501st Classic",          "pattern_idx": 1},
	{"id": "shock_guard", "name": "Coruscant Guard",        "pattern_idx": 2},
	{"id": "212th",       "name": "212th Arrow",            "pattern_idx": 3},
	{"id": "41st",        "name": "41st Twin-V",            "pattern_idx": 4},
	{"id": "commander",   "name": "Commander Crest",        "pattern_idx": 5},
	{"id": "wolfpack",    "name": "Wolfpack Fangs",         "pattern_idx": 6},
	{"id": "rex",         "name": "Captain Rex (Jaig)",     "pattern_idx": 7},
	{"id": "arc_trooper", "name": "ARC Trooper",            "pattern_idx": 8},
	{"id": "cody",        "name": "Commander Cody (212th)", "pattern_idx": 9},
	{"id": "fives",       "name": "ARC Fives (CT-5555)",    "pattern_idx": 10},
	{"id": "echo",        "name": "ARC Echo (Chevron)",     "pattern_idx": 11},
	{"id": "siege_vet",   "name": "501st Siege Veteran",    "pattern_idx": 12},
]

const CLONE_TORSO_MARKINGS := [
	{"id": "none",        "name": "Clean / Shiny",          "pattern_idx": 0},
	{"id": "501st",       "name": "501st Classic",          "pattern_idx": 1},
	{"id": "shock_guard", "name": "Shock Yoke",             "pattern_idx": 2},
	{"id": "212th",       "name": "212th Collar-V",         "pattern_idx": 3},
	{"id": "41st",        "name": "41st Flanks",            "pattern_idx": 4},
	{"id": "commander",   "name": "Officer Chevron",        "pattern_idx": 5},
	{"id": "heavy",       "name": "Heavy Twin-Bar",         "pattern_idx": 6},
	{"id": "rex",         "name": "Captain Rex (Tallies)",  "pattern_idx": 7},
	{"id": "arc_trooper", "name": "ARC Trooper",            "pattern_idx": 8},
	{"id": "cody",        "name": "Commander Cody (212th)", "pattern_idx": 9},
	{"id": "fives",       "name": "ARC Fives (CT-5555)",    "pattern_idx": 10},
	{"id": "echo",        "name": "ARC Echo (Handprint)",   "pattern_idx": 11},
	{"id": "siege_vet",   "name": "501st Siege Veteran",    "pattern_idx": 12},
]

const CLONE_LEGS_MARKINGS := [
	{"id": "none",        "name": "Clean / Shiny",          "pattern_idx": 0},
	{"id": "501st",       "name": "501st Stripes",          "pattern_idx": 1},
	{"id": "shock_guard", "name": "Shock Greaves",          "pattern_idx": 2},
	{"id": "212th",       "name": "212th Diagonal",         "pattern_idx": 3},
	{"id": "41st",        "name": "41st Ranger",            "pattern_idx": 4},
	{"id": "commander",   "name": "ARC Panels",             "pattern_idx": 5},
	{"id": "heavy",       "name": "Heavy Bands",            "pattern_idx": 6},
	{"id": "rex",         "name": "Captain Rex (Tallies)",  "pattern_idx": 7},
	{"id": "arc_trooper", "name": "ARC Trooper",            "pattern_idx": 8},
	{"id": "cody",        "name": "Commander Cody (212th)", "pattern_idx": 9},
	{"id": "fives",       "name": "ARC Fives (CT-5555)",    "pattern_idx": 10},
	{"id": "echo",        "name": "ARC Echo (Greaves)",     "pattern_idx": 11},
	{"id": "siege_vet",   "name": "501st Siege Veteran",    "pattern_idx": 12},
]

const CLONE_VISOR_CATALOG := [
	{"id": "none",             "name": "None",                "path": ""},
	{"id": "sun_visor",        "name": "Commander Visor",     "path": "res://assets/characters/clone_gear/clone_gear_sun_visor.glb"},
	{"id": "sniper_visor",     "name": "Sniper Visor (Down)", "path": "res://assets/characters/clone_gear/clone_gear_sniper_visor.glb"},
	{"id": "macrobinoculars",  "name": "Sniper Visor (Up)",   "path": "res://assets/characters/clone_gear/clone_gear_macrobinoculars.glb"},
	{"id": "rangefinder",      "name": "Rangefinder (Up)",    "path": "res://assets/characters/clone_gear/clone_gear_rangefinder.glb"},
	{"id": "rangefinder_down", "name": "Rangefinder (Down)",  "path": "res://assets/characters/clone_gear/clone_gear_rangefinder_down.glb"},
]

const CLONE_BACKPACK_CATALOG := [
	{"id": "none",           "name": "None",                "path": ""},
	{"id": "field_backpack", "name": "Republic Field Pack", "path": "res://assets/characters/clone_gear/clone_gear_backpack.glb"},
	{"id": "comms_pack",     "name": "Tactical Comms Pack", "path": "res://assets/characters/clone_gear/clone_gear_comms_pack.glb"},
	{"id": "jetpack",        "name": "JT-12 Jetpack",       "path": "res://assets/characters/clone_gear/clone_gear_jetpack.glb"},
]

const CLONE_KAMA_CATALOG := [
	{"id": "none",          "name": "None",                     "path": ""},
	{"id": "kama",          "name": "Commander Kama",           "path": "res://assets/characters/clone_gear/clone_gear_kama.glb"},
	{"id": "kama_holsters", "name": "Rex Kama + Dual Holsters", "path": "res://assets/characters/clone_gear/clone_gear_kama_holsters.glb"},
	{"id": "holsters",      "name": "Dual DC-17 Holsters",      "path": "res://assets/characters/clone_gear/clone_gear_holsters.glb"},
]

const CLONE_PAULDRON_CATALOG := [
	{"id": "none",    "name": "None",                 "path": ""},
	{"id": "officer", "name": "Officer Pauldron",     "path": "res://assets/characters/clone_gear/clone_gear_pauldron_officer.glb"},
	{"id": "heavy",   "name": "Heavy Pauldron",       "path": "res://assets/characters/clone_gear/clone_gear_pauldron_heavy.glb"},
	{"id": "rex",     "name": "Captain Rex Pauldron", "path": "res://assets/characters/clone_gear/clone_gear_pauldron_rex.glb"},
	{"id": "arc",     "name": "ARC Dual Pauldron",    "path": "res://assets/characters/clone_gear/clone_gear_pauldron_arc.glb"},
]

const CLONE_CHEST_RIG_CATALOG := [
	{"id": "none",      "name": "None",               "path": ""},
	{"id": "chest_rig", "name": "Tactical Chest Rig", "path": "res://assets/characters/clone_gear/clone_gear_chest_rig.glb"},
]

const CLONE_WEAR_CATALOG := [
	{"id": "shiny",      "name": "Factory Shiny",      "wear": 0.16, "soot": 0.00},
	{"id": "field_worn", "name": "Field Worn",         "wear": 0.44, "soot": 0.14},
	{"id": "veteran",    "name": "Knightfall Veteran", "wear": 0.78, "soot": 0.36},
]

## Map-aware canon NPC Clone Legion table (ready for future maps like Utapau/Kashyyyk/Felucia).
## Coruscant Jedi Temple NPCs ALWAYS deploy as canonical 501st Legion troopers.
const MAP_NPC_CLONE_LEGIONS := {
	"coruscant_temple": "501st",
	"venator_hangar": "coruscant_guard",
	"utapau": "212th",
	"kashyyyk": "41st",
	"felucia": "327th",
}

const DEFAULT_CLONE_PROFILE := {
	"helmet_marking": "501st",
	"helmet_color": "501st",
	"torso_marking": "501st",
	"torso_color": "501st",
	"legs_marking": "501st",
	"legs_color": "501st",
	"visor": "none",
	"backpack": "none",
	"kama": "none",
	"pauldron": "none",
	"chest_rig": "none",
	"armor_wear": "field_worn",
}

const CLONE_SKIN_CATALOG := [
	{
		"id": "standard_501st",
		"name": "501st Legion (Standard)",
		"callsign": "CT-501",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "",
		"helmet_albedo": "",
	},
	{
		"id": "appo",
		"name": "CC-1119 'Appo' (501st Commander)",
		"callsign": "CC-1119",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/appo_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/appo_helmet_albedo.png",
	},
	{
		"id": "dogma",
		"name": "CT-6922 'Dogma' (501st)",
		"callsign": "CT-6922",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/dogma_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/dogma_helmet_albedo.png",
	},
	{
		"id": "hardcase",
		"name": "CT-5597 'Hardcase' (501st Heavy)",
		"callsign": "CT-5597",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/hardcase_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/hardcase_helmet_albedo.png",
	},
	{
		"id": "kix",
		"name": "CT-6116 'Kix' (501st Medic)",
		"callsign": "CT-6116",
		"glb_path": "res://assets/characters/clone_skins/clone_kix.glb",
		"armor_albedo": "",
		"helmet_albedo": "",
	},
	{
		"id": "tup",
		"name": "CT-5385 'Tup' (501st)",
		"callsign": "CT-5385",
		"glb_path": "res://assets/characters/clone_501st.glb",
		"armor_albedo": "res://assets/characters/clone_skins/tup_armor_albedo.png",
		"helmet_albedo": "res://assets/characters/clone_skins/tup_helmet_albedo.png",
	},
]

## Film-canon absolute robe colours (sRGB). Neighbouring entries are separated by >= 8 CIE L*:
## Sand L*~70, Umber L*~37, Chocolate L*~23, Charcoal L*~13.5, Oat L*~85.
const ROBE_TINTS := [
	Color(0.76, 0.66, 0.50),   # Sand
	Color(0.44, 0.32, 0.21),   # Umber
	Color(0.29, 0.195, 0.13),  # Chocolate
	Color(0.14, 0.135, 0.13),  # Charcoal
	Color(0.88, 0.83, 0.72),   # Oat
]
const ROBE_TINT_NAMES := ["Sand", "Umber", "Chocolate", "Charcoal", "Oat"]

## Film-canon Episode III Jedi inner-tunic / tabard / trousers tints (multiplied onto cream linen base).
const TUNIC_TINTS := [
	Color(1.00, 0.99, 0.96),   # Ivory Cream (Obi-Wan Ep. III)
	Color(0.86, 0.77, 0.62),   # Warm Sand
	Color(0.70, 0.58, 0.44),   # Tan Linen
	Color(0.82, 0.60, 0.30),   # Tatooine Ochre
	Color(0.56, 0.34, 0.20),   # Sienna Brown
	Color(0.32, 0.22, 0.16),   # Dark Espresso (Anakin Ep. III)
	Color(0.18, 0.19, 0.21),   # Ash Charcoal
	Color(0.42, 0.48, 0.32),   # Temple Olive
]
const TUNIC_TINT_NAMES := [
	"Ivory Cream", "Warm Sand", "Tan Linen", "Tatooine Ochre",
	"Sienna Brown", "Dark Espresso", "Ash Charcoal", "Temple Olive",
]

const DEFAULT_JEDI_PROFILE := {
	"body": "male",
	"head": "human_male_a",
	"hair": "default",
	"hair_color_index": 1,
	"beard": "none",
	"scar": "none",
	"skin_tone": "default",
	"padawan_braid": "none",
	"hood": "up",
	"wear_robe": true,
	"robe_tint_index": 0,
	"tunic_tint_index": 0,
	"hilt": "guardian",
	"blade_color": "blue",
	"saber_preset": "anakin",
	"saber_emitter": "anakin_graflex",
	"saber_switch": "graflex_clamp",
	"saber_sleeve": "t_track_grips",
	"saber_pommel": "graflex_dring",
	"saber_primary_mat": "alloy_chrome",
	"saber_secondary_mat": "bronzed_copper",
	"saber_grip_mat": "matte_rubber",
	"saber_wear": "well_kept",
	"blade_style": "standard",
}
const LOADOUT_SLOTS := 3

# --- Player settings (persisted in SETTINGS_PATH) -------------------------------
const DIFFICULTY_NAMES := ["Easy", "Normal", "Hard"]
const QUALITY_PRESETS := ["Ultra", "Balanced", "Performance"]
const WINDOW_MODES := ["windowed", "borderless", "fullscreen"]
const VR_LOCOMOTION_MODES := ["smooth", "teleport", "hybrid"]
const VR_VIGNETTE_LEVELS := ["off", "low", "medium", "strong"]
const TARGET_LOCK_MODES := ["toggle", "hold"]
const COVER_MOVE_MODES := ["hold_vault", "dedicated"]
const VR_HAPTIC_STRENGTH_RANGE := Vector2(0.0, 1.5)
const MOUSE_SENS_RANGE := Vector2(0.0006, 0.008)
const STICK_SENS_RANGE := Vector2(0.8, 6.0)
const FOV_RANGE := Vector2(60.0, 100.0)
const UI_SCALE_RANGE := Vector2(0.8, 1.5)

var difficulty: int = 1
var quality_preset: String = "Balanced"
var trooper_count: int = DEFAULT_TROOPER_COUNT
var master_volume: float = 1.0
var music_volume: float = 0.8
var sfx_volume: float = 1.0
var invert_y: bool = false
var camera_fov: float = 68.0
var window_mode: String = "borderless"
var vsync_enabled: bool = true
var ui_scale: float = 1.0
var trooper_first_person: bool = false
var left_handed_mode: bool = false              # Full Left-Handed Mode (Desktop Jedi, Trooper FPV, Over-Shoulder Camera & VR Dominant Hand)
var vr_swap_sticks: bool = false                # Optional VR thumbstick swap (Right Stick = Move/Teleport, Left Stick = Turn)
var dismemberment_enabled: bool = true
var adaptive_music_enabled: bool = false
var vr_hand_collision_enabled: bool = true
var vr_saber_grip_mode: String = "persistent" # "persistent" (no button needed!) or "hold_grip"
var vr_two_hand_mode: String = "hold"         # "hold" or "toggle"
var vr_locomotion_mode: String = "smooth"     # "smooth", "teleport", or "hybrid"
var vr_vignette_strength: String = "medium"   # "off", "low", "medium", "strong"
var vr_seated_mode: bool = false              # +0.38 m standing eye-height boost & seated crouch threshold
var reduced_camera_shake: bool = false        # Accessibility: dampens camera shake, bob & FOV punch
var auto_sprint_enabled: bool = false         # Accessibility: auto-sprint at full stick/WASD deflection
var vr_haptic_strength: float = 1.0           # Global VR haptic intensity multiplier (0.0..1.5)
var auto_shoulder_cover: bool = true          # Automatically align camera shoulder with cover corner/peek side
var target_lock_auto_switch: bool = true      # Auto-advance Target Lock to nearest hostile on kill
var precision_evade_slowmo: bool = true       # Brief Fallen Order focus pulse on Precision Evade (desktop only)
var target_lock_mode: String = "toggle"       # "toggle" or "hold"
var cover_move_mode: String = "hold_vault"    # "hold_vault" or "dedicated"
var shoulder_swap_memory: bool = true         # Remember camera shoulder side across ADS/cover transitions

const VR_BINDABLE_ACTIONS := [
	{"id": "vr_saber_ignite",  "label": "Ignite / Retract Lightsaber", "category": "jedi",    "hand": "dominant", "input": "ax_button"},
	{"id": "vr_saber_holster", "label": "Holster / Draw Saber (Belt)", "category": "jedi",    "hand": "dominant", "input": "grip"},
	{"id": "vr_saber_two_hand","label": "Two-Hand Saber Pommel Grip",  "category": "jedi",    "hand": "off",      "input": "grip"},
	{"id": "vr_jedi_dodge",    "label": "Force Dash / Dodge",          "category": "jedi",    "hand": "dominant", "input": "trigger"},
	{"id": "vr_force_grab",    "label": "Force Telekinesis Grab",      "category": "jedi",    "hand": "off",      "input": "grip"},
	{"id": "vr_force_crush",   "label": "Force Crush (Hold w/ Grab)",  "category": "jedi",    "hand": "off",      "input": "trigger"},
	{"id": "vr_force_push",    "label": "Force Push Charge / Release", "category": "jedi",    "hand": "off",      "input": "trigger"},
	{"id": "vr_force_pull",    "label": "Force Pull",                  "category": "jedi",    "hand": "off",      "input": "ax_button"},
	{"id": "vr_physical_grab", "label": "Direct Hand Grab (Prop/Enemy)","category": "shared", "hand": "off",      "input": "grip"},
	{"id": "vr_jump",          "label": "Jump / Vault Hop",            "category": "shared",  "hand": "dominant", "input": "by_button"},
	{"id": "vr_sprint_toggle", "label": "Sprint Toggle",               "category": "shared",  "hand": "left",     "input": "primary_click"},
	{"id": "vr_crouch_toggle", "label": "Crouch Toggle",               "category": "shared",  "hand": "right",    "input": "primary_click"},
	{"id": "vr_pause_menu",    "label": "Pause Menu",                  "category": "shared",  "hand": "off",      "input": "by_button"},
	{"id": "vr_blaster_fire",  "label": "Fire Blaster",                "category": "trooper", "hand": "dominant", "input": "trigger"},
	{"id": "vr_blaster_cool",  "label": "Blaster Active Cooling",      "category": "trooper", "hand": "dominant", "input": "grip"},
	{"id": "vr_blaster_swap",  "label": "Swap DC-15S / DC-17",         "category": "trooper", "hand": "off",      "input": "ax_button"},
	{"id": "vr_flashlight",    "label": "Toggle Tactical Flashlight",  "category": "trooper", "hand": "dominant", "input": "ax_button"},
	{"id": "vr_grenade_arm",   "label": "Arm Thermal Detonator",       "category": "trooper", "hand": "off",      "input": "trigger"},
]
const VR_HAND_CHOICES := ["dominant", "off", "left", "right"]
const VR_INPUT_CHOICES := ["trigger", "grip", "ax_button", "by_button", "primary_click", "menu_button"]

var custom_input_bindings: Dictionary = {}
var vr_bindings: Dictionary = {}

## True while a pause menu, settings modal, customizer or other menu owns input.
## Controllers, the camera rig and VR handlers must ignore local gameplay input while set.
var gameplay_input_blocked: bool = false
var _input_blockers: Dictionary = {}

var saved_loadouts: Array = [{}, {}, {}]

var trooper_kill_target: int = DEFAULT_TROOPER_KILL_TARGET
const MATCH_MODES := ["skirmish", "knightfall"]
const TEMPLE_ARENA_SIZES := ["full", "compact"]
var preferred_team: String = "jedi" # "jedi" or "trooper"
var game_mode: String = "battle"    # "battle", "explore", or "debug"
var match_mode: String = "skirmish" # "skirmish" (TDM) or "knightfall" (3-Phase Siege)
var temple_arena_size: String = "full" # "full" (All 9 Temple Zones) or "compact" (Grand Hall & Core Skirmish)
var network_mode: String = "solo"   # "solo", "host", or "join"
var server_ip: String = "127.0.0.1"
var server_port: int = 7777
var mouse_sensitivity: float = 0.0024
var stick_sensitivity: float = 2.6
var player_trooper_skin: String = "standard_501st"
var randomize_npc_trooper_skins: bool = false
var npc_jedi_no_robes: bool = false
var vr_turn_mode: String = "snap" # "snap" or "smooth"
var vr_snap_angle_deg: float = 35.0
var vr_comfort_vignette: bool = true
var vr_height_offset: float = 0.0
var vr_dominant_hand: String = "right"
var vr_saber_pitch_deg: float = -22.0

var _clone_skins_manifest_cache: Dictionary = {}
var _clone_skins_manifest_loaded: bool = false

var player_jedi_profile: Dictionary = DEFAULT_JEDI_PROFILE.duplicate(true)
var player_clone_profile: Dictionary = DEFAULT_CLONE_PROFILE.duplicate(true)
var active_map_id: String = "coruscant_temple"

const DOJO_PROGRESS_PATH := "user://dojo_progress.json"
const DOJO_TOTAL_STAGES := 12
var dojo_stage: int = 1
var dojo_endless: bool = false
var dojo_progress: Dictionary = {
	"highest_unlocked": 1,
	"stage_stars": {},
	"endless_best_wave": 0,
}


func _ready() -> void:
	_init_default_vr_bindings()
	load_profile()
	load_settings()
	load_dojo_progress()
	call_deferred("apply_settings")
	call_deferred("_apply_custom_input_bindings")


# ==============================================================================
# GAMEPLAY INPUT BLOCKING
# ==============================================================================

## Adds/removes an input block for `source`. gameplay_input_blocked stays true while any source blocks.
func set_gameplay_input_blocked(blocked: bool, source: String = "default") -> void:
	if blocked:
		_input_blockers[source] = true
	else:
		_input_blockers.erase(source)
	var now_blocked := not _input_blockers.is_empty()
	if now_blocked != gameplay_input_blocked:
		gameplay_input_blocked = now_blocked
		gameplay_input_block_changed.emit(now_blocked)


## Clears every input block (used on scene changes so no stale block survives).
func clear_gameplay_input_blocks() -> void:
	_input_blockers.clear()
	if gameplay_input_blocked:
		gameplay_input_blocked = false
		gameplay_input_block_changed.emit(false)


# ==============================================================================
# SETTINGS
# ==============================================================================

func get_difficulty_t() -> float:
	return clampf(float(difficulty) / 2.0, 0.0, 1.0)


func is_mobile_renderer() -> bool:
	if OS.has_feature("android") or OS.has_feature("mobile"):
		return true
	var method := str(ProjectSettings.get_setting("rendering/renderer/rendering_method", "forward_plus"))
	if OS.has_feature("android"):
		method = str(ProjectSettings.get_setting("rendering/renderer/rendering_method.mobile", method))
	if method == "mobile" or method == "gl_compatibility":
		return true
	var xr := get_node_or_null("/root/XRManager")
	if xr != null and xr.has_method("is_quest_standalone") and bool(xr.call("is_quest_standalone")):
		return true
	return false


func _is_vr_active() -> bool:
	var xr := get_node_or_null("/root/XRManager")
	return xr != null and xr.has_method("is_vr_active") and bool(xr.call("is_vr_active"))


func is_explore_mode() -> bool:
	return game_mode == "explore"


func is_debug_mode() -> bool:
	return game_mode == "debug"


func is_dojo_mode() -> bool:
	return game_mode == "dojo"


func is_campaign_mode() -> bool:
	return game_mode == "campaign"


func is_sandbox_mode() -> bool:
	return game_mode == "explore" or game_mode == "debug"


func load_dojo_progress() -> void:
	var raw = _read_json(DOJO_PROGRESS_PATH)
	if typeof(raw) != TYPE_DICTIONARY:
		return
	var d: Dictionary = raw
	var hi := clampi(int(_num(d, "highest_unlocked", 1)), 1, DOJO_TOTAL_STAGES)
	var best_w := maxi(0, int(_num(d, "endless_best_wave", 0)))
	var stars_out: Dictionary = {}
	if d.has("stage_stars") and typeof(d["stage_stars"]) == TYPE_DICTIONARY:
		var raw_stars: Dictionary = d["stage_stars"]
		for k in raw_stars.keys():
			var si := int(str(k))
			if si >= 1 and si <= DOJO_TOTAL_STAGES:
				stars_out[str(si)] = clampi(int(raw_stars[k]), 0, 3)
	dojo_progress = {
		"highest_unlocked": hi,
		"stage_stars": stars_out,
		"endless_best_wave": best_w,
	}


func save_dojo_progress() -> void:
	_write_json_atomic(DOJO_PROGRESS_PATH, dojo_progress)


func record_dojo_stage_clear(stage_num: int, stars: int) -> void:
	var s := clampi(stage_num, 1, DOJO_TOTAL_STAGES)
	var st := clampi(stars, 1, 3)
	var stars_dict: Dictionary = dojo_progress.get("stage_stars", {})
	var prev := int(stars_dict.get(str(s), 0))
	if st > prev:
		stars_dict[str(s)] = st
	dojo_progress["stage_stars"] = stars_dict
	var next_unlock := clampi(s + 1, 1, DOJO_TOTAL_STAGES)
	dojo_progress["highest_unlocked"] = maxi(int(dojo_progress.get("highest_unlocked", 1)), next_unlock)
	save_dojo_progress()


func record_dojo_endless_wave(wave_num: int) -> void:
	var w := maxi(0, wave_num)
	if w > int(dojo_progress.get("endless_best_wave", 0)):
		dojo_progress["endless_best_wave"] = w
		save_dojo_progress()


func get_dojo_stage_stars(stage_num: int) -> int:
	var stars_dict: Dictionary = dojo_progress.get("stage_stars", {})
	return clampi(int(stars_dict.get(str(clampi(stage_num, 1, DOJO_TOTAL_STAGES)), 0)), 0, 3)


func get_dojo_total_stars() -> int:
	var total := 0
	var stars_dict: Dictionary = dojo_progress.get("stage_stars", {})
	for k in stars_dict.keys():
		total += clampi(int(stars_dict[k]), 0, 3)
	return total


func is_knightfall_mode() -> bool:
	return game_mode == "battle" and match_mode == "knightfall"


func is_compact_temple_arena() -> bool:
	return active_map_id == "coruscant_temple" and game_mode == "battle" and match_mode == "skirmish" and temple_arena_size == "compact"


func get_effective_trooper_count(is_quest_mobile: bool = false) -> int:
	var cap := 14 if is_quest_mobile else MAX_TROOPER_COUNT
	return clampi(trooper_count, MIN_TROOPER_COUNT, cap)


func _clamp_settings() -> void:
	difficulty = clampi(difficulty, 0, DIFFICULTY_NAMES.size() - 1)
	if not QUALITY_PRESETS.has(quality_preset):
		quality_preset = "Balanced"
	trooper_count = clampi(trooper_count, MIN_TROOPER_COUNT, MAX_TROOPER_COUNT)
	master_volume = clampf(master_volume, 0.0, 1.0)
	music_volume = clampf(music_volume, 0.0, 1.0)
	sfx_volume = clampf(sfx_volume, 0.0, 1.0)
	mouse_sensitivity = clampf(mouse_sensitivity, MOUSE_SENS_RANGE.x, MOUSE_SENS_RANGE.y)
	stick_sensitivity = clampf(stick_sensitivity, STICK_SENS_RANGE.x, STICK_SENS_RANGE.y)
	camera_fov = clampf(camera_fov, FOV_RANGE.x, FOV_RANGE.y)
	if not WINDOW_MODES.has(window_mode):
		window_mode = "borderless"
	ui_scale = clampf(ui_scale, UI_SCALE_RANGE.x, UI_SCALE_RANGE.y)
	if not (vr_saber_grip_mode in ["persistent", "hold_grip"]):
		vr_saber_grip_mode = "persistent"
	if not (vr_two_hand_mode in ["hold", "toggle"]):
		vr_two_hand_mode = "hold"
	if not VR_LOCOMOTION_MODES.has(vr_locomotion_mode):
		vr_locomotion_mode = "smooth"
	if not VR_VIGNETTE_LEVELS.has(vr_vignette_strength):
		vr_vignette_strength = "medium" if vr_comfort_vignette else "off"
	vr_comfort_vignette = vr_vignette_strength != "off"
	vr_height_offset = clampf(vr_height_offset, -0.5, 0.6)
	if vr_dominant_hand != "left" and vr_dominant_hand != "right":
		vr_dominant_hand = "left" if left_handed_mode else "right"
	vr_haptic_strength = clampf(vr_haptic_strength, VR_HAPTIC_STRENGTH_RANGE.x, VR_HAPTIC_STRENGTH_RANGE.y)
	if not TARGET_LOCK_MODES.has(target_lock_mode):
		target_lock_mode = "toggle"
	if not COVER_MOVE_MODES.has(cover_move_mode):
		cover_move_mode = "hold_vault"
	if not MATCH_MODES.has(match_mode):
		match_mode = "skirmish"
	if not TEMPLE_ARENA_SIZES.has(temple_arena_size):
		temple_arena_size = "full"


func get_vr_vignette_multiplier() -> float:
	if not vr_comfort_vignette:
		return 0.0
	match vr_vignette_strength:
		"off":
			return 0.0
		"low":
			return 0.55
		"strong":
			return 1.45
		_:
			return 1.0


func set_vr_vignette_strength(level: String) -> void:
	var lv := level.strip_edges().to_lower()
	if not VR_VIGNETTE_LEVELS.has(lv):
		lv = "medium"
	vr_vignette_strength = lv
	vr_comfort_vignette = lv != "off"


func is_left_handed() -> bool:
	return left_handed_mode or vr_dominant_hand == "left"


func set_left_handed_mode(enabled: bool, emit_change: bool = true) -> void:
	var target_dom := "left" if enabled else "right"
	var changed := (left_handed_mode != enabled) or (vr_dominant_hand != target_dom)
	left_handed_mode = enabled
	vr_dominant_hand = target_dom
	if changed and emit_change:
		handedness_changed.emit(enabled)


func set_vr_swap_sticks(enabled: bool, emit_change: bool = true) -> void:
	var changed := (vr_swap_sticks != enabled)
	vr_swap_sticks = enabled
	if changed and emit_change:
		handedness_changed.emit(is_left_handed())


## Pushes the current settings to the window, viewport and audio, then emits settings_changed.
func apply_settings() -> void:
	_clamp_settings()
	var headless := DisplayServer.get_name() == "headless"
	var vr := _is_vr_active()
	var mobile := is_mobile_renderer()
	var windowed_override := OS.get_environment("ORDER66_WINDOWED") == "1"
	if not headless and not vr and not mobile:
		if not windowed_override:
			var target_mode := DisplayServer.WINDOW_MODE_WINDOWED
			match window_mode:
				"borderless":
					target_mode = DisplayServer.WINDOW_MODE_FULLSCREEN
				"fullscreen":
					target_mode = DisplayServer.WINDOW_MODE_EXCLUSIVE_FULLSCREEN
			var cur_mode := DisplayServer.window_get_mode()
			if cur_mode != target_mode and not (target_mode == DisplayServer.WINDOW_MODE_WINDOWED and cur_mode == DisplayServer.WINDOW_MODE_MAXIMIZED):
				DisplayServer.window_set_mode(target_mode)
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_ENABLED if vsync_enabled else DisplayServer.VSYNC_DISABLED)
	var tree := get_tree()
	if tree != null and tree.root != null:
		tree.root.content_scale_factor = ui_scale
		if not headless and not vr and not mobile:
			# Performance drops MSAA (FXAA stays on); other presets keep 2x MSAA.
			tree.root.msaa_3d = Viewport.MSAA_DISABLED if quality_preset == "Performance" else Viewport.MSAA_2X
			match quality_preset:
				"Performance":
					tree.root.mesh_lod_threshold = 2.4
				"Balanced":
					tree.root.mesh_lod_threshold = 1.8 if trooper_count >= 16 else 1.25
				_:
					tree.root.mesh_lod_threshold = 1.5 if trooper_count >= 16 else 1.0
	_apply_audio_volumes()
	settings_changed.emit()


func _apply_audio_volumes() -> void:
	var am := get_node_or_null("/root/AudioManager")
	if am != null and am.has_method("apply_volume_settings"):
		am.call("apply_volume_settings", master_volume, music_volume, sfx_volume)
		return
	_set_bus_linear("Master", master_volume)
	_set_bus_linear("Music", music_volume)
	_set_bus_linear("SFX", sfx_volume)


func _set_bus_linear(bus_name: String, linear: float) -> void:
	var idx := AudioServer.get_bus_index(bus_name)
	if idx < 0:
		return
	AudioServer.set_bus_volume_db(idx, linear_to_db(maxf(linear, 0.0001)))
	AudioServer.set_bus_mute(idx, linear <= 0.001)


func get_settings_dict() -> Dictionary:
	return {
		"schema_version": SETTINGS_SCHEMA_VERSION,
		"difficulty": difficulty,
		"quality_preset": quality_preset,
		"trooper_count": trooper_count,
		"master_volume": master_volume,
		"music_volume": music_volume,
		"sfx_volume": sfx_volume,
		"mouse_sensitivity": mouse_sensitivity,
		"stick_sensitivity": stick_sensitivity,
		"invert_y": invert_y,
		"camera_fov": camera_fov,
		"window_mode": window_mode,
		"vsync_enabled": vsync_enabled,
		"ui_scale": ui_scale,
		"trooper_first_person": trooper_first_person,
		"left_handed_mode": left_handed_mode,
		"vr_dominant_hand": vr_dominant_hand,
		"vr_swap_sticks": vr_swap_sticks,
		"dismemberment_enabled": dismemberment_enabled,
		"adaptive_music_enabled": adaptive_music_enabled,
		"vr_hand_collision_enabled": vr_hand_collision_enabled,
		"vr_saber_grip_mode": vr_saber_grip_mode,
		"vr_two_hand_mode": vr_two_hand_mode,
		"vr_locomotion_mode": vr_locomotion_mode,
		"vr_vignette_strength": vr_vignette_strength,
		"vr_seated_mode": vr_seated_mode,
		"reduced_camera_shake": reduced_camera_shake,
		"auto_sprint_enabled": auto_sprint_enabled,
		"vr_haptic_strength": vr_haptic_strength,
		"auto_shoulder_cover": auto_shoulder_cover,
		"target_lock_auto_switch": target_lock_auto_switch,
		"precision_evade_slowmo": precision_evade_slowmo,
		"target_lock_mode": target_lock_mode,
		"cover_move_mode": cover_move_mode,
		"shoulder_swap_memory": shoulder_swap_memory,
		"custom_input_bindings": custom_input_bindings.duplicate(true),
		"vr_bindings": vr_bindings.duplicate(true),
	}


func save_settings() -> void:
	_clamp_settings()
	_write_json_atomic(SETTINGS_PATH, get_settings_dict())


func load_settings() -> void:
	var parsed = _read_json(SETTINGS_PATH)
	if typeof(parsed) != TYPE_DICTIONARY:
		return
	var d: Dictionary = parsed
	var loaded_ver := int(_num(d, "schema_version", 1))
	difficulty = int(_num(d, "difficulty", difficulty))
	quality_preset = str(d.get("quality_preset", quality_preset))
	trooper_count = int(_num(d, "trooper_count", trooper_count))
	master_volume = float(_num(d, "master_volume", master_volume))
	music_volume = float(_num(d, "music_volume", music_volume))
	sfx_volume = float(_num(d, "sfx_volume", sfx_volume))
	mouse_sensitivity = float(_num(d, "mouse_sensitivity", mouse_sensitivity))
	stick_sensitivity = float(_num(d, "stick_sensitivity", stick_sensitivity))
	invert_y = bool(d.get("invert_y", invert_y))
	camera_fov = float(_num(d, "camera_fov", camera_fov))
	window_mode = str(d.get("window_mode", window_mode))
	vsync_enabled = bool(d.get("vsync_enabled", vsync_enabled))
	ui_scale = float(_num(d, "ui_scale", ui_scale))
	trooper_first_person = bool(d.get("trooper_first_person", trooper_first_person))
	if d.has("left_handed_mode"):
		set_left_handed_mode(bool(d.get("left_handed_mode", left_handed_mode)), false)
	elif d.has("vr_dominant_hand"):
		set_left_handed_mode(str(d.get("vr_dominant_hand", vr_dominant_hand)) == "left", false)
	if d.has("vr_swap_sticks"):
		vr_swap_sticks = bool(d.get("vr_swap_sticks", vr_swap_sticks))
	dismemberment_enabled = bool(d.get("dismemberment_enabled", dismemberment_enabled))
	adaptive_music_enabled = bool(d.get("adaptive_music_enabled", adaptive_music_enabled))
	vr_hand_collision_enabled = bool(d.get("vr_hand_collision_enabled", vr_hand_collision_enabled))
	vr_saber_grip_mode = str(d.get("vr_saber_grip_mode", vr_saber_grip_mode))
	vr_two_hand_mode = str(d.get("vr_two_hand_mode", vr_two_hand_mode))
	vr_locomotion_mode = str(d.get("vr_locomotion_mode", vr_locomotion_mode))
	if d.has("vr_vignette_strength"):
		vr_vignette_strength = str(d.get("vr_vignette_strength", vr_vignette_strength))
		vr_comfort_vignette = vr_vignette_strength != "off"
	vr_seated_mode = bool(d.get("vr_seated_mode", vr_seated_mode))
	reduced_camera_shake = bool(d.get("reduced_camera_shake", reduced_camera_shake))
	auto_sprint_enabled = bool(d.get("auto_sprint_enabled", auto_sprint_enabled))
	vr_haptic_strength = float(_num(d, "vr_haptic_strength", vr_haptic_strength))
	auto_shoulder_cover = bool(d.get("auto_shoulder_cover", auto_shoulder_cover))
	target_lock_auto_switch = bool(d.get("target_lock_auto_switch", target_lock_auto_switch))
	precision_evade_slowmo = bool(d.get("precision_evade_slowmo", precision_evade_slowmo))
	target_lock_mode = str(d.get("target_lock_mode", target_lock_mode))
	cover_move_mode = str(d.get("cover_move_mode", cover_move_mode))
	shoulder_swap_memory = bool(d.get("shoulder_swap_memory", shoulder_swap_memory))
	if d.has("custom_input_bindings") and typeof(d["custom_input_bindings"]) == TYPE_DICTIONARY:
		custom_input_bindings = (d["custom_input_bindings"] as Dictionary).duplicate(true)
	if d.has("vr_bindings") and typeof(d["vr_bindings"]) == TYPE_DICTIONARY:
		_init_default_vr_bindings()
		var loaded_vr: Dictionary = d["vr_bindings"]
		for k in loaded_vr.keys():
			var entry = loaded_vr[k]
			if typeof(entry) == TYPE_DICTIONARY and vr_bindings.has(k):
				var h := str((entry as Dictionary).get("hand", vr_bindings[k]["hand"]))
				var inp := str((entry as Dictionary).get("input", vr_bindings[k]["input"]))
				if h in VR_HAND_CHOICES and inp in VR_INPUT_CHOICES:
					vr_bindings[k] = {"hand": h, "input": inp}
	var migrated := false
	if loaded_ver < 2:
		if window_mode == "windowed":
			window_mode = "borderless"
		if camera_fov >= 69.9 and camera_fov <= 74.1:
			camera_fov = 68.0
		migrated = true
	if loaded_ver < 3:
		if not d.has("trooper_count"):
			trooper_count = DEFAULT_TROOPER_COUNT
		if quality_preset == "Ultra":
			quality_preset = "Balanced"
		migrated = true
	if loaded_ver < 4:
		if trooper_count == 4:
			trooper_count = DEFAULT_TROOPER_COUNT
		migrated = true
	if loaded_ver < 5:
		# v1.28.1: Restore Beethoven Symphony No. 7 Allegretto as the default in-game soundtrack.
		adaptive_music_enabled = false
		migrated = true
	if loaded_ver < 6:
		# v2.0.0: Preserve existing custom_input_bindings while seeding new combat ergonomics settings.
		migrated = true
	_clamp_settings()
	if migrated:
		save_settings()


func reset_settings_to_defaults() -> void:
	difficulty = 1
	quality_preset = "Balanced"
	trooper_count = DEFAULT_TROOPER_COUNT
	master_volume = 1.0
	music_volume = 0.8
	sfx_volume = 1.0
	mouse_sensitivity = 0.0024
	stick_sensitivity = 2.6
	invert_y = false
	camera_fov = 68.0
	window_mode = "borderless"
	vsync_enabled = true
	ui_scale = 1.0
	trooper_first_person = false
	set_left_handed_mode(false, true)
	set_vr_swap_sticks(false, false)
	dismemberment_enabled = true
	adaptive_music_enabled = false
	vr_hand_collision_enabled = true
	vr_saber_grip_mode = "persistent"
	vr_two_hand_mode = "hold"
	vr_locomotion_mode = "smooth"
	vr_vignette_strength = "medium"
	vr_comfort_vignette = true
	vr_seated_mode = false
	reduced_camera_shake = false
	auto_sprint_enabled = false
	vr_haptic_strength = 1.0
	auto_shoulder_cover = true
	target_lock_auto_switch = true
	precision_evade_slowmo = true
	target_lock_mode = "toggle"
	cover_move_mode = "hold_vault"
	shoulder_swap_memory = true


func _init_default_vr_bindings() -> void:
	vr_bindings.clear()
	for spec in VR_BINDABLE_ACTIONS:
		vr_bindings[str(spec["id"])] = {
			"hand": str(spec["hand"]),
			"input": str(spec["input"]),
		}


func _apply_custom_input_bindings() -> void:
	var inp := get_node_or_null("/root/InputSetup")
	if inp != null and inp.has_method("apply_custom_bindings"):
		inp.call("apply_custom_bindings", custom_input_bindings)


func get_vr_binding(action_id: String) -> Dictionary:
	if vr_bindings.is_empty():
		_init_default_vr_bindings()
	if vr_bindings.has(action_id):
		return (vr_bindings[action_id] as Dictionary).duplicate()
	return {"hand": "dominant", "input": "ax_button"}


func set_vr_binding(action_id: String, hand: String, input_name: String) -> void:
	if vr_bindings.is_empty():
		_init_default_vr_bindings()
	if not (hand in VR_HAND_CHOICES) or not (input_name in VR_INPUT_CHOICES):
		return
	vr_bindings[action_id] = {"hand": hand, "input": input_name}
	save_settings()
	settings_changed.emit()


func reset_vr_bindings() -> void:
	_init_default_vr_bindings()
	save_settings()
	settings_changed.emit()


func resolve_vr_hand_side(hand_role: String, dom_hand_override: String = "") -> String:
	var dom := dom_hand_override if (dom_hand_override == "left" or dom_hand_override == "right") else ("left" if is_left_handed() else "right")
	match hand_role:
		"dominant":
			return dom
		"off":
			return "right" if dom == "left" else "left"
		"left":
			return "left"
		"right":
			return "right"
	return dom


func _resolve_effective_vr_hand_side(action_id: String, hand_role: String, dom_hand_override: String = "") -> String:
	var side := resolve_vr_hand_side(hand_role, dom_hand_override)
	if vr_swap_sticks and (action_id == "vr_sprint_toggle" or action_id == "vr_crouch_toggle") and (hand_role == "left" or hand_role == "right"):
		return "right" if side == "left" else "left"
	return side


func matches_vr_button(action_id: String, side: String, btn_name: String, dom_hand_override: String = "") -> bool:
	var b := get_vr_binding(action_id)
	var target_side := _resolve_effective_vr_hand_side(action_id, str(b["hand"]), dom_hand_override)
	if side != target_side:
		return false
	var target_inp := str(b["input"])
	if target_inp == "trigger":
		return btn_name == "trigger_click" or btn_name == "trigger"
	if target_inp == "grip":
		return btn_name == "grip_click" or btn_name == "grip"
	return btn_name == target_inp


func get_vr_action_analog(action_id: String, left_c: XRController3D, right_c: XRController3D, dom_hand_override: String = "") -> float:
	var b := get_vr_binding(action_id)
	var side := _resolve_effective_vr_hand_side(action_id, str(b["hand"]), dom_hand_override)
	var ctrl := left_c if side == "left" else right_c
	if ctrl == null or not is_instance_valid(ctrl):
		return 0.0
	var inp := str(b["input"])
	if inp == "trigger" or inp == "grip":
		var v := float(ctrl.get_float(inp)) if ctrl.has_method("get_float") else 0.0
		if v <= 0.01 and ctrl.has_method("is_button_pressed"):
			if ctrl.is_button_pressed(inp + "_click"):
				v = 1.0
		return v
	if ctrl.has_method("is_button_pressed") and ctrl.is_button_pressed(inp):
		return 1.0
	return 0.0


func is_vr_action_down(action_id: String, left_c: XRController3D, right_c: XRController3D, dom_hand_override: String = "", threshold: float = 0.55) -> bool:
	return get_vr_action_analog(action_id, left_c, right_c, dom_hand_override) >= threshold


func format_vr_binding(action_id: String) -> String:
	var b := get_vr_binding(action_id)
	var h_lbl := ""
	match str(b["hand"]):
		"dominant": h_lbl = "Dom"
		"off": h_lbl = "Off"
		"left": h_lbl = "Left"
		"right": h_lbl = "Right"
	var i_lbl := ""
	match str(b["input"]):
		"trigger": i_lbl = "Trigger"
		"grip": i_lbl = "Grip"
		"ax_button": i_lbl = "A / X"
		"by_button": i_lbl = "B / Y"
		"primary_click": i_lbl = "Stick Click"
		"menu_button": i_lbl = "Menu"
		_: i_lbl = str(b["input"])
	return "%s %s" % [h_lbl, i_lbl]


func _num(d: Dictionary, key: String, fallback: float) -> float:
	var v = d.get(key, fallback)
	if typeof(v) == TYPE_INT or typeof(v) == TYPE_FLOAT:
		var f := float(v)
		return fallback if (is_nan(f) or is_inf(f)) else f
	return fallback


# ==============================================================================
# ATOMIC JSON IO
# ==============================================================================

## Writes `data` to `path` via a .tmp sibling + rename so a crash never leaves a truncated file.
func _write_json_atomic(path: String, data: Dictionary) -> bool:
	var tmp_path := path + ".tmp"
	var f := FileAccess.open(tmp_path, FileAccess.WRITE)
	if f == null:
		push_warning("GameConfig: cannot write %s (error %d)" % [tmp_path, FileAccess.get_open_error()])
		return false
	f.store_string(JSON.stringify(data, "\t"))
	f.flush()
	f.close()
	var abs_tmp := ProjectSettings.globalize_path(tmp_path)
	var abs_dst := ProjectSettings.globalize_path(path)
	var err := DirAccess.rename_absolute(abs_tmp, abs_dst)
	if err != OK:
		# Some platforms refuse to rename over an existing file: remove the old one and retry.
		if FileAccess.file_exists(path):
			DirAccess.remove_absolute(abs_dst)
		err = DirAccess.rename_absolute(abs_tmp, abs_dst)
	if err != OK:
		push_warning("GameConfig: atomic rename failed for %s (error %d)" % [path, err])
		return false
	return true


func _read_json(path: String) -> Variant:
	if not FileAccess.file_exists(path):
		return null
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return null
	var text := f.get_as_text()
	f.close()
	return JSON.parse_string(text)


func get_blade_color(color_id: String) -> Color:
	for entry in BLADE_COLOR_WEIGHTS:
		if entry["id"] == color_id:
			return entry["color"]
	return Color(0.18, 0.56, 1.00)


func get_kyber_acoustic_profile(color_id: String) -> Dictionary:
	var key := color_id.strip_edges().to_lower()
	if KYBER_ACOUSTIC_PROFILES.has(key):
		return (KYBER_ACOUSTIC_PROFILES[key] as Dictionary).duplicate()
	return (KYBER_ACOUSTIC_PROFILES["blue"] as Dictionary).duplicate()


func roll_weighted_blade_color(rng: RandomNumberGenerator = null) -> String:
	var r: int = rng.randi_range(1, 100) if rng != null else randi_range(1, 100)
	var acc := 0
	for entry in BLADE_COLOR_WEIGHTS:
		acc += int(entry["weight"])
		if r <= acc:
			return str(entry["id"])
	return "blue"


func head_supports_modular_hair(head_id: String) -> bool:
	var entry := find_entry(HEAD_CATALOG, head_id)
	return bool(entry.get("supports_modular_hair", false))


## Rolls a random Jedi profile. The player Randomize button passes force_no_robes = false;
## NPC spawners pass GameConfig.npc_jedi_no_robes explicitly (this function never reads it).
func generate_random_jedi_profile(rng: RandomNumberGenerator = null, force_no_robes: bool = false) -> Dictionary:
	var head_idx: int = rng.randi_range(0, HEAD_CATALOG.size() - 1) if rng != null else randi_range(0, HEAD_CATALOG.size() - 1)
	var head_entry: Dictionary = HEAD_CATALOG[head_idx]
	var body_pool: Array[String]
	if str(head_entry["id"]) == "jedi_armored_helmet":
		body_pool = ["armored", "sentinel", "male"]
	elif str(head_entry["gender"]) == "female":
		body_pool = ["female", "sentinel", "armored"]
	else:
		body_pool = ["male", "male", "armored", "sentinel"]
	var body_idx: int = rng.randi_range(0, body_pool.size() - 1) if rng != null else randi_range(0, body_pool.size() - 1)
	var body_id: String = body_pool[body_idx]
	var wear_robe: bool = false if force_no_robes else ((rng.randf() if rng != null else randf()) < 0.60)
	var hood_id: String = "none"
	if wear_robe and body_id != "armored":
		hood_id = "up" if ((rng.randf() if rng != null else randf()) < 0.45) else "down"
		# Aliens with tall montrals (togruta) default hood down to avoid clipping
		if head_entry["species"] == "togruta":
			hood_id = "down"
	var hair_id := "default"
	var hair_color_idx := int(head_entry.get("default_hair_color_index", 1))
	if bool(head_entry.get("supports_modular_hair", false)):
		var hair_roll: int = rng.randi_range(1, HAIR_CATALOG.size() - 1) if rng != null else randi_range(1, HAIR_CATALOG.size() - 1)
		hair_id = str(HAIR_CATALOG[hair_roll]["id"])
		hair_color_idx = rng.randi_range(0, HAIR_COLORS.size() - 1) if rng != null else randi_range(0, HAIR_COLORS.size() - 1)
	var hilt_idx: int = rng.randi_range(0, HILT_CATALOG.size() - 1) if rng != null else randi_range(0, HILT_CATALOG.size() - 1)
	var tint_idx: int = rng.randi_range(0, ROBE_TINTS.size() - 1) if rng != null else randi_range(0, ROBE_TINTS.size() - 1)
	var tunic_tint_idx: int = rng.randi_range(0, TUNIC_TINTS.size() - 1) if rng != null else randi_range(0, TUNIC_TINTS.size() - 1)
	var saber_fields := generate_random_saber_fields(rng, false)
	var prof := {
		"body": body_id,
		"head": str(head_entry["id"]),
		"hair": hair_id,
		"hair_color_index": hair_color_idx,
		"hood": hood_id,
		"wear_robe": wear_robe,
		"robe_tint_index": tint_idx,
		"tunic_tint_index": tunic_tint_idx,
		"hilt": str(HILT_CATALOG[hilt_idx]["id"]),
		"blade_color": roll_weighted_blade_color(rng),
	}
	for k in saber_fields.keys():
		prof[k] = saber_fields[k]
	return prof


## Rolls random Fallen Order modular lightsaber components & metals.
## When include_dark_side == false (canon Temple NPCs), keeps standard Jedi emitters & stable plasma.
func generate_random_saber_fields(rng: RandomNumberGenerator = null, include_dark_side: bool = true) -> Dictionary:
	var emitters: Array = []
	for e in SABER_EMITTER_CATALOG:
		if include_dark_side or not (str(e["id"]) in ["kylo_crossguard", "darksaber"]):
			emitters.append(e)
	var ei: int = rng.randi_range(0, emitters.size() - 1) if rng != null else randi_range(0, emitters.size() - 1)
	var swi: int = rng.randi_range(0, SABER_SWITCH_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_SWITCH_CATALOG.size() - 1)
	var sli: int = rng.randi_range(0, SABER_SLEEVE_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_SLEEVE_CATALOG.size() - 1)
	var pi: int = rng.randi_range(0, SABER_POMMEL_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_POMMEL_CATALOG.size() - 1)
	var pm: int = rng.randi_range(0, SABER_METAL_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_METAL_CATALOG.size() - 1)
	var sm: int = rng.randi_range(0, SABER_METAL_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_METAL_CATALOG.size() - 1)
	var gm: int = rng.randi_range(0, SABER_GRIP_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_GRIP_CATALOG.size() - 1)
	var wi: int = rng.randi_range(0, SABER_WEAR_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_WEAR_CATALOG.size() - 1)
	var em_id := str(emitters[ei]["id"])
	var bstyle := "standard"
	if include_dark_side:
		var bs_idx: int = rng.randi_range(0, SABER_BLADE_STYLE_CATALOG.size() - 1) if rng != null else randi_range(0, SABER_BLADE_STYLE_CATALOG.size() - 1)
		if em_id == "kylo_crossguard":
			bstyle = "unstable"
		elif em_id == "darksaber":
			bstyle = "darksaber"
		else:
			bstyle = str(SABER_BLADE_STYLE_CATALOG[bs_idx]["id"])
	return {
		"saber_preset": "custom",
		"saber_emitter": em_id,
		"saber_switch": str(SABER_SWITCH_CATALOG[swi]["id"]),
		"saber_sleeve": str(SABER_SLEEVE_CATALOG[sli]["id"]),
		"saber_pommel": str(SABER_POMMEL_CATALOG[pi]["id"]),
		"saber_primary_mat": str(SABER_METAL_CATALOG[pm]["id"]),
		"saber_secondary_mat": str(SABER_METAL_CATALOG[sm]["id"]),
		"saber_grip_mat": str(SABER_GRIP_CATALOG[gm]["id"]),
		"saber_wear": str(SABER_WEAR_CATALOG[wi]["id"]),
		"blade_style": bstyle,
	}


## Applies one of the canonical Star Wars lightsaber presets onto a Jedi profile dictionary.
func apply_saber_preset(profile: Dictionary, preset_id: String) -> Dictionary:
	var out: Dictionary = sanitize_jedi_profile(profile)
	var preset := find_entry(SABER_PRESET_CATALOG, preset_id)
	out["saber_preset"] = str(preset["id"])
	if str(preset["id"]) == "custom":
		return out
	for k in [
		"saber_emitter", "saber_switch", "saber_sleeve", "saber_pommel",
		"saber_primary_mat", "saber_secondary_mat", "saber_grip_mat", "saber_wear",
		"blade_color", "blade_style", "hilt",
	]:
		if preset.has(k):
			out[k] = preset[k]
	return sanitize_jedi_profile(out)


## Returns the canonical CT-7567 Captain Rex (501st Legion) modular armor loadout!
func get_captain_rex_clone_profile() -> Dictionary:
	return sanitize_clone_profile({
		"helmet_marking": "rex",
		"helmet_color": "501st",
		"torso_marking": "rex",
		"torso_color": "501st",
		"legs_marking": "rex",
		"legs_color": "501st",
		"visor": "rangefinder",
		"backpack": "none",
		"kama": "kama_holsters",
		"pauldron": "rex",
	})


func _catalog_has(catalog: Array, entry_id: String) -> bool:
	for entry in catalog:
		if str(entry["id"]) == entry_id:
			return true
	return false


## Returns a fully validated copy of `p`: unknown ids fall back to defaults, tint index is clamped.
func sanitize_jedi_profile(p: Dictionary) -> Dictionary:
	var out: Dictionary = DEFAULT_JEDI_PROFILE.duplicate(true)
	if p == null:
		return out
	var body := str(p.get("body", out["body"]))
	out["body"] = body if _catalog_has(BODY_CATALOG, body) else DEFAULT_JEDI_PROFILE["body"]
	var head := str(p.get("head", out["head"]))
	out["head"] = head if _catalog_has(HEAD_CATALOG, head) else DEFAULT_JEDI_PROFILE["head"]
	var hair := str(p.get("hair", out["hair"]))
	out["hair"] = hair if _catalog_has(HAIR_CATALOG, hair) else DEFAULT_JEDI_PROFILE["hair"]
	var hair_col_raw = p.get("hair_color_index", out["hair_color_index"])
	var hair_col_idx := int(hair_col_raw) if (typeof(hair_col_raw) == TYPE_INT or typeof(hair_col_raw) == TYPE_FLOAT) else 1
	out["hair_color_index"] = clampi(hair_col_idx, 0, HAIR_COLORS.size() - 1)
	var beard := str(p.get("beard", out["beard"]))
	out["beard"] = beard if _catalog_has(JEDI_BEARD_CATALOG, beard) else DEFAULT_JEDI_PROFILE["beard"]
	var scar := str(p.get("scar", out["scar"]))
	out["scar"] = scar if _catalog_has(JEDI_SCAR_CATALOG, scar) else DEFAULT_JEDI_PROFILE["scar"]
	var skin_t := str(p.get("skin_tone", out["skin_tone"]))
	out["skin_tone"] = skin_t if _catalog_has(JEDI_SKIN_TONES, skin_t) else DEFAULT_JEDI_PROFILE["skin_tone"]
	var pbraid := str(p.get("padawan_braid", out["padawan_braid"]))
	out["padawan_braid"] = pbraid if _catalog_has(JEDI_BRAID_CATALOG, pbraid) else DEFAULT_JEDI_PROFILE["padawan_braid"]
	var hood := str(p.get("hood", out["hood"]))
	out["hood"] = hood if _catalog_has(HOOD_CATALOG, hood) else DEFAULT_JEDI_PROFILE["hood"]
	out["wear_robe"] = bool(p.get("wear_robe", true))
	var tint_raw = p.get("robe_tint_index", 0)
	var tint_idx := int(tint_raw) if (typeof(tint_raw) == TYPE_INT or typeof(tint_raw) == TYPE_FLOAT) else 0
	out["robe_tint_index"] = clampi(tint_idx, 0, ROBE_TINTS.size() - 1)
	var tunic_raw = p.get("tunic_tint_index", 0)
	var tunic_idx := int(tunic_raw) if (typeof(tunic_raw) == TYPE_INT or typeof(tunic_raw) == TYPE_FLOAT) else 0
	out["tunic_tint_index"] = clampi(tunic_idx, 0, TUNIC_TINTS.size() - 1)
	var hilt := str(p.get("hilt", out["hilt"]))
	out["hilt"] = hilt if _catalog_has(HILT_CATALOG, hilt) else DEFAULT_JEDI_PROFILE["hilt"]
	var blade := str(p.get("blade_color", out["blade_color"]))
	out["blade_color"] = blade if _catalog_has(BLADE_COLOR_WEIGHTS, blade) else DEFAULT_JEDI_PROFILE["blade_color"]
	var s_preset := str(p.get("saber_preset", out["saber_preset"]))
	out["saber_preset"] = s_preset if _catalog_has(SABER_PRESET_CATALOG, s_preset) else DEFAULT_JEDI_PROFILE["saber_preset"]
	var s_em := str(p.get("saber_emitter", out["saber_emitter"]))
	out["saber_emitter"] = s_em if _catalog_has(SABER_EMITTER_CATALOG, s_em) else DEFAULT_JEDI_PROFILE["saber_emitter"]
	var s_sw := str(p.get("saber_switch", out["saber_switch"]))
	out["saber_switch"] = s_sw if _catalog_has(SABER_SWITCH_CATALOG, s_sw) else DEFAULT_JEDI_PROFILE["saber_switch"]
	var s_sl := str(p.get("saber_sleeve", out["saber_sleeve"]))
	out["saber_sleeve"] = s_sl if _catalog_has(SABER_SLEEVE_CATALOG, s_sl) else DEFAULT_JEDI_PROFILE["saber_sleeve"]
	var s_pm := str(p.get("saber_pommel", out["saber_pommel"]))
	out["saber_pommel"] = s_pm if _catalog_has(SABER_POMMEL_CATALOG, s_pm) else DEFAULT_JEDI_PROFILE["saber_pommel"]
	var s_pmat := str(p.get("saber_primary_mat", out["saber_primary_mat"]))
	out["saber_primary_mat"] = s_pmat if _catalog_has(SABER_METAL_CATALOG, s_pmat) else DEFAULT_JEDI_PROFILE["saber_primary_mat"]
	var s_smat := str(p.get("saber_secondary_mat", out["saber_secondary_mat"]))
	out["saber_secondary_mat"] = s_smat if _catalog_has(SABER_METAL_CATALOG, s_smat) else DEFAULT_JEDI_PROFILE["saber_secondary_mat"]
	var s_gmat := str(p.get("saber_grip_mat", out["saber_grip_mat"]))
	out["saber_grip_mat"] = s_gmat if _catalog_has(SABER_GRIP_CATALOG, s_gmat) else DEFAULT_JEDI_PROFILE["saber_grip_mat"]
	var s_wear := str(p.get("saber_wear", out["saber_wear"]))
	out["saber_wear"] = s_wear if _catalog_has(SABER_WEAR_CATALOG, s_wear) else DEFAULT_JEDI_PROFILE["saber_wear"]
	var b_style := str(p.get("blade_style", out["blade_style"]))
	out["blade_style"] = b_style if _catalog_has(SABER_BLADE_STYLE_CATALOG, b_style) else DEFAULT_JEDI_PROFILE["blade_style"]
	return out


func sanitize_clone_profile(p: Variant) -> Dictionary:
	var out: Dictionary = DEFAULT_CLONE_PROFILE.duplicate(true)
	if typeof(p) != TYPE_DICTIONARY or p == null:
		return out
	var d: Dictionary = p
	var unified_col: String = str(DEFAULT_CLONE_PROFILE["helmet_color"])
	if d.has("legion_color"):
		var cand_uni := str(d.get("legion_color", ""))
		if _catalog_has(CLONE_LEGION_COLORS, cand_uni):
			unified_col = cand_uni
	var hm := str(d.get("helmet_marking", out["helmet_marking"]))
	out["helmet_marking"] = hm if _catalog_has(CLONE_HELMET_MARKINGS, hm) else DEFAULT_CLONE_PROFILE["helmet_marking"]
	var hc := str(d.get("helmet_color", unified_col))
	out["helmet_color"] = hc if _catalog_has(CLONE_LEGION_COLORS, hc) else unified_col
	var tm := str(d.get("torso_marking", out["torso_marking"]))
	out["torso_marking"] = tm if _catalog_has(CLONE_TORSO_MARKINGS, tm) else DEFAULT_CLONE_PROFILE["torso_marking"]
	var tc := str(d.get("torso_color", unified_col))
	out["torso_color"] = tc if _catalog_has(CLONE_LEGION_COLORS, tc) else unified_col
	var lm := str(d.get("legs_marking", out["legs_marking"]))
	out["legs_marking"] = lm if _catalog_has(CLONE_LEGS_MARKINGS, lm) else DEFAULT_CLONE_PROFILE["legs_marking"]
	var lc := str(d.get("legs_color", unified_col))
	out["legs_color"] = lc if _catalog_has(CLONE_LEGION_COLORS, lc) else unified_col
	var vis := str(d.get("visor", out["visor"]))
	out["visor"] = vis if _catalog_has(CLONE_VISOR_CATALOG, vis) else DEFAULT_CLONE_PROFILE["visor"]
	var bp := str(d.get("backpack", out["backpack"]))
	out["backpack"] = bp if _catalog_has(CLONE_BACKPACK_CATALOG, bp) else DEFAULT_CLONE_PROFILE["backpack"]
	var km := str(d.get("kama", out["kama"]))
	out["kama"] = km if _catalog_has(CLONE_KAMA_CATALOG, km) else DEFAULT_CLONE_PROFILE["kama"]
	var pl := str(d.get("pauldron", out["pauldron"]))
	out["pauldron"] = pl if _catalog_has(CLONE_PAULDRON_CATALOG, pl) else DEFAULT_CLONE_PROFILE["pauldron"]
	var cr := str(d.get("chest_rig", out["chest_rig"]))
	out["chest_rig"] = cr if _catalog_has(CLONE_CHEST_RIG_CATALOG, cr) else DEFAULT_CLONE_PROFILE["chest_rig"]
	var aw := str(d.get("armor_wear", out["armor_wear"]))
	out["armor_wear"] = aw if _catalog_has(CLONE_WEAR_CATALOG, aw) else DEFAULT_CLONE_PROFILE["armor_wear"]
	return out


## Returns the canonical NPC Clone Trooper armor profile for a given map.
## On Coruscant (Jedi Temple), NPCs ALWAYS deploy as canonical 501st Legion troopers.
func get_map_npc_clone_profile(map_id: String = "") -> Dictionary:
	var mid := active_map_id if map_id.is_empty() else map_id
	var legion := str(MAP_NPC_CLONE_LEGIONS.get(mid, "501st"))
	var pat := "501st"
	match legion:
		"212th": pat = "212th"
		"41st": pat = "41st"
		"coruscant_guard": pat = "shock_guard"
		_: pat = "501st"
	return {
		"helmet_marking": pat,
		"helmet_color": legion,
		"torso_marking": pat,
		"torso_color": legion,
		"legs_marking": pat,
		"legs_color": legion,
		"visor": "none",
		"backpack": "none",
		"kama": "none",
		"pauldron": "none",
	}


func generate_random_clone_profile(rng: RandomNumberGenerator = null) -> Dictionary:
	var col_idx: int = rng.randi_range(0, CLONE_LEGION_COLORS.size() - 1) if rng != null else randi_range(0, CLONE_LEGION_COLORS.size() - 1)
	var col_id := str(CLONE_LEGION_COLORS[col_idx]["id"])
	var hm_idx: int = rng.randi_range(0, CLONE_HELMET_MARKINGS.size() - 1) if rng != null else randi_range(0, CLONE_HELMET_MARKINGS.size() - 1)
	var tm_idx: int = rng.randi_range(0, CLONE_TORSO_MARKINGS.size() - 1) if rng != null else randi_range(0, CLONE_TORSO_MARKINGS.size() - 1)
	var lm_idx: int = rng.randi_range(0, CLONE_LEGS_MARKINGS.size() - 1) if rng != null else randi_range(0, CLONE_LEGS_MARKINGS.size() - 1)
	var vis_idx: int = rng.randi_range(0, CLONE_VISOR_CATALOG.size() - 1) if rng != null else randi_range(0, CLONE_VISOR_CATALOG.size() - 1)
	var bp_idx: int = rng.randi_range(0, CLONE_BACKPACK_CATALOG.size() - 1) if rng != null else randi_range(0, CLONE_BACKPACK_CATALOG.size() - 1)
	var km_idx: int = rng.randi_range(0, CLONE_KAMA_CATALOG.size() - 1) if rng != null else randi_range(0, CLONE_KAMA_CATALOG.size() - 1)
	var pl_idx: int = rng.randi_range(0, CLONE_PAULDRON_CATALOG.size() - 1) if rng != null else randi_range(0, CLONE_PAULDRON_CATALOG.size() - 1)
	return sanitize_clone_profile({
		"helmet_marking": str(CLONE_HELMET_MARKINGS[hm_idx]["id"]),
		"helmet_color": col_id,
		"torso_marking": str(CLONE_TORSO_MARKINGS[tm_idx]["id"]),
		"torso_color": col_id,
		"legs_marking": str(CLONE_LEGS_MARKINGS[lm_idx]["id"]),
		"legs_color": col_id,
		"visor": str(CLONE_VISOR_CATALOG[vis_idx]["id"]),
		"backpack": str(CLONE_BACKPACK_CATALOG[bp_idx]["id"]),
		"kama": str(CLONE_KAMA_CATALOG[km_idx]["id"]),
		"pauldron": str(CLONE_PAULDRON_CATALOG[pl_idx]["id"]),
	})


func get_clone_legion_color_entry(color_id: String) -> Dictionary:
	return find_entry(CLONE_LEGION_COLORS, color_id)


func get_loadout(slot: int) -> Dictionary:
	if slot < 0 or slot >= LOADOUT_SLOTS or slot >= saved_loadouts.size():
		return {}
	var entry = saved_loadouts[slot]
	if typeof(entry) != TYPE_DICTIONARY or (entry as Dictionary).is_empty():
		return {}
	return sanitize_jedi_profile(entry)


func save_loadout(slot: int, profile: Dictionary) -> void:
	if slot < 0 or slot >= LOADOUT_SLOTS:
		return
	while saved_loadouts.size() < LOADOUT_SLOTS:
		saved_loadouts.append({})
	saved_loadouts[slot] = sanitize_jedi_profile(profile)
	save_profile()


func clear_loadout(slot: int) -> void:
	if slot < 0 or slot >= saved_loadouts.size():
		return
	saved_loadouts[slot] = {}
	save_profile()


func find_entry(catalog: Array, entry_id: String) -> Dictionary:
	for entry in catalog:
		if str(entry["id"]) == entry_id:
			return entry
	return catalog[0]


func _load_clone_skins_manifest() -> Dictionary:
	if _clone_skins_manifest_loaded:
		return _clone_skins_manifest_cache
	_clone_skins_manifest_loaded = true
	if not FileAccess.file_exists(CLONE_SKINS_MANIFEST_PATH):
		return _clone_skins_manifest_cache
	var f := FileAccess.open(CLONE_SKINS_MANIFEST_PATH, FileAccess.READ)
	if f == null:
		return _clone_skins_manifest_cache
	var parsed = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) == TYPE_DICTIONARY:
		_clone_skins_manifest_cache = parsed
	return _clone_skins_manifest_cache


func get_clone_skin_entry(skin_id: String) -> Dictionary:
	var base: Dictionary = find_entry(CLONE_SKIN_CATALOG, skin_id).duplicate(true)
	var manifest: Dictionary = _load_clone_skins_manifest()
	var resolved_id: String = str(base.get("id", "standard_501st"))
	var skins_dict: Dictionary = manifest.get("skins", manifest) if manifest.has("skins") and typeof(manifest["skins"]) == TYPE_DICTIONARY else manifest
	if skins_dict.has(resolved_id) and typeof(skins_dict[resolved_id]) == TYPE_DICTIONARY:
		var override_entry: Dictionary = skins_dict[resolved_id]
		for k in override_entry.keys():
			base[k] = override_entry[k]
	return base


func save_profile() -> void:
	var data: Dictionary = sanitize_jedi_profile(player_jedi_profile)
	player_jedi_profile = data.duplicate(true)
	data["schema_version"] = PROFILE_SCHEMA_VERSION
	data["saved_loadouts"] = saved_loadouts.duplicate(true)
	data["preferred_team"] = preferred_team
	data["trooper_kill_target"] = maxi(1, trooper_kill_target)
	data["server_ip"] = server_ip
	data["server_port"] = clampi(server_port, 1024, 65535)
	data["player_trooper_skin"] = player_trooper_skin
	player_clone_profile = sanitize_clone_profile(player_clone_profile)
	data["player_clone_profile"] = player_clone_profile.duplicate(true)
	data["randomize_npc_trooper_skins"] = randomize_npc_trooper_skins
	data["npc_jedi_no_robes"] = npc_jedi_no_robes
	data["vr_turn_mode"] = vr_turn_mode
	data["vr_snap_angle_deg"] = vr_snap_angle_deg
	data["vr_comfort_vignette"] = vr_comfort_vignette
	data["vr_vignette_strength"] = vr_vignette_strength
	data["vr_locomotion_mode"] = vr_locomotion_mode
	data["vr_seated_mode"] = vr_seated_mode
	data["vr_height_offset"] = vr_height_offset
	data["left_handed_mode"] = left_handed_mode
	data["vr_dominant_hand"] = vr_dominant_hand
	data["vr_swap_sticks"] = vr_swap_sticks
	data["vr_saber_pitch_deg"] = clampf(vr_saber_pitch_deg, -45.0, 45.0)
	_write_json_atomic(PROFILE_PATH, data)


func load_profile() -> void:
	var raw = _read_json(PROFILE_PATH)
	if typeof(raw) != TYPE_DICTIONARY:
		return
	var parsed: Dictionary = raw
	player_jedi_profile = sanitize_jedi_profile(parsed)
	if parsed.has("saved_loadouts") and typeof(parsed["saved_loadouts"]) == TYPE_ARRAY:
		var loaded_arr: Array = parsed["saved_loadouts"]
		saved_loadouts = [{}, {}, {}]
		for i in mini(LOADOUT_SLOTS, loaded_arr.size()):
			if typeof(loaded_arr[i]) == TYPE_DICTIONARY and not (loaded_arr[i] as Dictionary).is_empty():
				saved_loadouts[i] = sanitize_jedi_profile(loaded_arr[i])
	if parsed.has("preferred_team"):
		var pt := str(parsed["preferred_team"])
		preferred_team = pt if (pt == "jedi" or pt == "trooper") else "jedi"
	if parsed.has("trooper_kill_target"):
		trooper_kill_target = clampi(int(_num(parsed, "trooper_kill_target", DEFAULT_TROOPER_KILL_TARGET)), 10, 200)
	if parsed.has("server_ip"):
		var ip := str(parsed["server_ip"]).strip_edges()
		if not ip.is_empty():
			server_ip = ip
	if parsed.has("server_port"):
		server_port = clampi(int(_num(parsed, "server_port", 7777)), 1024, 65535)
	if parsed.has("player_trooper_skin"):
		var candidate_skin := str(parsed["player_trooper_skin"])
		player_trooper_skin = candidate_skin if _catalog_has(CLONE_SKIN_CATALOG, candidate_skin) else "standard_501st"
	if parsed.has("player_clone_profile") and typeof(parsed["player_clone_profile"]) == TYPE_DICTIONARY:
		player_clone_profile = sanitize_clone_profile(parsed["player_clone_profile"])
	else:
		player_clone_profile = DEFAULT_CLONE_PROFILE.duplicate(true)
	if parsed.has("randomize_npc_trooper_skins"):
		randomize_npc_trooper_skins = bool(parsed["randomize_npc_trooper_skins"])
	if parsed.has("npc_jedi_no_robes"):
		npc_jedi_no_robes = bool(parsed["npc_jedi_no_robes"])
	if parsed.has("vr_turn_mode"):
		var tm := str(parsed["vr_turn_mode"])
		vr_turn_mode = tm if (tm == "snap" or tm == "smooth") else "snap"
	if parsed.has("vr_snap_angle_deg"):
		vr_snap_angle_deg = clampf(float(_num(parsed, "vr_snap_angle_deg", 35.0)), 15.0, 90.0)
	if parsed.has("vr_comfort_vignette"):
		vr_comfort_vignette = bool(parsed["vr_comfort_vignette"])
	if parsed.has("vr_vignette_strength"):
		var vs := str(parsed["vr_vignette_strength"])
		vr_vignette_strength = vs if VR_VIGNETTE_LEVELS.has(vs) else ("medium" if vr_comfort_vignette else "off")
		vr_comfort_vignette = vr_vignette_strength != "off"
	else:
		vr_vignette_strength = "medium" if vr_comfort_vignette else "off"
	if parsed.has("vr_locomotion_mode"):
		var lm := str(parsed["vr_locomotion_mode"])
		vr_locomotion_mode = lm if VR_LOCOMOTION_MODES.has(lm) else "smooth"
	if parsed.has("vr_seated_mode"):
		vr_seated_mode = bool(parsed["vr_seated_mode"])
	if parsed.has("vr_height_offset"):
		vr_height_offset = clampf(float(_num(parsed, "vr_height_offset", 0.0)), -0.5, 0.6)
	if parsed.has("left_handed_mode"):
		set_left_handed_mode(bool(parsed["left_handed_mode"]), false)
	elif parsed.has("vr_dominant_hand"):
		var dh := str(parsed["vr_dominant_hand"])
		set_left_handed_mode(dh == "left", false)
	if parsed.has("vr_swap_sticks"):
		vr_swap_sticks = bool(parsed["vr_swap_sticks"])
	if parsed.has("vr_saber_pitch_deg"):
		vr_saber_pitch_deg = clampf(float(_num(parsed, "vr_saber_pitch_deg", -22.0)), -45.0, 45.0)
