"""Testes unitários do rig nativo `Bip01`, catálogo `anims_X`, arquétipos e fallback Mixamo."""

import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.video_factory import blender_renderer, diorama_layout, pz_anim_catalog

BLENDER_STUDIO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "blender_studio"))
if BLENDER_STUDIO_DIR not in sys.path:
    sys.path.insert(0, BLENDER_STUDIO_DIR)
import pz_native_rig  # noqa: E402


_SYNTHETIC_SKINNED_X = """xof 0303txt 0032
template Mesh {
 <3d82ab44-62da-11cf-ab39-0020af71e433>
 DWORD nVertices;
}
Frame Dummy01 {
 FrameTransformMatrix {
  1.0,0.0,0.0,0.0, 0.0,1.0,0.0,0.0, 0.0,0.0,1.0,0.0, 0.0,0.0,0.0,1.0;;
 }
 Frame Bip01 {
  FrameTransformMatrix {
   1.0,0.0,0.0,0.0, 0.0,1.0,0.0,0.0, 0.0,0.0,1.0,0.0, 0.0,0.5,0.0,1.0;;
  }
 }
}
Mesh Body {
 3;
 0.0;0.0;0.0;,
 1.0;0.0;0.0;,
 0.0;1.0;0.0;;
 1;
 3;0,1,2;;
 MeshTextureCoords c1 {
  3;
  0.0;0.0;,
  1.0;0.25;,
  0.5;1.0;;
 }
 SkinWeights {
  "Bip01";
  2;
  0, 1;
  0.75, 0.25;
  1.0,0.0,0.0,0.0, 0.0,1.0,0.0,0.0, 0.0,0.0,1.0,0.0, 0.0,-0.5,0.0,1.0;;
 }
}
"""

_SYNTHETIC_ANIM_X = """xof 0303txt 0032
AnimTicksPerSecond {
 4800;
}
AnimationSet Bob_TestWalk {
 Animation {
  { Bip01 }
  AnimationKey R {
   0;
   2;
   0;4;1.0,0.0,0.0,0.0;;,
   1600;4;0.707107,0.707107,0.0,0.0;;;
  }
  AnimationKey S {
   1;
   2;
   0;3;1.0,1.0,1.0;;,
   1600;3;1.0,1.0,1.0;;;
  }
  AnimationKey T {
   2;
   2;
   0;3;0.0,0.5,0.0;;,
   1600;3;0.2,0.55,0.1;;;
  }
 }
}
"""


