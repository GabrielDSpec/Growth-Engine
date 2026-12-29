"""Testes da integração Mixamo (.fbx), retargeting In Place e prioridade sobre procedural."""

import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import blender_renderer as br
from core.video_factory import routes as vf_routes

STUDIO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "blender_studio"))
if STUDIO_DIR not in sys.path:
    sys.path.insert(0, STUDIO_DIR)
import mixamo_utils  # noqa: E402


def _write_dummy_fbx(path: str, size: int = 12 * 1024, mtime: float | None = None) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"F" * size)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


class _FakeKeyframe:
    def __init__(self, frame: float, val: float):
        self.co = [frame, val]
        self.handle_left = [frame - 0.5, val]
        self.handle_right = [frame + 0.5, val]


class _FakeFCurve:
    def __init__(self, data_path: str, array_index: int, values: list[float]):
        self.data_path = data_path
        self.array_index = array_index
        self.keyframe_points = [_FakeKeyframe(float(i + 1), v) for i, v in enumerate(values)]
        self.updated = False

    def update(self) -> None:
        self.updated = True


class _FakeSlottedAction:
    """Simula Action em camadas do Blender 5.x (sem `action.fcurves`)."""

    def __init__(self, fcurves: list[_FakeFCurve]):
        bag = types.SimpleNamespace(fcurves=fcurves)
        strip = types.SimpleNamespace(channelbags=[bag])
        layer = types.SimpleNamespace(strips=[strip])
        self.layers = [layer]


class _FakeHandler:
    def __init__(self, body: dict | None = None):
        raw = json.dumps(body or {}).encode("utf-8")
        self.headers = {"Content-Length": str(len(raw))}
        self.rfile = mock.MagicMock()
        self.rfile.read.return_value = raw
        self.response_payload = None
        self.response_status = None

    def _send_json(self, data, status=200):
        self.response_payload = data
        self.response_status = status


