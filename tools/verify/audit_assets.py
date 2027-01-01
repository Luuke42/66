"""Audit all exported Order 66 GLB files against GTX 1650 & GitHub size budgets.

Verifies presence, binary glTF 2.0 header magic, file sizes (<= 25 MB hard cap,
tighter per-category caps), and manifest JSON integrity.
"""

import json
import struct
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")

EXPECTED_GLBS = {
    # Characters (Delegate A)
    "assets/characters/clone_501st.glb": 15.0,
    "assets/characters/jedi_body_male.glb": 15.0,
    "assets/characters/jedi_body_female.glb": 15.0,
    "assets/characters/jedi_body_armored.glb": 15.0,
    "assets/characters/jedi_body_sentinel.glb": 15.0,
    "assets/characters/jedi_hood_up.glb": 2.5,
    "assets/characters/jedi_hood_down.glb": 2.5,
    "assets/characters/jedi_heads/head_human_male_a.glb": 4.0,
    "assets/characters/jedi_heads/head_human_male_b.glb": 4.0,
    "assets/characters/jedi_heads/head_human_male_c.glb": 4.0,
    "assets/characters/jedi_heads/head_jedi_armored_helmet.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_female_caucasian.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_female_asian.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_female_african.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_male_young.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_male_asian.glb": 4.0,
    "assets/characters/jedi_heads/head_mh_male_elder.glb": 4.0,
    # v1.31.0 Film-Reference Alien Jedi Heads & Modular Facial Hair / Padawan Braid
    "assets/characters/jedi_heads/head_togruta.glb": 4.0,
    "assets/characters/jedi_heads/head_zabrak.glb": 4.0,
    "assets/characters/jedi_heads/head_keldor.glb": 4.0,
    "assets/characters/jedi_facial/beard_obiwan.glb": 1.5,
    "assets/characters/jedi_facial/beard_quigon.glb": 1.5,
    "assets/characters/jedi_facial/beard_short.glb": 1.5,
    "assets/characters/jedi_facial/padawan_braid.glb": 1.5,
    # Modular Jedi Hair (MakeHuman Community CC0 1.0)
    "assets/characters/jedi_hair/hair_short_knight.glb": 2.5,
    "assets/characters/jedi_hair/hair_messy_padawan.glb": 2.5,
    "assets/characters/jedi_hair/hair_bob_consular.glb": 2.5,
    "assets/characters/jedi_hair/hair_braid_guardian.glb": 2.5,
    "assets/characters/jedi_hair/hair_ponytail_sentinel.glb": 2.5,
    "assets/characters/jedi_hair/hair_long_master.glb": 2.5,
    "assets/characters/jedi_hair/hair_afro_knight.glb": 2.5,
    # Weapons & Hilts (Delegate B)
    "assets/weapons/dc15s_blaster.glb": 8.0,
    "assets/weapons/dc17_sidearm.glb": 8.0,
    "assets/weapons/hilt_guardian.glb": 8.0,
    "assets/weapons/hilt_sentinel.glb": 8.0,
    "assets/weapons/hilt_consular.glb": 8.0,
    "assets/weapons/hilt_master.glb": 8.0,
    # Modular Clone Tactical Gear (Battlefront II + Captain Rex Reference)
    "assets/characters/clone_gear/clone_gear_sun_visor.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_sniper_visor.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_macrobinoculars.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_rangefinder.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_rangefinder_down.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_backpack.glb": 3.5,
    "assets/characters/clone_gear/clone_gear_comms_pack.glb": 3.5,
    "assets/characters/clone_gear/clone_gear_jetpack.glb": 4.0,
    "assets/characters/clone_gear/clone_gear_kama.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_kama_holsters.glb": 3.5,
    "assets/characters/clone_gear/clone_gear_holsters.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_pauldron_officer.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_pauldron_heavy.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_pauldron_rex.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_pauldron_arc.glb": 3.0,
    "assets/characters/clone_gear/clone_gear_chest_rig.glb": 3.0,
    # Fallen Order Modular Lightsaber Forge Parts (46 combinable parts + 3D Kyber Crystal)
    "assets/weapons/saber_parts/emitter_anakin_graflex.glb": 1.5,
    "assets/weapons/saber_parts/emitter_graflex_hero.glb": 1.5,
    "assets/weapons/saber_parts/emitter_darksaber.glb": 1.5,
    "assets/weapons/saber_parts/emitter_sovereign.glb": 1.5,
    "assets/weapons/saber_parts/emitter_obiwan_thinneck.glb": 1.5,
    "assets/weapons/saber_parts/emitter_luke_v2.glb": 1.5,
    "assets/weapons/saber_parts/emitter_mace_electrum.glb": 1.5,
    "assets/weapons/saber_parts/emitter_rey_scavenger.glb": 1.5,
    "assets/weapons/saber_parts/emitter_kylo_crossguard.glb": 1.5,
    "assets/weapons/saber_parts/emitter_kanan_shroud.glb": 1.5,
    "assets/weapons/saber_parts/emitter_ahsoka_fluted.glb": 1.5,
    "assets/weapons/saber_parts/emitter_sentinel_temple.glb": 1.5,
    "assets/weapons/saber_parts/emitter_high_republic.glb": 1.5,
    "assets/weapons/saber_parts/switch_graflex_clamp.glb": 1.5,
    "assets/weapons/saber_parts/switch_graflex_knurled.glb": 1.5,
    "assets/weapons/saber_parts/switch_darksaber.glb": 1.5,
    "assets/weapons/saber_parts/switch_sovereign.glb": 1.5,
    "assets/weapons/saber_parts/switch_obiwan_clamp.glb": 1.5,
    "assets/weapons/saber_parts/switch_luke_control.glb": 1.5,
    "assets/weapons/saber_parts/switch_mace_gold_band.glb": 1.5,
    "assets/weapons/saber_parts/switch_rey_twist_gear.glb": 1.5,
    "assets/weapons/saber_parts/switch_kylo_vented.glb": 1.5,
    "assets/weapons/saber_parts/switch_kanan_emitter_lock.glb": 1.5,
    "assets/weapons/saber_parts/switch_consular_plate.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_t_track_grips.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_darksaber.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_sovereign.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_rotj_grenade.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_grenade_ribbed.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_mace_rubber_bars.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_rey_cloth_wrap.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_kylo_scarred_steel.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_kanan_ridged.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_leather_wrap.glb": 1.5,
    "assets/weapons/saber_parts/sleeve_wood_brylark.glb": 1.5,
    "assets/weapons/saber_parts/pommel_graflex_dring.glb": 1.5,
    "assets/weapons/saber_parts/pommel_darksaber.glb": 1.5,
    "assets/weapons/saber_parts/pommel_sovereign.glb": 1.5,
    "assets/weapons/saber_parts/pommel_rotj_lug_cap.glb": 1.5,
    "assets/weapons/saber_parts/pommel_obiwan_gear_cube.glb": 1.5,
    "assets/weapons/saber_parts/pommel_luke_beveled_cap.glb": 1.5,
    "assets/weapons/saber_parts/pommel_mace_electrum_cap.glb": 1.5,
    "assets/weapons/saber_parts/pommel_rey_lug_cap.glb": 1.5,
    "assets/weapons/saber_parts/pommel_kylo_jagged_vent.glb": 1.5,
    "assets/weapons/saber_parts/pommel_kanan_flat_cap.glb": 1.5,
    "assets/weapons/saber_parts/pommel_spiked_crown.glb": 1.5,
    "assets/weapons/saber_parts/kyber_crystal.glb": 1.5,
    # Props (Delegate B)
    "assets/environment/props/jedi_crest.glb": 4.0,
    "assets/environment/props/astromech_r2.glb": 6.0,
    "assets/environment/props/astromech_r2_red.glb": 4.0,
    "assets/environment/props/astromech_r2_gold.glb": 4.0,
    "assets/environment/props/astromech_r2_green.glb": 4.0,
    "assets/environment/props/astromech_r2_black.glb": 4.0,
    "assets/environment/props/astromech_r2_purple.glb": 4.0,
    "assets/environment/props/eta2_anakin.glb": 7.5,
    "assets/environment/props/eta2_obiwan.glb": 7.5,
    "assets/environment/props/eta2_utapau.glb": 7.5,
    "assets/environment/props/eta2_mustafar.glb": 7.5,
    "assets/environment/props/eta2_mace.glb": 7.5,
    "assets/environment/props/eta2_ahsoka.glb": 7.5,
    "assets/environment/props/eta2_yoda.glb": 7.5,
    "assets/environment/props/council_chair.glb": 6.0,
    "assets/environment/props/broken_pillar_drum.glb": 6.0,
    "assets/environment/props/archive_bust.glb": 6.0,
    "assets/environment/props/temple_bench.glb": 6.0,
    "assets/environment/props/republic_crate_low.glb": 6.0,
    "assets/environment/props/republic_crate_tall.glb": 6.0,
    "assets/environment/props/holo_table.glb": 6.0,
    "assets/environment/props/jedi_statue.glb": 8.0,
    "assets/environment/props/burning_debris.glb": 6.0,
    "assets/environment/props/holo_orrery.glb": 6.0,
    "assets/environment/props/temple_debris_chunks.glb": 4.0,
    "assets/environment/props/customizer_dais.glb": 6.0,
    "assets/environment/props/burning_arch_keystone.glb": 5.0,
    "assets/environment/props/burning_holo_wreck.glb": 5.0,
    "assets/environment/props/scorched_gunship_panel.glb": 5.0,
    "assets/environment/props/laat_gunship.glb": 7.0,
    "assets/environment/props/temple_fountain_tree.glb": 4.0,
    "assets/environment/props/clone_field_barricade.glb": 2.0,
    "assets/environment/props/explosive_power_cell.glb": 2.0,
    "assets/environment/props/temple_chandelier.glb": 2.5,
    "assets/environment/props/temple_blast_door.glb": 2.5,
    "assets/environment/props/temple_wall_tapestry.glb": 2.0,
    "assets/environment/props/temple_weapon_rack.glb": 2.5,
    "assets/environment/props/hangar_gantry_crane.glb": 2.5,
    # v1.30.0 Episode III Temple Landmarks
    "assets/environment/props/temple_archive_bust.glb": 4.0,
    "assets/environment/props/temple_holo_starmap.glb": 4.0,
    "assets/environment/props/temple_recall_beacon.glb": 4.0,
    "assets/environment/props/temple_crashed_speeder.glb": 4.0,
    # v1.31.0 Interactive Temple World Props
    "assets/environment/props/temple_holobook_cassette.glb": 1.5,
    "assets/environment/props/temple_security_console.glb": 2.5,
    "assets/environment/props/temple_holocron_shrine.glb": 2.5,
    # v1.34.0 Republic Venator-Class Star Destroyer Hero Props
    "assets/environment/props/venator_hyperdrive_core.glb": 8.0,
    "assets/environment/props/venator_medical_pod.glb": 4.0,
    "assets/environment/props/venator_holo_bridge_table.glb": 4.0,
    "assets/environment/props/venator_control_console.glb": 4.0,
    # v1.38.0 Sketchfab CC-BY 4.0 Community Hero Assets (Fleet, Speeders, Living Droids & Holocron)
    "assets/environment/props/arc170_starfighter.glb": 6.0,
    "assets/environment/props/laat_gunship_escort.glb": 6.0,
    "assets/environment/props/munificent_frigate.glb": 10.0,
    "assets/environment/props/coruscant_xj6_speeder.glb": 4.0,
    "assets/environment/props/droid_gonk.glb": 4.0,
    "assets/environment/props/droid_mouse.glb": 4.0,
    "assets/environment/props/droid_jn66_archive.glb": 4.0,
    "assets/environment/props/jedi_holocron_hero.glb": 4.0,
    # v2.1.0 Lightsaber Dojo Hero Props
    "assets/environment/props/dojo_training_remote.glb": 2.5,
    "assets/environment/props/dojo_holocron_pedestal.glb": 2.5,
    # v3.0.0 Padawan Campaign Characters & Environments
    "assets/characters/huyang.glb": 6.0,
    "assets/characters/mace_windu.glb": 6.0,
    "assets/characters/mace_windu_one_arm.glb": 6.0,
    "assets/characters/darth_jar_jar.glb": 6.0,
    "assets/environment/temple_saber_workshop.glb": 10.0,
    "assets/environment/props/saber_workbench.glb": 4.0,
    "assets/environment/props/eta2_cockpit_vr.glb": 10.0,
    "assets/environment/props/arc170_cockpit_vr.glb": 8.0,
    "assets/environment/naboo_theed_hangar.glb": 10.0,
    "assets/environment/props/naboo_n1_starfighter.glb": 4.0,
    # VR Hands
    "assets/characters/vr_hands/vr_hand_jedi_l.glb": 4.0,
    "assets/characters/vr_hands/vr_hand_jedi_r.glb": 4.0,
    "assets/characters/vr_hands/vr_hand_trooper_l.glb": 4.0,
    "assets/characters/vr_hands/vr_hand_trooper_r.glb": 4.0,
    "assets/characters/vr_hands/vr_hand_jedi_robed_l.glb": 4.0,
    "assets/characters/vr_hands/vr_hand_jedi_robed_r.glb": 4.0,
    # Environment (Delegate C)
    "assets/environment/temple_grand_hall.glb": 18.0,
    "assets/environment/temple_archives.glb": 18.0,
    "assets/environment/temple_council_chamber.glb": 18.0,
    "assets/environment/temple_map_room.glb": 18.0,
    "assets/environment/temple_terrace_skyline.glb": 18.0,
    "assets/environment/temple_east_training.glb": 18.0,
    "assets/environment/temple_west_sanctum.glb": 18.0,
    "assets/environment/temple_black_vault.glb": 18.0,
    "assets/environment/temple_hangar.glb": 18.0,
    "assets/environment/temple_lightsaber_dojo.glb": 14.0,
    "assets/environment/venator_skybox.glb": 12.0,
    # v1.34.0 Republic Venator-Class Star Destroyer Playable Theater (5 Zones)
    "assets/environment/venator_main_hangar.glb": 18.0,
    "assets/environment/venator_bridge_command.glb": 18.0,
    "assets/environment/venator_hyperdrive_reactor.glb": 18.0,
    "assets/environment/venator_corridors_medbay.glb": 18.0,
    "assets/environment/venator_space_vista.glb": 12.0,
    # Animations (Delegate D)
    "assets/animations/jedi_anim_lib.glb": 10.0,
    "assets/animations/trooper_anim_lib.glb": 10.0,
}

