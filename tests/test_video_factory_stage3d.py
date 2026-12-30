"""Motor de palco 3D (`ps2` e `minecraft`)."""

import glob
import os
import re
import unittest

from core.video_factory import stage_contract as sc
from core.video_factory import style_registry as sr

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotion_studio", "src")
STAGE3D = os.path.join(SRC, "styles", "stage3d")


def _read(*parts):
    with open(os.path.join(STAGE3D, *parts), encoding="utf-8") as handle:
        return handle.read()


class Stage3DTests(unittest.TestCase):
    def test_only_ps2_and_minecraft_moved_to_the_3d_stage(self):
        styles = {s["id"]: s for s in sr.list_styles()}
        self.assertEqual({k for k, s in styles.items() if s["engine"] == "stage3d"}, {"ps2", "minecraft"})
        for style in styles.values():
            if style["family"] == "webgl_3d" and style["id"] not in ("ps2", "minecraft"):
                self.assertEqual(style["engine"], "webgl", style["id"])
        self.assertFalse(styles["minecraft"].get("pilot"))
        with open(os.path.join(SRC, "compositions", "UniversalStyleVideo.tsx"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("  stage3d: Stage3DEngine,\n", source)
        self.assertIn("  webgl: WebGLEngine,\n", source)

    def test_archetypes_cover_the_registered_variants(self):
        table = re.search(r"ARCHETYPES[^=]*= \{(.*?)\}", _read("Stage3D.tsx")).group(1)
        self.assertEqual({s["variant"] for s in sr.list_styles() if s["engine"] == "stage3d"}, set(re.findall(r"(\w+):", table)))

    def test_every_world_and_effect_is_built(self):
        for name in ("WorldStreet3D.tsx", "WorldVoxel3D.tsx"):
            moods = re.search(r"_MOODS[^=]*= \{(.*?)\n\};", _read("worlds", name), re.S).group(1)
            self.assertEqual(set(re.findall(r"^  (\w+):", moods, re.M)), set(sc.STAGE_WORLDS), name)
        with open(os.path.join(SRC, "styles", "stage", "timeline.ts"), encoding="utf-8") as handle:
            drawn = _read("Effects3D.tsx") + _read("rigs", "Actor3D.tsx") + handle.read()
        for effect in set(sc.STAGE_FX) - {"stopwatch", "geiger_dial", "bar_graph", "alert_banner"}:
            self.assertIn(f"'{effect}'", drawn)

    def test_code_is_a_pure_function_of_the_frame(self):
        files = [p for p in glob.glob(os.path.join(STAGE3D, "**", "*.ts*"), recursive=True)]
        self.assertGreaterEqual(len(files), 12)
        for path in files:
            with open(path, encoding="utf-8") as handle:
                self.assertNotRegex(handle.read(), r"Math\.random|Date\.now|new Date|performance\.now|useState|useFrame|setTimeout|useEffect|shadowMap|castShadow", path)

    def test_voxel_blocks_are_textured_with_nearest_filter(self):
        atlas = _read("materials", "pixelAtlas.ts")
        self.assertIn("THREE.DataTexture", atlas)
        self.assertIn("magFilter = THREE.NearestFilter", atlas)
        for block in ("grass_top", "grass_side", "dirt", "stone", "planks", "log", "leaves", "brick", "water", "glass", "window", "asphalt"):
            self.assertRegex(atlas, rf"\n  {block}: ")
        self.assertIn("instancedMesh", _read("kit.tsx"))

    def test_mouth_follows_speech_only_when_asked(self):
        self.assertIn("spec.speaking && mouth", _read("rigs", "Actor3D.tsx"))


if __name__ == "__main__":
    unittest.main()
