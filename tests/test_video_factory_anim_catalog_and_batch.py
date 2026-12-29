"""Fase 2: catálogo completo de animações, efeitos genéricos `scene_fx` e lote do Blender."""

import ast
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from blender_studio import scene_fx
from core.video_factory import blender_renderer as br
from core.video_factory import pz_anim_catalog as cat
from core.video_factory import script_guard

ROOT = Path(__file__).resolve().parents[1]
DIORAMA_SRC = (ROOT / "blender_studio" / "render_diorama.py").read_text(encoding="utf-8")


def _write_x(path: Path, heights, seconds: float = 1.0) -> None:
    """Grava um `.X` ASCII mínimo com a trilha de posição do osso raiz `Bip01`."""
    n = len(heights)
    keys = ",\n".join(f"{round(i * seconds * 4800 / max(1, n - 1))};3;0.0,0.0,{h:.4f};;" for i, h in enumerate(heights))
    path.write_text(
        "xof 0303txt 0032\n"
        "AnimTicksPerSecond {\n 4800;\n}\n"
        "AnimationSet Take {\n"
        " Animation {\n  { Dummy01 }\n  AnimationKey {\n 2;\n 1;\n 0;3;0.0,0.0,9.0;;;\n }\n }\n"
        f" Animation {{\n  {{ Bip01 }}\n  AnimationKey {{\n 2;\n {n};\n {keys};\n }}\n }}\n"
        "}\n",
        encoding="ascii",
    )


def _fake_game(root: Path) -> Path:
    bob = root / "media" / "anims_X" / "Bob"
    zom = root / "media" / "anims_X" / "Zombie"
    (bob / "DraggingBwd").mkdir(parents=True)
    zom.mkdir(parents=True)
    stand, low, floor = [0.5, 0.5], [0.2, 0.2], [0.05, 0.05]
    for name in (
        "Bob_Idle", "Bob_Walk", "Bob_Run", "Bob_RunBat", "Bob_IdleLooting_Mid", "Bob_IdleChopFood", "Bob_IdlePour_Bottle",
        "Bob_Water_GardenSpray", "Bob_ClimbWindow", "Bob_Crowbar_DoorLeft", "Bob_Attack1Hand01_Hit", "Bob_IdleAimHandgun",
        "Bob_AttackHandgun", "Bob_Reload_Handgun", "Bob_BandageUpperBody", "Bob_IdleHammering", "Bob_Dig_Shovel",
        "Bob_IdleChopDownTree", "Bob_IdleEating_Box", "Bob_EmoteSurrender", "Bob_HitReact_01", "Bob_IdleHBreathing",
    ):
        _write_x(bob / f"{name}.X", stand)
    _write_x(bob / "Bob_IdleLooting_Low.x", low)
    _write_x(bob / "Bob_IdleSneak.X", [0.4, 0.4])
    _write_x(bob / "Bob_WalkSneak.X", [0.4, 0.4])
    _write_x(bob / "Bob_SitGround_Eating.X", floor)
    _write_x(bob / "Bob_SatChair_Bandage.X", [0.32, 0.32])
    _write_x(bob / "Bob_LookLeft.x", [0.35, 0.35])
    _write_x(bob / "Bob_EndDeath.X", [0.5, 0.3, 0.06], seconds=2.0)
    _write_x(bob / "DraggingBwd" / "Bob_WalkBwd_Drag.X", stand)
    for name in ("Zombie_Idle", "Zombie_Walk", "Zombie_Lunge", "Zombie_Bite_Success"):
        _write_x(zom / f"{name}.X", stand)
    _write_x(zom / "Zombie_Crawl.X", [0.03, 0.03])
    actions = root / "media" / "AnimSets" / "player" / "actions"
    actions.mkdir(parents=True)
    (actions / "Reload.xml").write_text(
        "<animNode><m_AnimName>Bob_Reload_Handgun</m_AnimName><m_Looped>false</m_Looped></animNode>", encoding="utf-8"
    )
    return root


class TestFullAnimCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.game = _fake_game(Path(cls._tmp.name) / "game")
        cls.cache = Path(cls._tmp.name) / "cache"
        cls.catalog = cat.build_full_anim_catalog(game_dir=str(cls.game), cache_dir=str(cls.cache))
        cls.by_name = {a["name"]: a for a in cls.catalog["animations"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _pick(self, action, actor="survivor", **kw):
        found = cat.resolve_best_animation(action, actor_type=actor, catalog=self.catalog, **kw)
        return found["name"] if found else None

    def test_catalogs_every_file_including_subfolders(self):
        on_disk = [p for p in (self.game / "media" / "anims_X").rglob("*") if p.suffix.lower() == ".x"]
        self.assertEqual(self.catalog["total_animations"], len(on_disk))
        self.assertIn("Bob_WalkBwd_Drag", self.by_name)
        self.assertTrue((self.cache / cat.FULL_CATALOG_FILENAME).is_file())

    def test_posture_playback_and_duration(self):
        self.assertEqual(self.by_name["Bob_Idle"]["posture"], "standing")
        self.assertEqual(self.by_name["Bob_IdleLooting_Low"]["posture"], "crouching")
        for seated in ("Bob_SitGround_Eating", "Bob_SatChair_Bandage", "Bob_LookLeft", "Zombie_Crawl"):
            self.assertEqual(self.by_name[seated]["posture"], "sitting_or_prone", seated)
        self.assertEqual(self.by_name["Bob_EndDeath"]["duration_frames"], 48)
        self.assertEqual(self.by_name["Bob_EndDeath"]["playback"], "one_shot")
        self.assertEqual(self.by_name["Bob_Reload_Handgun"]["playback"], "one_shot")
        self.assertEqual(self.by_name["Bob_Walk"]["playback"], "loop")

    def test_semantic_resolution_for_every_action(self):
        expected = {
            "idle": "Bob_Idle", "walk": "Bob_Walk", "run": "Bob_Run", "sneak": "Bob_WalkSneak",
            "loot": "Bob_IdleLooting_Mid", "cook": "Bob_IdleChopFood", "pour": "Bob_IdlePour_Bottle",
            "extinguish": "Bob_Water_GardenSpray", "climb_window": "Bob_ClimbWindow", "open_door": "Bob_Crowbar_DoorLeft",
            "melee_swing": "Bob_Attack1Hand01_Hit", "firearm_aim": "Bob_IdleAimHandgun",
            "firearm_shoot": "Bob_AttackHandgun", "reload": "Bob_Reload_Handgun", "bandage_heal": "Bob_BandageUpperBody",
            "carpentry_build": "Bob_IdleHammering", "farm_dig": "Bob_Dig_Shovel", "chop_tree": "Bob_IdleChopDownTree",
            "eat_drink": "Bob_IdleEating_Box", "panic": "Bob_EmoteSurrender", "hit_react": "Bob_HitReact_01",
            "death": "Bob_EndDeath",
        }
        self.assertEqual({a: self._pick(a) for a in expected}, expected)
        zombie = {
            "zombie_idle": "Zombie_Idle", "zombie_walk": "Zombie_Walk", "zombie_attack": "Zombie_Lunge",
            "zombie_bite": "Zombie_Bite_Success",
        }
        self.assertEqual({a: self._pick(a, "zombie") for a in zombie}, zombie)
        self.assertEqual(set(expected) | set(zombie), set(cat.ANIM_TAGS))

    def test_combined_tags_aliases_and_unknown(self):
        self.assertEqual(self._pick(["sneak", "idle"]), "Bob_IdleSneak")
        self.assertEqual(self._pick("cavar"), "Bob_Dig_Shovel")
        self.assertEqual(self._pick("Pular Janela"), "Bob_ClimbWindow")
        self.assertEqual(self._pick("walk", "zombie"), "Zombie_Walk")
        self.assertIsNone(self._pick("tocar_piano"))
        self.assertIsNone(self._pick([]))

    def test_name_lookalikes_do_not_leak_tags(self):
        self.assertNotIn("eat_drink", self.by_name["Bob_IdleHBreathing"]["tags"])
        self.assertNotIn("shove", self.by_name["Bob_Dig_Shovel"]["tags"])

    def test_sitting_or_prone_is_blocked_for_standing_actions(self):
        only_seated = {"animations": [self.by_name["Bob_SitGround_Eating"], self.by_name["Bob_SatChair_Bandage"]]}
        for action in ("eat_drink", "bandage_heal"):
            self.assertIsNone(cat.resolve_best_animation(action, catalog=only_seated))
            self.assertIsNotNone(cat.resolve_best_animation(action, require_standing=False, catalog=only_seated))

    def test_incremental_cache_by_mtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            game, cache = _fake_game(Path(tmp) / "g"), str(Path(tmp) / "c")
            cat.build_full_anim_catalog(game_dir=str(game), cache_dir=cache)
            with mock.patch.object(cat, "_read_root_track", side_effect=AssertionError("não deveria reler")):
                cat.build_full_anim_catalog(game_dir=str(game), cache_dir=cache)
            target = game / "media" / "anims_X" / "Bob" / "Bob_Idle.X"
            _write_x(target, [0.05, 0.05, 0.05])
            os.utime(target, ns=(10**18, 10**18))
            real, seen = cat._read_root_track, []
            with mock.patch.object(cat, "_read_root_track", side_effect=lambda p: (seen.append(p), real(p))[1]):
                again = cat.build_full_anim_catalog(game_dir=str(game), cache_dir=cache)
            self.assertEqual([os.path.basename(p) for p in seen], ["Bob_Idle.X"])
            idle = next(a for a in again["animations"] if a["name"] == "Bob_Idle")
            self.assertEqual(idle["posture"], "sitting_or_prone")

    def test_missing_game_keeps_previous_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            kept = Path(tmp) / cat.FULL_CATALOG_FILENAME
            kept.write_text('{"animations": [1]}', encoding="utf-8")
            empty = cat.build_full_anim_catalog(game_dir=str(Path(tmp) / "nada"), cache_dir=tmp)
            self.assertEqual(empty["total_animations"], 0)
            self.assertEqual(kept.read_text(encoding="utf-8"), '{"animations": [1]}')

    def test_director_actions_reach_the_catalog(self):
        base = cat.build_or_load_pz_anim_catalog(game_dir=str(self.game), cache_dir=str(self.cache))
        with (
            mock.patch.object(br, "get_pz_game_dir", return_value=str(self.game)),
            mock.patch.object(cat, "_load_full_catalog_cached", return_value=self.catalog),
        ):
            pick = lambda act: br._pick_pz_anim_from_director_action("survivor", act, base, scene_index=1)["name"]
            self.assertEqual(pick("farm_dig"), "Bob_Dig_Shovel")
            self.assertEqual(pick("sneak"), "Bob_IdleSneak")
            # Cena ímpar escolhia `Bob_RunBat`, uma corrida segurando um taco inexistente
            self.assertEqual(pick("run"), "Bob_Run")
        for action in br.CATALOG_ACTION_ITEMS:
            self.assertIn(action, script_guard.VALID_CHARACTER_ACTION)


class TestSceneFx(unittest.TestCase):
    def test_all_eight_effects_have_a_blender_builder(self):
        tree = ast.parse(DIORAMA_SRC)
        table = next(
            n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_SCENE_FX_BUILDERS"
        )
        self.assertEqual({k.value for k in table.keys}, set(scene_fx.SCENE_FX_TYPES))
        self.assertEqual(len(scene_fx.SCENE_FX_TYPES), 8)
        functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({v.id for v in table.values} <= functions)

    def test_normalize_accepts_names_dicts_and_aliases(self):
        out = scene_fx.normalize_scene_fx(
            ["fumaça-invalida", "poeira", {"type": "gunshot", "at": 0.5, "cell": [3, 4], "intensity": 99}], 101, default_cell=(7, 8)
        )
        self.assertEqual([f["type"] for f in out], ["dust_puff", "muzzle_flash"])
        self.assertEqual(out[0]["cell"], [7.0, 8.0])
        self.assertEqual((out[1]["start_frame"], out[1]["end_frame"], out[1]["intensity"]), (51, 101, 2.0))

    def test_legacy_effects_and_declared_ones_are_unified(self):
        spec = {
            "characters": [{"cell": [2, 3], "beats": [{"action": "pour_water", "start_frame": 10}]}],
            "effects": {"fire": True, "rain": True, "focal_gx": 1, "focal_gy": 0, "fire_intensity": 1.3},
            "scene_fx": ["fire", "smoke", "blood_splat"],
        }
        kinds = [f["type"] for f in scene_fx.collect_scene_fx(spec, 100)]
        self.assertEqual(kinds, ["fire", "water_stream", "rain", "smoke", "blood_splat"])
        sparks = scene_fx.collect_scene_fx({"effects": {"hazard_state": "sparks"}}, 48)
        self.assertEqual([f["type"] for f in sparks], ["sparks"])
        self.assertEqual(scene_fx.collect_scene_fx({}, 48), [])

    def test_actions_trigger_their_own_effect(self):
        beats = [
            {"action": "firearm_shoot", "start_frame": 1, "facing_deg": -90},
            {"action": "look_around", "start_frame": 40},
        ]
        fx = scene_fx.fx_from_beats(beats, [5, 6], 90)
        self.assertEqual([(f["type"], f["start_frame"], f["end_frame"]) for f in fx], [("muzzle_flash", 1, 39)])

    def test_script_guard_keeps_only_known_effects(self):
        scene = {"headline": "Cavando", "narration": "Cavando a horta.", "scene_mood": "calm"}
        out = script_guard.normalize_scene_director(
            {"environment": "vegetable_garden", "character_action": "farm_dig", "scene_fx": ["poeira", "laser"]}, scene
        )
        self.assertEqual(out["character_action"], "farm_dig")
        self.assertEqual(out["scene_fx"], ["dust_puff"])


_FAKE_BLENDER = textwrap.dedent(
    """
    import json, sys, time
    args = sys.argv[sys.argv.index("--") + 1:]
    def render(path):
        spec = json.load(open(path, encoding="utf-8"))
        if spec.get("hang") and args[0] == "--batch-manifest":
            time.sleep(60)
        if spec.get("fail_in_batch") and args[0] == "--batch-manifest":
            raise ValueError("falha simulada")
        open(spec["output_mp4"], "wb").write(args[0].encode())
    if args[0] == "--spec":
        render(args[1]); sys.exit(0)
    man = json.load(open(args[1], encoding="utf-8")); rows = []
    for i, p in enumerate(man["specs"]):
        row = {"spec_path": p, "ok": True, "error": "", "render_time_sec": 0.1}
        try:
            render(p)
        except Exception as exc:
            row.update(ok=False, error=str(exc))
        rows.append(row)
        json.dump({"scenes": rows}, open(man["report_path"], "w", encoding="utf-8"))
        print(f"[render_diorama] LOTE {i+1}/{len(man['specs'])} {'OK' if row['ok'] else 'FALHA'} 0.1s", flush=True)
    """
)


class TestBlenderBatch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.fake = self.dir / "fake_blender.py"
        self.fake.write_text(_FAKE_BLENDER, encoding="utf-8")
        real = br.build_scene_render_cmd

        def _cmd(exe, script, target, batch=False):
            full = real(exe, script, target, batch=batch)
            return [sys.executable, str(self.fake), *full[full.index("--"):]]

        patcher = mock.patch.object(br, "build_scene_render_cmd", side_effect=_cmd)
        patcher.start()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(patcher.stop)

    def _job(self, name, timeout=20.0, **extra):
        spec = self.dir / f"{name}.json"
        spec.write_text(json.dumps({"output_mp4": str(self.dir / f"{name}.mp4"), **extra}), encoding="utf-8")
        return {"spec_path": str(spec), "timeout_sec": timeout}

    def test_batch_renders_all_scenes_in_a_single_process(self):
        jobs, seen = [self._job("a"), self._job("b")], []
        with mock.patch.object(br.subprocess, "Popen", wraps=subprocess.Popen) as popen:
            rows = br.run_blender_batch("blender", br.BLENDER_DIORAMA_SCRIPT_PATH, str(self.dir), jobs, lambda n, ok: seen.append((n, ok)))
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(seen, [(1, True), (2, True)])
        self.assertTrue(all(r["ok"] for r in rows.values()))
        manifest = json.loads((self.dir / "batch_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["specs"], [os.path.abspath(j["spec_path"]) for j in jobs])

    def test_hung_scene_is_killed_and_finished_ones_survive(self):
        jobs = [self._job("ok"), self._job("travada", timeout=1.0, hang=True)]
        rows = br.run_blender_batch("blender", br.BLENDER_DIORAMA_SCRIPT_PATH, str(self.dir), jobs)
        self.assertEqual(list(rows), [os.path.abspath(jobs[0]["spec_path"])])

    def test_failed_scene_falls_back_to_single_spec(self):
        real_write = br._write_json_atomic

        def _write(path, data):
            if os.path.basename(path) == "spec_02.json":
                data = {**data, "fail_in_batch": True}
            real_write(path, data)

        plan = {"theme": "safehouse_living", "placements": [], "effects": {}, "character_cell": [2, 2], "layout_hash": "h"}
        with (
            mock.patch.object(br, "find_blender_executable", return_value="blender"),
            mock.patch.object(br, "prepare_diorama_tile_kit", return_value={"floor_interior": "a.png"}),
            mock.patch.object(br, "resolve_active_3d_models", return_value={"survivor": str(self.fake)}),
            mock.patch.object(br, "scan_mixamo_animations", return_value=[]),
            mock.patch.object(br, "build_diorama_plan", side_effect=lambda **_k: dict(plan, effects={"fire": True})),
            mock.patch.object(br, "_write_json_atomic", side_effect=_write),
        ):
            res = br.render_scenes_with_blender(
                [{"id": f"c{i}", "narration": "Sala.", "duration_frames": 60} for i in range(3)],
                str(self.dir / "job"), 1080, 1920, scene_mode="diorama_pz",
            )
        self.assertEqual((res["rendered_scenes"], res["failed_scenes"]), (3, []))
        self.assertEqual([m["rendered_in_batch"] for m in res["scenes_meta"]], [True, False, True])
        clip = self.dir / "job" / "blender_clips" / "scene_02.mp4"
        self.assertEqual(clip.read_bytes(), b"--spec")
        spec = json.loads((self.dir / "job" / "blender_clips" / "spec_01.json").read_text(encoding="utf-8"))
        self.assertTrue(spec["render_scale_720p"])
        self.assertEqual((spec["width"], spec["height"]), (1080, 1920))


class TestRenderCommandAndResolution(unittest.TestCase):
    def test_command_line_modes(self):
        single = br.build_scene_render_cmd("b", br.BLENDER_DIORAMA_SCRIPT_PATH, "s.json")
        batch = br.build_scene_render_cmd("b", br.BLENDER_DIORAMA_SCRIPT_PATH, "m.json", batch=True)
        self.assertEqual(single[-3:], ["--", "--spec", "s.json"])
        self.assertEqual(batch[-3:], ["--", "--batch-manifest", "m.json"])
        self.assertEqual(br.build_scene_render_cmd("b", br.BLENDER_SCRIPT_PATH, "s.json")[-2:], ["--", "s.json"])

    def test_clips_at_720p_and_stills_at_full_resolution(self):
        tree = ast.parse(DIORAMA_SRC)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_clip_resolution")
        ns = {"CLIP_720P_SHORT_SIDE": 720}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "clip", "exec"), ns)
        res = ns["_clip_resolution"]
        self.assertEqual(res(1080, 1920, "process", True), (720, 1280))
        self.assertEqual(res(1920, 1080, "loop", True), (1280, 720))
        self.assertEqual(res(1080, 1920, "still", True), (1080, 1920))
        self.assertEqual(res(1080, 1920, "process", False), (1080, 1920))
        self.assertEqual(res(540, 960, "process", True), (540, 960))
        self.assertIn("CLIP_TAA_SAMPLES = 4", DIORAMA_SRC)


if __name__ == "__main__":
    unittest.main()