EXPECTED_JSONS = [
    "assets/characters/rig_spec.json",
    "assets/characters/heads_manifest.json",
    "assets/characters/clone_skins/clone_skins_manifest.json",
    "assets/weapons/weapons_manifest.json",
    "assets/environment/temple_layout.json",
    "assets/environment/venator_layout.json",
    "assets/animations/anim_metadata.json",
]

EXPECTED_RENDERS = [
    "_renders/char_clone_501st.png",
    "_renders/char_clone_skins_sheet.png",
    "_renders/char_jedi_bodies.png",
    "_renders/char_jedi_heads_sheet.png",
    "_renders/char_jedi_hair_sheet.png",
    "_renders/char_new_jedi_preview.png",
    "_renders/wpn_weapons_hilts.png",
    "_renders/saber_parts_sheet.png",
    "_renders/wpn_saber_expansion_sheet.png",
    "_renders/wpn_kyber_crystal.png",
    "_renders/clone_legions_sheet.png",
    "_renders/clone_gear_sheet.png",
    "_renders/wpn_props_sheet.png",
    "_renders/wpn_destruction_sheet.png",
    "_renders/wpn_hangar_fleet_sheet.png",
    "_renders/wpn_laat_gunship.png",
    "_renders/env_grand_hall.png",
    "_renders/env_archives.png",
    "_renders/env_council.png",
    "_renders/env_terrace_skyline.png",
    "_renders/env_map_room.png",
    "_renders/env_east_training.png",
    "_renders/env_west_sanctum.png",
    "_renders/env_black_vault.png",
    "_renders/env_hangar.png",
    "_renders/env_coruscant_skybox_360.png",
    "_renders/venator_props_sheet.png",
    "_renders/env_venator_hangar.png",
    "_renders/env_venator_bridge.png",
    "_renders/env_venator_reactor.png",
    "_renders/env_venator_corridors.png",
    "_renders/env_venator_vista.png",
    "_renders/anim_jedi_poses.png",
    "_renders/anim_trooper_poses.png",
]