class MixamoIntegrationTests(unittest.TestCase):
    def test_role_priority_prefers_mixamo_over_procedural(self):
        old_mtime = time.time() - 60.0
        with tempfile.TemporaryDirectory() as tmp:
            # Tier 4 (procedural)
            proc_z = os.path.join(tmp, "procedural", "zombie.glb")
            _write_dummy_fbx(proc_z, size=2048, mtime=old_mtime)
            proc_s = os.path.join(tmp, "procedural", "survivor.glb")
            _write_dummy_fbx(proc_s, size=2048, mtime=old_mtime)
            # Tier 2 (mixamo/characters)
            mix_s = os.path.join(tmp, "mixamo", "characters", "survivor_hero.fbx")
            _write_dummy_fbx(mix_s, mtime=old_mtime)
            mix_z = os.path.join(tmp, "mixamo", "characters", "zombie_brute.fbx")
            _write_dummy_fbx(mix_z, mtime=old_mtime)
            # Animation-only FBX must NOT override character model
            anim_z = os.path.join(tmp, "mixamo", "Zombie Walk.fbx")
            _write_dummy_fbx(anim_z, mtime=old_mtime)

            with mock.patch.dict(os.environ, {"VF_MODELS_3D_DIR": tmp}):
                with mock.patch.object(br, "list_3d_models", return_value={r: [] for r in br.VALID_3D_ROLES}):
                    chosen = br.resolve_active_3d_models(for_threejs=False)
                    self.assertEqual(os.path.normpath(chosen["survivor"]), os.path.normpath(mix_s))
                    self.assertEqual(os.path.normpath(chosen["zombie"]), os.path.normpath(mix_z))

                    # For Three.js (.glb only), falls back safely to procedural .glb
                    chosen_three = br.resolve_active_3d_models(for_threejs=True)
                    self.assertEqual(os.path.normpath(chosen_three["survivor"]), os.path.normpath(proc_s))
                    self.assertEqual(os.path.normpath(chosen_three["zombie"]), os.path.normpath(proc_z))

            # Tier 1 (media/video_factory/models_3d/<role>/) beats mixamo/characters/
            local_s = os.path.join(tmp, "local_survivor.fbx")
            _write_dummy_fbx(local_s, mtime=old_mtime)
            catalog = {r: [] for r in br.VALID_3D_ROLES}
            catalog["survivor"] = [{"path": local_s, "threejs_compatible": False}]
            with mock.patch.dict(os.environ, {"VF_MODELS_3D_DIR": tmp}):
                with mock.patch.object(br, "list_3d_models", return_value=catalog):
                    chosen_t1 = br.resolve_active_3d_models(for_threejs=False)
                    self.assertEqual(os.path.normpath(chosen_t1["survivor"]), os.path.normpath(local_s))

    def test_scan_ignores_tiny_and_recent_active_download_fbx(self):
        with tempfile.TemporaryDirectory() as tmp:
            stable = os.path.join(tmp, "mixamo", "Standing Run Forward.fbx")
            tiny = os.path.join(tmp, "mixamo", "Zombie Walk.fbx")
            recent = os.path.join(tmp, "mixamo", "Zombie Attack.fbx")
            future_zip = os.path.join(tmp, "mixamo", "Unarmed Walk Forward.fbx")

            _write_dummy_fbx(stable, size=15 * 1024, mtime=time.time() - 30.0)
            _write_dummy_fbx(tiny, size=1024, mtime=time.time() - 30.0)
            _write_dummy_fbx(recent, size=15 * 1024, mtime=time.time() - 1.0)
            _write_dummy_fbx(future_zip, size=15 * 1024, mtime=time.time() + 3600.0)

            anims = br.scan_mixamo_animations(root_dir=tmp)
            names = {a["name"] for a in anims}
            self.assertIn("Standing Run Forward", names)
            self.assertIn("Unarmed Walk Forward", names)
            self.assertNotIn("Zombie Walk", names)  # < 10 KB
            self.assertNotIn("Zombie Attack", names)  # modificado há < 5s

    def test_classify_mixamo_animation_categories(self):
        cases = {
            "Zombie Walk.fbx": "zombie_walk",
            "Zombie Running.fbx": "zombie_run",
            "Zombie Neck Bite.fbx": "zombie_attack",
            "Zombie Idle.fbx": "zombie_idle",
            "Zombie Scream.fbx": "zombie_scream",
            "Unarmed Walk Forward.fbx": "walk",
            "Standing Run Forward.fbx": "run",
            "Standing Idle 03.fbx": "idle",
            "Terrified Panic.fbx": "panic",
            "crouch idle.fbx": "crouch",
            "Standing Aim Idle 01.fbx": "aim",
            "Standing Death Left 01.fbx": "death",
            "Salsa Dancing.fbx": "other",
        }
        for fname, expected in cases.items():
            with self.subTest(fname=fname):
                self.assertEqual(br.classify_mixamo_animation_name(fname), expected)

    def test_pick_mixamo_animation_by_role_and_scene(self):
        anims = [
            {"name": "Zombie Walk", "path": "z_walk.fbx", "category": "zombie_walk", "is_mixamo": True},
            {"name": "Zombie Neck Bite", "path": "z_atk.fbx", "category": "zombie_attack", "is_mixamo": True},
            {"name": "Zombie Idle", "path": "z_idle.fbx", "category": "zombie_idle", "is_mixamo": True},
            {"name": "Walk", "path": "s_walk.fbx", "category": "walk", "is_mixamo": True},
            {"name": "Run", "path": "s_run.fbx", "category": "run", "is_mixamo": True},
            {"name": "Idle", "path": "s_idle.fbx", "category": "idle", "is_mixamo": True},
        ]
        # Alert / pânico / exaustão (sem mordida explícita: zumbi avança andando em vez de morder no vazio)
        danger_scene = {"visual_type": "alert", "moodles": ["panic", "exaustao"]}
        self.assertEqual(br.pick_mixamo_animation("survivor", danger_scene, anims), "s_run.fbx")
        self.assertEqual(br.pick_mixamo_animation("zombie", danger_scene, anims), "z_walk.fbx")

        # Ataque/mordida explícita: prioriza zombie_attack
        attack_scene = {"visual_type": "alert", "headline": "Ataque e mordida no pescoço"}
        self.assertEqual(br.pick_mixamo_animation("zombie", attack_scene, anims), "z_atk.fbx")

        # Normal
        normal_scene = {"visual_type": "showcase", "moodles": []}
        self.assertEqual(br.pick_mixamo_animation("survivor", normal_scene, anims), "s_walk.fbx")
        self.assertEqual(br.pick_mixamo_animation("zombie", normal_scene, anims), "z_walk.fbx")

        # Outro
        outro_scene = {"visual_type": "outro", "moodles": []}
        self.assertEqual(br.pick_mixamo_animation("survivor", outro_scene, anims), "s_idle.fbx")
        self.assertEqual(br.pick_mixamo_animation("zombie", outro_scene, anims), "z_idle.fbx")

        # Fallback None
        self.assertIsNone(br.pick_mixamo_animation("survivor", normal_scene, []))
        self.assertIsNone(br.pick_mixamo_animation("vehicle", normal_scene, anims))

    def test_bone_prefix_normalization_and_slotted_in_place(self):
        self.assertEqual(mixamo_utils.detect_armature_bone_prefix(["mixamorig:Hips", "mixamorig:Spine"]), "mixamorig:")
        self.assertEqual(mixamo_utils.detect_armature_bone_prefix(["mixamorig9:Hips"]), "mixamorig9:")
        self.assertEqual(mixamo_utils.detect_armature_bone_prefix(["Hips", "Spine"]), "")

        self.assertEqual(
            mixamo_utils.normalize_mixamo_bone_datapath('pose.bones["mixamorig1:Hips"].location', "mixamorig:"),
            'pose.bones["mixamorig:Hips"].location',
        )
        self.assertEqual(
            mixamo_utils.normalize_mixamo_bone_datapath('pose.bones["Hips"].rotation_quaternion', "mixamorig:"),
            'pose.bones["mixamorig:Hips"].rotation_quaternion',
        )

        # Action em camadas (Blender 5.x) sem attribute .fcurves
        fc_x = _FakeFCurve('pose.bones["mixamorig1:Hips"].location', 0, [1.0, 4.0, 8.0])
        fc_y = _FakeFCurve('pose.bones["mixamorig1:Hips"].location', 1, [2.0, 10.0, 20.0])
        fc_z = _FakeFCurve('pose.bones["mixamorig1:Hips"].location', 2, [0.5, 0.9, 0.6])
        fc_rot = _FakeFCurve('pose.bones["mixamorig1:LeftArm"].rotation_quaternion', 0, [0.1, 0.2, 0.3])
        action = _FakeSlottedAction([fc_x, fc_y, fc_z, fc_rot])

        changed = mixamo_utils.normalize_action_bone_prefixes(action, ["mixamorig:Hips", "mixamorig:LeftArm"])
        self.assertEqual(changed, 4)
        self.assertEqual(fc_x.data_path, 'pose.bones["mixamorig:Hips"].location')
        self.assertEqual(fc_rot.data_path, 'pose.bones["mixamorig:LeftArm"].rotation_quaternion')

        # Sem armature => assume Z vertical (preserva idx=2, trava X=0 e Y=1)
        locked = mixamo_utils.strip_root_motion_xy(action, armature=None)
        self.assertEqual(locked, 2)
        self.assertEqual([kp.co[1] for kp in fc_x.keyframe_points], [1.0, 1.0, 1.0])
        self.assertEqual([kp.co[1] for kp in fc_y.keyframe_points], [2.0, 2.0, 2.0])
        self.assertEqual([kp.co[1] for kp in fc_z.keyframe_points], [0.5, 0.9, 0.6])
        self.assertTrue(fc_x.updated and fc_y.updated)

    def test_routes_library_and_iso_sprites_forward_mixamo_params(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_mtime = time.time() - 60.0
            char_p = os.path.join(tmp, "mixamo", "characters", "X Bot.fbx")
            anim_p = os.path.join(tmp, "mixamo", "Standing Run Forward.fbx")
            _write_dummy_fbx(char_p, mtime=old_mtime)
            _write_dummy_fbx(anim_p, mtime=old_mtime)

            with mock.patch.dict(os.environ, {"VF_MODELS_3D_DIR": tmp}):
                h_lib = _FakeHandler()
                handled = vf_routes.handle_video_factory_request(h_lib, "GET", "/api/video-factory/3d/library", {})
                self.assertTrue(handled)
                self.assertEqual(h_lib.response_status, 200)
                self.assertIn("characters", h_lib.response_payload)
                self.assertIn("animations", h_lib.response_payload)
                self.assertEqual(len(h_lib.response_payload["animations"]), 1)
                self.assertEqual(h_lib.response_payload["animations"][0]["category"], "run")

            with mock.patch.object(vf_routes, "render_iso_sprites") as mock_iso:
                mock_iso.return_value = {"out_dir": tmp, "directions": ["S"], "sprites": [], "sheet": None}
                h_iso = _FakeHandler(
                    {
                        "batch": "mixamo_test",
                        "items": [{"name": "xbot", "path": char_p, "fit_height": 2.0}],
                        "directions": 4,
                        "anim_path": anim_p,
                        "strip_root_motion": False,
                        "frames": 4,
                    }
                )
                handled = vf_routes.handle_video_factory_request(h_iso, "POST", "/api/video-factory/3d/iso-sprites", {})
                self.assertTrue(handled)
                self.assertEqual(h_iso.response_status, 201)
                kwargs = mock_iso.call_args.kwargs
                self.assertEqual(kwargs["anim_path"], anim_p)
                self.assertFalse(kwargs["strip_root_motion"])


if __name__ == "__main__":
    unittest.main()
