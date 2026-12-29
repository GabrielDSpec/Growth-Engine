import os
import tempfile
import unittest
from unittest import mock

from core.video_factory import blender_renderer as br


class ExtraLibraryTests(unittest.TestCase):
    def test_disabled_when_env_empty(self):
        with mock.patch.dict(os.environ, {"VF_MODELS_3D_DIR": ""}):
            self.assertEqual(br.get_extra_library_root(), "")
            self.assertEqual(br.scan_extra_library(), [])

    def test_scan_and_role_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "procedural"))
            os.makedirs(os.path.join(tmp, "polyhaven", "models", "Barrel_01"))
            for rel in ("procedural/zombie.glb", "polyhaven/models/Barrel_01/Barrel_01.gltf", "polyhaven/models/Barrel_01/Barrel_01.bin"):
                with open(os.path.join(tmp, rel), "wb") as fh:
                    fh.write(b"x")
            with mock.patch.dict(os.environ, {"VF_MODELS_3D_DIR": tmp}):
                names = {a["name"] for a in br.scan_extra_library()}
                self.assertEqual(names, {"zombie", "Barrel_01"})  # .bin ignorado
                with mock.patch.object(br, "list_3d_models", return_value={r: [] for r in br.VALID_3D_ROLES}):
                    chosen = br.resolve_active_3d_models()
                    self.assertTrue(chosen["zombie"].endswith("zombie.glb"))
                    self.assertTrue(chosen["prop"].endswith("Barrel_01.gltf"))

    def test_iso_requires_existing_model(self):
        with mock.patch.object(br, "find_blender_executable", return_value="blender.exe"):
            with self.assertRaises(ValueError):
                br.render_iso_sprites([{"name": "x", "path": "Z:/nao/existe.glb"}], tempfile.gettempdir())
            with self.assertRaises(ValueError):
                br.render_iso_sprites([], tempfile.gettempdir())


if __name__ == "__main__":
    unittest.main()
