"""Testes de regressão dos 8 pilares do VideoDirectorBible e curadoria de SFX."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core.video_factory import diorama_layout, pz_anim_catalog, pz_character_studio, sfx_organizer


def _make_fake_pz_index():
    return {
        "total_tiles": 20,
        "sprites": {
            "floors_interior_tilesandwood_01_0": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "floors_interior_tilesandwood_01_1": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "blends_street_01_0": {"category": "street", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "floors_exterior_street_01_16": {"category": "street", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "walls_exterior_house_01_0": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_house_01_1": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_exterior_house_01_2": {"category": "walls", "w": 128, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_house_01_9": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_exterior_house_01_10": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "fixtures_windows_01_1": {"category": "other", "w": 64, "h": 120, "offX": 60, "offY": 60},
            "vegetation_ornamental_01_0": {"category": "vegetation", "w": 90, "h": 120, "offX": 20, "offY": 100},
            "vegetation_ornamental_01_1": {"category": "vegetation", "w": 90, "h": 120, "offX": 20, "offY": 100},
            "street_decoration_01_0": {"category": "street", "w": 40, "h": 160, "offX": 40, "offY": 60},
            "appliances_cooking_01_0": {
                "category": "appliances",
                "def": {"custom_name": "Stove", "group_name": "Modern", "facing": "S", "room_tags": ["container:stove"]},
            },
            "appliances_cooking_01_24": {
                "category": "appliances",
                "def": {"custom_name": "Microwave", "group_name": "White", "facing": "S", "room_tags": ["container:microwave"]},
            },
            "appliances_refrigeration_01_0": {
                "category": "appliances",
                "def": {"custom_name": "Fridge", "group_name": "White", "facing": "S", "room_tags": ["container:fridge"]},
            },
            "fixtures_counters_01_0": {
                "category": "furniture",
                "def": {"custom_name": "Counter", "group_name": "Wood", "facing": "S", "room_tags": ["container:counter"]},
            },
        },
    }


def _kitchen_script_scenes():
    return [
        {
            "id": "1",
            "headline": "UMA LATA DESTRUIU 6 MESES",
            "narration": "Você sobreviveu seis meses e perdeu a base por causa de uma lata de sopa.",
            "environment": "safehouse_kitchen",
            "scene_mood": "urgent",
            "moodles": [],
        },
        {
            "id": "2",
            "headline": "A ARMADILHA DO MICRO-ONDAS",
            "narration": "Qualquer metal dentro do micro-ondas solta faísca na hora. A cozinha vira cinzas.",
            "environment": "safehouse_kitchen",
            "scene_mood": "tense",
            "moodles": [],
        },
        {
            "id": "3",
            "headline": "EXTINTOR NÃO VAI TE SALVAR",
            "narration": "Extintores são raríssimos. Se o fogo pegar nas paredes de madeira você entra em pânico.",
            "environment": "corridor_panic",
            "scene_mood": "urgent",
            "moodles": ["panico"],
        },
        {
            "id": "4",
            "headline": "O TRUQUE QUE SALVA A BASE",
            "narration": "Tenha água no inventário principal, nunca na mochila, e apague o fogo antes de espalhar.",
            "environment": "safehouse_living",
            "scene_mood": "revelation",
            "moodles": [],
        },
        {
            "id": "5",
            "headline": "FUGIR OU PERDER TUDO",
            "narration": "Se o fogo já subiu, larga o equipamento e pula a janela para a rua.",
            "environment": "street_night",
            "scene_mood": "tense",
            "moodles": [],
        },
    ]


class TestDirectorBible(unittest.TestCase):
    def test_resolve_character_tolerant_and_default_first(self):
        sample_chars = [
            {"id": "diaz_copia", "name": "Diaz", "role": "survivor"},
            {"id": "maria_01", "name": "Maria", "role": "survivor"},
        ]
        with patch.object(pz_character_studio, "_load_characters_raw", return_value=sample_chars):
            self.assertEqual(pz_character_studio.resolve_character_tolerant("diaz")["id"], "diaz_copia")
            self.assertEqual(pz_character_studio.resolve_character_tolerant("Diaz")["id"], "diaz_copia")
            self.assertEqual(pz_character_studio.resolve_character_tolerant("diaz_copia")["id"], "diaz_copia")
            self.assertEqual(pz_character_studio.resolve_character_tolerant("")["id"], "diaz_copia")
            self.assertEqual(pz_character_studio.resolve_character_tolerant(None)["id"], "diaz_copia")
            self.assertIsNone(
                pz_character_studio.resolve_character_tolerant("inexistente", fallback_to_first=False)
            )
            self.assertEqual(
                pz_character_studio.resolve_character_tolerant("inexistente", fallback_to_first=True)["id"],
                "diaz_copia",
            )

    def test_firefighter_archetype_retires_padded_hood(self):
        models = [cl["model"] for cl in pz_anim_catalog.PZ_ARCHETYPES["firefighter"]["clothes_3d"]]
        self.assertNotIn("Bob_JacketPadded.x", models)
        self.assertIn("Bob_Jacket.x", models)

    def test_acting_negation_and_no_urgent_sprint_in_interior(self):
        with tempfile.TemporaryDirectory() as tmp:
            def _touch(name):
                p = os.path.join(tmp, f"{name}.x")
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("xof")
                return {"name": name, "path": p, "category": "test"}

            fake_catalog = {
                "categories": {
                    "idle": [_touch("Bob_Idle"), _touch("Bob_IdleBat")],
                    "walk": [_touch("Bob_Walk")],
                    "run": [_touch("Bob_Run")],
                    "sprint": [_touch("Bob_Sprint")],
                    "loot_low": [_touch("Bob_Duffelbag_Loot")],
                    "loot_mid": [_touch("Bob_IdleLooting_Mid")],
                    "climb_window": [_touch("Bob_ClimbWindow")],
                }
            }

            # Cena urgente na cozinha SEM verbo de corrida -> Bob_Idle (NUNCA Bob_Sprint!)
            s1 = {
                "headline": "PERIGO NA COZINHA",
                "narration": "Você perdeu seis meses na cozinha.",
                "environment": "safehouse_kitchen",
                "scene_mood": "urgent",
            }
            pick1 = pz_anim_catalog.pick_pz_native_animation(
                "survivor", s1, catalog=fake_catalog, scene_index=0, theme="safehouse_kitchen", has_window=False
            )
            self.assertEqual(pick1["name"], "Bob_Idle")

            # Negação "nunca na mochila" NÃO deve disparar loot_low
            s_neg = {
                "headline": "ÁGUA",
                "narration": "Tenha água no inventário principal, nunca na mochila.",
                "environment": "safehouse_kitchen",
                "scene_mood": "calm",
            }
            pick_neg = pz_anim_catalog.pick_pz_native_animation(
                "survivor", s_neg, catalog=fake_catalog, scene_index=1, theme="safehouse_kitchen", has_window=False
            )
            self.assertEqual(pick_neg["name"], "Bob_Idle")

            # Janela só dispara climb_window quando has_window=True
            s_win = {
                "headline": "FUGA",
                "narration": "Pula a janela agora!",
                "environment": "street_night",
                "scene_mood": "tense",
            }
            pick_no_win = pz_anim_catalog.pick_pz_native_animation(
                "survivor", s_win, catalog=fake_catalog, scene_index=0, theme="street_exterior", has_window=False
            )
            self.assertNotEqual(pick_no_win["name"], "Bob_ClimbWindow")
            pick_win = pz_anim_catalog.pick_pz_native_animation(
                "survivor", s_win, catalog=fake_catalog, scene_index=0, theme="street_exterior", has_window=True
            )
            self.assertEqual(pick_win["name"], "Bob_ClimbWindow")

    def test_video_director_bible_continuity_and_pure_interiors(self):
        idx = _make_fake_pz_index()
        scenes = _kitchen_script_scenes()
        bible = diorama_layout.build_video_director_bible(scenes, index=idx)
        self.assertEqual(bible["primary_interior_theme"], "safehouse_kitchen")
        self.assertEqual(
            bible["scene_themes"],
            ["safehouse_kitchen", "safehouse_kitchen", "safehouse_kitchen", "safehouse_kitchen", "street_exterior"],
        )

        def _fake_extract(tile_names=None, **_kwargs):
            return {
                "tiles": {tn: f"C:/fake/{tn}.png" for tn in (tile_names or [])},
                "extracted_count": 0,
                "cached_count": len(tile_names or []),
            }

        with patch.object(diorama_layout, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            p1 = diorama_layout.build_diorama_plan(scenes[0], index=idx, world_state=bible, scene_index=0)
            p2 = diorama_layout.build_diorama_plan(scenes[1], index=idx, world_state=bible, scene_index=1)
            p5 = diorama_layout.build_diorama_plan(scenes[4], index=idx, world_state=bible, scene_index=4)

        names_1 = [p["name"] for p in p1["placements"]]
        names_2 = [p["name"] for p in p2["placements"]]
        names_5 = [p["name"] for p in p5["placements"]]

        # Interior puro: ZERO arbustos, ZERO placa STOP, plantas idênticas entre S1 e S2
        for bad in ("Veg_0", "Veg_1", "Street_Sign"):
            self.assertNotIn(bad, names_1)
            self.assertNotIn(bad, names_2)
        self.assertEqual(names_1, names_2)
        self.assertTrue(p1["is_interior"])
        self.assertFalse(p1["effects"]["fire"])
        self.assertTrue(p2["effects"]["fire"])
        self.assertEqual(p2["effects"]["fire_anchor_type"], "countertop")
        self.assertEqual(p1["zombie_count"], 0)
        self.assertEqual(p2["zombie_count"], 0)
        self.assertEqual(p1["character_facing_deg"], diorama_layout.DEFAULT_CHARACTER_FACING_DEG)

        # Exterior tem fachada + janela + vegetação/STOP apenas fora
        self.assertFalse(p5["is_interior"])
        self.assertTrue(p5["has_window"])
        self.assertIn("Veg_0", names_5)
        self.assertIn("Street_Sign", names_5)
        self.assertNotIn("Street_Crate", names_5)

    def test_blender_diorama_script_constants_and_shadows(self):
        script_path = os.path.join("blender_studio", "render_diorama.py")
        with open(script_path, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertRegex(src, r'SCRIPT_VERSION\s*=\s*"(?:4|5)\.\d+"')
        self.assertIn("PZ_CHARACTER_TARGET_HEIGHT = 1.30", src)
        self.assertIn("_create_grounded_character_shadow", src)
        self.assertIn("m_obj.visible_shadow = False", src)
        self.assertIn("_make_fire_sprite_material", src)

    def test_sfx_curation_duration_blacklist_budget_and_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "alert/alert_long_quadcopter.wav": ("alert", 22.0, ["quadcopter"]),
                "alert/alert_short_clean.wav": ("alert", 1.1, ["alert", "panic"]),
                "impact/impact_huge.wav": ("impact", 39.6, ["impact"]),
                "impact/impact_short.wav": ("impact", 0.9, ["impact"]),
                "whoosh/whoosh_short.wav": ("whoosh", 0.7, ["whoosh"]),
                "ui/ui_click.wav": ("ui", 0.35, ["ui"]),
                "ambience/amb_rain.wav": ("ambience", 18.0, ["rain"]),
            }
            items = []
            for rel, (cat, dur, tags) in files.items():
                full = os.path.join(tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as fh:
                    fh.write(b"RIFFdata")
                items.append(
                    {
                        "rel_path": rel,
                        "category": cat,
                        "clean_name": os.path.splitext(os.path.basename(rel))[0],
                        "original_name": os.path.basename(rel),
                        "tags": tags,
                        "duration_sec": dur,
                    }
                )
            with open(os.path.join(tmp, "sfx_index.json"), "w", encoding="utf-8") as fh:
                json.dump({"target_dir": tmp, "items": items}, fh)

            # 1) Cenas apenas internas (sem chuva) e mood urgent SEM moodles -> NÃO toca alert nem chuva!
            scenes_internal = [
                {"id": "1", "visual_type": "hook", "environment": "safehouse_kitchen", "scene_mood": "urgent", "moodles": [], "start_frame": 0, "duration_frames": 90},
                {"id": "2", "visual_type": "info", "environment": "safehouse_kitchen", "scene_mood": "urgent", "moodles": [], "start_frame": 90, "duration_frames": 60},
                {"id": "3", "visual_type": "info", "environment": "safehouse_kitchen", "scene_mood": "tense", "moodles": [], "start_frame": 150, "duration_frames": 30},
            ]
            events = sfx_organizer.pick_sfx_for_video(
                scenes_internal, fps=30, template_type="pz_3d_isometric", sfx_dir=tmp, total_duration_frames=180
            )
            cats = [e["category"] for e in events]
            rels = [e["rel_path"] for e in events]
            self.assertNotIn("ambience", cats)
            self.assertNotIn("alert", cats)
            self.assertNotIn("alert/alert_long_quadcopter.wav", rels)
            self.assertNotIn("impact/impact_huge.wav", rels)
            # Cena 1 impact (frame 2) + cena 2 whoosh (frame 88, 86f >= 75f); cena 3 (frame 148, 60f < 75f) -> bloqueada pelo cooldown
            self.assertEqual(len(events), 2)
            self.assertGreaterEqual(events[1]["fromFrame"] - events[0]["fromFrame"], 75)

            # 2) Cena com moodle real + cena externa -> permite alert curto e ambience baixa (0.06)
            scenes_moodle = [
                {"id": "1", "visual_type": "info", "environment": "street_night", "scene_mood": "tense", "moodles": ["panico"], "start_frame": 0, "duration_frames": 120},
            ]
            ev2 = sfx_organizer.pick_sfx_for_video(
                scenes_moodle, fps=30, template_type="pz_3d_isometric", sfx_dir=tmp, total_duration_frames=120
            )
            amb = [e for e in ev2 if e["category"] == "ambience"]
            alerts = [e for e in ev2 if e["category"] == "alert"]
            self.assertEqual(len(amb), 1)
            self.assertLessEqual(amb[0]["volume"], 0.08)
            self.assertEqual(len(alerts), 1)
            self.assertEqual(alerts[0]["rel_path"], "alert/alert_short_clean.wav")
            self.assertLessEqual(alerts[0]["volume"], 0.20)


if __name__ == "__main__":
    unittest.main()