class TestPzNativeRigAndCatalog(unittest.TestCase):
    def test_axis_conversion_directx_to_blender(self):
        # (x, y, z)_dx -> (x, -z, y)_bl
        self.assertEqual(pz_native_rig.dx_vec_to_blender(1.0, 2.0, 3.0), (1.0, -3.0, 2.0))
        q_bl = pz_native_rig.dx_quat_to_blender(1.0, 0.0, 0.0, 0.0)
        self.assertAlmostEqual(q_bl[0], 1.0, places=5)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in q_bl)), 1.0, places=5)
        m_bl = pz_native_rig.dx_matrix_to_blender_rows([
            1, 0, 0, 0,
            0, 1, 0, 0,
            0, 0, 1, 0,
            1, 2, 3, 1,
        ])
        # Translação DX (1, 2, 3) deve virar Blender (1, -3, 2) na última coluna
        self.assertAlmostEqual(m_bl[3], 1.0, places=5)
        self.assertAlmostEqual(m_bl[7], -3.0, places=5)
        self.assertAlmostEqual(m_bl[11], 2.0, places=5)

    def test_parse_x_skinned_mesh_and_animation(self):
        mesh = pz_native_rig.parse_x_skinned_mesh(_SYNTHETIC_SKINNED_X, is_text=True)
        self.assertEqual(mesh["frame_order"], ["Dummy01", "Bip01"])
        self.assertEqual(mesh["frames"]["Bip01"]["parent"], "Dummy01")
        self.assertEqual(len(mesh["vertices"]), 3)
        self.assertEqual(len(mesh["faces"]), 1)
        self.assertAlmostEqual(mesh["uvs"][1][1], 0.75, places=5)
        self.assertIn("Bip01", mesh["skin_weights"])
        self.assertEqual(mesh["skin_weights"]["Bip01"]["indices"], [0, 1])

        anim = pz_native_rig.parse_x_animation(_SYNTHETIC_ANIM_X, is_text=True)
        self.assertEqual(anim["name"], "Bob_TestWalk")
        self.assertEqual(anim["ticks_per_second"], 4800)
        self.assertEqual(anim["max_tick"], 1600)
        self.assertEqual(len(anim["tracks"]["Bip01"]["R"]), 2)
        self.assertEqual(len(anim["tracks"]["Bip01"]["S"]), 2)
        self.assertEqual(len(anim["tracks"]["Bip01"]["T"]), 2)

    def test_reject_binary_x(self):
        with self.assertRaises(ValueError):
            pz_native_rig.parse_x_skinned_mesh("xof 0303bin 0032\x00\x01", is_text=True)

    def test_anim_catalog_and_semantic_picking(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "pz"
            bob = game / "media" / "anims_X" / "Bob"
            zom = game / "media" / "anims_X" / "Zombie"
            cache = Path(tmp) / "cache"
            bob.mkdir(parents=True, exist_ok=True)
            zom.mkdir(parents=True, exist_ok=True)
            for fn in ("Bob_ClimbWindow.X", "Bob_IdleLooting_Mid.X", "Bob_Idle.X", "Bob_Walk.X", "Bob_Run.X", "Bob_AimToIdle_Handgun.X"):
                (bob / fn).write_text(_SYNTHETIC_ANIM_X, encoding="latin-1")
            for fn in ("Zombie_Walk.X", "Zombie_Bite.X", "Zombie_Idle.X"):
                (zom / fn).write_text(_SYNTHETIC_ANIM_X, encoding="latin-1")

            cat = pz_anim_catalog.build_or_load_pz_anim_catalog(game_dir=str(game), cache_dir=str(cache), force_rebuild=True)
            self.assertEqual(cat["indexed_count"], 9)
            self.assertTrue((cache / "pz_anims_catalog.json").is_file())

            a_win = pz_anim_catalog.pick_pz_native_animation("survivor", {"narration": "Pula a janela rápido!"}, cat)
            a_mic = pz_anim_catalog.pick_pz_native_animation("survivor", {"headline": "A ARMADILHA DO MICRO-ONDAS", "narration": "Colocou metal no micro-ondas."}, cat)
            a_zom = pz_anim_catalog.pick_pz_native_animation("zombie", {"narration": "Um zumbi se aproxima."}, cat)
            a_bite = pz_anim_catalog.pick_pz_native_animation("zombie", {"narration": "Evite a mordida do infectado."}, cat)

            self.assertEqual(a_win["category"], "climb_window")
            self.assertEqual(a_mic["category"], "loot_mid")
            self.assertEqual(a_zom["category"], "zombie_walk")
            self.assertEqual(a_bite["category"], "zombie_bite")

    def test_world_state_archetype_continuity_and_hash_diff(self):
        sc1 = {"id": "1", "narration": "Incêndio e extintor na cozinha.", "environment": "safehouse_kitchen"}
        sc2 = {"id": "2", "narration": "O fogo espalhou na cozinha.", "environment": "safehouse_kitchen"}
        ws = diorama_layout.build_video_world_state([sc1, sc2], index={"sprites": {}})
        self.assertEqual(ws["protagonist_archetype"], "firefighter")

        h_mix = blender_renderer.compute_blender_scene_hash(
            scene_spec={"id": "1"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=24,
            script_version="2.7",
            extra_assets={"characters_sig": [{"role": "survivor", "rig_backend": "mixamo"}]},
            scene_mode="pz_cutscene",
        )
        h_bip = blender_renderer.compute_blender_scene_hash(
            scene_spec={"id": "1"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=24,
            script_version="2.7",
            extra_assets={"characters_sig": [{"role": "survivor", "rig_backend": "pz_bip01"}]},
            scene_mode="pz_cutscene",
        )
        self.assertNotEqual(h_mix, h_bip)

    def test_fallback_to_mixamo_when_anims_x_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no_pz"
            cat = pz_anim_catalog.build_or_load_pz_anim_catalog(game_dir=str(missing), cache_dir=str(Path(tmp) / "cache"))
            self.assertEqual(cat["indexed_count"], 0)
            self.assertIsNone(pz_anim_catalog.pick_pz_native_animation("survivor", {"narration": "Pula a janela"}, cat))


if __name__ == "__main__":
    unittest.main()