def is_valid_glb(path: Path) -> tuple[bool, str]:
    size = path.stat().st_size
    if size < 12:
        return False, "too small"
    with open(path, "rb") as f:
        magic, version, length = struct.unpack("<4sII", f.read(12))
    if magic != b"glTF":
        return False, f"bad magic {magic!r}"
    if version != 2:
        return False, f"unsupported version {version}"
    if length != size:
        return False, f"length mismatch header={length} actual={size}"
    return True, "ok"


def main() -> int:
    missing = []
    oversized = []
    invalid = []
    total_mb = 0.0

    print("=== GLB AUDIT ===")
    for rel, max_mb in EXPECTED_GLBS.items():
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
            continue
        mb = p.stat().st_size / (1024 * 1024)
        total_mb += mb
        ok, msg = is_valid_glb(p)
        if not ok:
            invalid.append((rel, msg))
            print(f"  [BAD]  {rel} ({mb:.2f} MB): {msg}")
        elif mb > max_mb or mb > 25.0:
            oversized.append((rel, mb, max_mb))
            print(f"  [BIG]  {rel} ({mb:.2f} MB > {max_mb:.1f} MB)")
        else:
            print(f"  [OK]   {rel} ({mb:.2f} MB)")

    print(f"\nTotal GLB size: {total_mb:.2f} MB")

    print("\n=== JSON MANIFESTS ===")
    for rel in EXPECTED_JSONS:
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            print(f"  [OK]   {rel} ({len(data)} top-level keys)")
            if rel == "assets/characters/clone_skins/clone_skins_manifest.json":
                skins = data.get("skins", data)
                if isinstance(skins, dict):
                    for sid, info in skins.items():
                        if not isinstance(info, dict):
                            continue
                        glb_path = str(info.get("glb_path", ""))
                        if glb_path.startswith("res://"):
                            gp = ROOT / glb_path[len("res://"):]
                            if not gp.exists():
                                missing.append(glb_path)
                                print(f"    [MISS] skin '{sid}' glb: {glb_path}")
                            else:
                                smb = gp.stat().st_size / (1024 * 1024)
                                ok, msg = is_valid_glb(gp)
                                if not ok:
                                    invalid.append((glb_path, msg))
                                    print(f"    [BAD]  skin '{sid}' glb: {msg}")
                                elif smb > 15.0 or smb > 25.0:
                                    oversized.append((glb_path, smb, 15.0))
                                    print(f"    [BIG]  skin '{sid}' glb ({smb:.2f} MB > 15.0 MB)")
                                else:
                                    print(f"    [OK]   skin '{sid}' glb ({smb:.2f} MB)")
                        for tex_key in ("armor_albedo", "helmet_albedo", "armor_roughness", "helmet_roughness", "armor_normal", "helmet_normal"):
                            tpath = str(info.get(tex_key, ""))
                            if tpath.startswith("res://"):
                                tp = ROOT / tpath[len("res://"):]
                                if not tp.exists():
                                    missing.append(tpath)
                                    print(f"    [MISS] skin '{sid}' {tex_key}: {tpath}")
                        mat_ov = info.get("material_overrides", {})
                        if isinstance(mat_ov, dict):
                            for mat_name, ov in mat_ov.items():
                                if isinstance(ov, dict):
                                    for ch, tpath in ov.items():
                                        if isinstance(tpath, str) and tpath.startswith("res://"):
                                            tp = ROOT / tpath[len("res://"):]
                                            if not tp.exists():
                                                missing.append(tpath)
                                                print(f"    [MISS] skin '{sid}' {mat_name}.{ch}: {tpath}")
        except Exception as exc:
            invalid.append((rel, str(exc)))
            print(f"  [BAD]  {rel}: {exc}")

    print("\n=== BLENDER VERIFICATION RENDERS (optional local cache) ===")
    optional_renders_missing = 0
    for rel in EXPECTED_RENDERS:
        p = ROOT / rel
        if not p.exists():
            optional_renders_missing += 1
            print(f"  [SKIP] {rel} (cleaned local scratch)")
        else:
            kb = p.stat().st_size / 1024
            print(f"  [OK]   {rel} ({kb:.0f} KB)")
    if optional_renders_missing:
        print(f"  [INFO] {optional_renders_missing}/{len(EXPECTED_RENDERS)} optional local _renders thumbnails absent (non-blocking).")

    print("\n=== UI BACKGROUNDS & SKYBOX ===")
    for rel in ("assets/ui/menu_bg_coruscant_temple.png",):
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
        else:
            mb = p.stat().st_size / (1024 * 1024)
            print(f"  [OK]   {rel} ({mb:.2f} MB)")
    for rel, max_mb in (("assets/environment/coruscant_skybox_360.jpg", 4.0),):
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
        else:
            mb = p.stat().st_size / (1024 * 1024)
            if mb > max_mb:
                oversized.append((rel, mb, max_mb))
                print(f"  [BIG]  {rel} ({mb:.2f} MB > {max_mb:.1f} MB)")
            else:
                print(f"  [OK]   {rel} ({mb:.2f} MB)")

    print("\n=== LAAT DROPSHIP AUDIO ===")
    for rel in (
        "assets/audio/laat_engine_loop.wav",
        "assets/audio/laat_flyby.wav",
        "assets/audio/laat_door_open.wav",
        "assets/audio/laat_door_close.wav",
        "assets/audio/laat_laser_cannon.wav",
    ):
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
        else:
            kb = p.stat().st_size / 1024
            if kb <= 10.0:
                invalid.append((rel, f"unexpectedly small ({kb:.1f} KB)"))
                print(f"  [BAD]  {rel} ({kb:.1f} KB <= 10 KB)")
            else:
                print(f"  [OK]   {rel} ({kb:.1f} KB)")

    print("\n=== MUSIC TRACKS ===")
    for rel in ("assets/audio/beethoven_7_allegretto.mp3",):
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
        else:
            mb = p.stat().st_size / (1024 * 1024)
            if mb < 1.0:
                invalid.append((rel, f"unexpectedly small ({mb:.2f} MB)"))
                print(f"  [BAD]  {rel} ({mb:.2f} MB < 1.0 MB)")
            else:
                print(f"  [OK]   {rel} ({mb:.2f} MB)")

    print(f"\nSUMMARY: missing={len(missing)}, oversized={len(oversized)}, invalid={len(invalid)}")
    return 0 if not (missing or oversized or invalid) else 1


if __name__ == "__main__":
    sys.exit(main())
