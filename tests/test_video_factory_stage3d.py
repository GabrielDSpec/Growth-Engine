"""Motor de palco 3D: arquétipos, cenários, acabamentos e carregador de modelos `.glb`."""

import glob
import json
import os
import re
import shutil
import subprocess
import unittest

from core.video_factory import stage_contract as sc
from core.video_factory import style_registry as sr

STUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotion_studio")
SRC = os.path.join(STUDIO, "src")
STAGE3D = os.path.join(SRC, "styles", "stage3d")


def _read(*parts):
    with open(os.path.join(STAGE3D, *parts), encoding="utf-8") as handle:
        return handle.read()


def _source(*parts):
    with open(os.path.join(SRC, *parts), encoding="utf-8") as handle:
        return handle.read()


def _archetypes():
    """Cada linha do mapa ARCHETYPES, por id de estilo."""
    table = re.search(r"const ARCHETYPES[^=]*= \{\n(.*?)\n\};", _read("Stage3D.tsx"), re.S).group(1)
    return {m.group(1): m.group(2) for m in re.finditer(r"^  (\w+): \{(.*?)\},$", table, re.M | re.S)}


def _themes():
    body = _read("worlds", "themes.ts").split("export const THEMES", 1)[1]
    return {m.group(1): m.group(2) for m in re.finditer(r"^  (\w+): \{\n(.*?)\n  \},$", body, re.M | re.S)}


class Stage3DTests(unittest.TestCase):
    def test_every_3d_style_uses_the_stage(self):
        styles = {s["id"]: s for s in sr.list_styles() if s["family"] == "webgl_3d"}
        self.assertEqual({s["engine"] for s in styles.values()}, {"stage3d"})
        self.assertLessEqual({"zach_3d_films", "ps2", "minecraft", "roblox", "sims", "low_poly", "stylized_3d"}, set(styles))
        for style in ("minecraft", "roblox", "sims", "low_poly", "stylized_3d", "zach_3d_films"):
            self.assertFalse(styles[style].get("pilot"), style)
        source = _source("compositions", "UniversalStyleVideo.tsx")
        self.assertIn("  stage3d: Stage3DEngine,\n", source)
        self.assertIn("  webgl: WebGLEngine,\n", source)

    def test_prompt_asks_for_stage_in_every_stage3d_style(self):
        for style in sr.list_styles():
            if "stage3d" in (style["engine"], style.get("stage")):
                example, rules = sr.universal_scene_prompt(style["id"])
                self.assertIn('"stage"', example, style["id"])
                self.assertIn("`stage`", rules, style["id"])

    def test_archetypes_cover_the_registered_styles(self):
        table = _archetypes()
        self.assertEqual({s["id"] for s in sr.list_styles() if "stage3d" in (s["engine"], s.get("stage"))}, set(table))
        rigs = set(re.findall(r"^  (\w+): \{ Rig: ", _read("rigs", "Actor3D.tsx"), re.M))
        self.assertEqual({re.search(r"kind: '(\w+)'", row).group(1) for row in table.values()}, rigs)
        for row in table.values():
            theme = re.search(r"themed\('(\w+)'\)", row)
            self.assertTrue(theme and theme.group(1) in _themes() or "_MOODS" in row, row)

    def test_the_four_new_styles_have_their_own_body_finish_and_world(self):
        table = _archetypes()
        expected = {"roblox": ("toy", "plastic", "toy"), "sims": ("slim", "soft", "home"), "low_poly": ("facet", "facet", "facet"), "stylized_3d": ("hero", "stylized", "stylized")}
        for style, (kind, finish, theme) in expected.items():
            for part in (f"kind: '{kind}'", f"finish: '{finish}'", f"themed('{theme}')"):
                self.assertIn(part, table[style], style)
        self.assertEqual([k for k, row in table.items() if "crystal: true" in row], ["sims"])
        self.assertRegex(table["stylized_3d"], r"bodyShader: finishShader\(\{ shade: .*rim: ")
        self.assertIn("flatShading={finish === 'texel' || finish === 'facet'}", _read("kit.tsx"))
        self.assertIn("hemisphereLight", _read("Stage3D.tsx"))

    def test_themes_differ_and_only_toys_have_studs(self):
        themes = _themes()
        self.assertEqual({k for k, body in themes.items() if "studs: true" in body}, {"toy", "brick"})
        looks = [tuple(re.search(rf"{key}: '([^']+)'", body).group(1) for key in ("building", "tree", "open", "grass")) for body in themes.values()]
        self.assertEqual(len(looks), len(set(looks)))

    def test_teaching_model_opens_only_where_the_effect_hits(self):
        actor, rig = _read("rigs", "Actor3D.tsx"), _read("rigs", "RigAnatomy.tsx")
        effects = set(re.findall(r"\['(\w+)', '#", re.search(r"SCAN_FX.*?= \[(.*?)\];", actor).group(1)))
        self.assertEqual(effects, {"heat_target", "particles_bounce", "beam_pierce", "glowing_handprints"})
        self.assertIn("scan={didactic ? scanOf(", actor)
        self.assertIn("const limb = full ? open : 0;", rig)
        self.assertIn("depthWrite={false}", rig)
        moods = re.search(r"STUDIO_MOODS[^=]*= \{(.*?)\n\};", _read("worlds", "WorldStudioAnatomy3D.tsx"), re.S).group(1)
        self.assertEqual(set(re.findall(r"^  (\w+):", moods, re.M)), set(sc.STAGE_WORLDS))

    def test_hologram_is_real_3d_and_keeps_family_and_engine(self):
        style = sr.get_style("hologram_hud")
        self.assertEqual((style["family"], style["engine"], style["variant"], style["stage"], style["pilot"]), ("data_maps_hud", "data", "holo", "stage3d", True))
        source = _source("styles", "engines", "Hologram3D.tsx")
        self.assertIn('frameloop="never"', source)
        self.assertRegex(source, r"<DrawOnce />\s*</ThreeCanvas>")
        self.assertNotRegex(source, r"Math\.random|Date\.now|useFrame|useState|useEffect\b")
        self.assertIn("typeof style.stage === 'string' ? style.stage : 'stage2d'", _source("compositions", "UniversalStyleVideo.tsx"))

    def test_no_game_interface_is_drawn(self):
        for path in glob.glob(os.path.join(STAGE3D, "**", "*.ts*"), recursive=True):
            with open(path, encoding="utf-8") as handle:
                self.assertNotRegex(handle.read().lower(), r"healthbar|health_bar|minimap|minimapa|shieldbar|barra de vida|hotbar|crosshair", path)

    def test_each_frame_is_drawn_once(self):
        for source in (_read("Stage3D.tsx"), _source("styles", "engines", "WebGL.tsx")):
            self.assertIn('frameloop="never"', source)
            self.assertRegex(source, r"<DrawOnce />\s*</ThreeCanvas>")

    def test_every_world_and_effect_is_built(self):
        for name in ("WorldStreet3D.tsx", "WorldVoxel3D.tsx"):
            moods = re.search(r"_MOODS[^=]*= \{(.*?)\n\};", _read("worlds", name), re.S).group(1)
            self.assertEqual(set(re.findall(r"^  (\w+):", moods, re.M)), set(sc.STAGE_WORLDS), name)
        with open(os.path.join(SRC, "styles", "stage", "timeline.ts"), encoding="utf-8") as handle:
            drawn = _read("Effects3D.tsx") + _read("rigs", "Actor3D.tsx") + handle.read()
        for effect in set(sc.STAGE_FX) - {"stopwatch", "geiger_dial", "bar_graph", "alert_banner"}:
            self.assertIn(f"'{effect}'", drawn)

    def test_themed_worlds_light_every_stage_world(self):
        moods = re.search(r"function moodsFor.*?return \{\n(.*?)\n  \};", _read("worlds", "themes.ts"), re.S).group(1)
        self.assertEqual(set(re.findall(r"^    (\w+):", moods, re.M)), set(sc.STAGE_WORLDS))
        scan = re.search(r"\[([^\]]*)\]\.map\(\(world\)", _themes()["scan"]).group(1)
        self.assertEqual(set(re.findall(r"'(\w+)'", scan)), set(sc.STAGE_WORLDS))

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


class GlbModelTests(unittest.TestCase):
    def test_skinned_models_are_cloned_with_their_own_skeleton(self):
        source = _source("components", "GlbModel3D.tsx")
        self.assertIn("three/examples/jsm/utils/SkeletonUtils.js", source)
        self.assertNotIn(".clone(true)", source)
        self.assertIn("clip?: string | number;", source)
        self.assertIn("pickClip(loadedGltf.animations, clip)", source)

    def test_the_frame_is_released_only_after_drawing_the_model(self):
        source = _source("components", "GlbModel3D.tsx")
        self.assertRegex(source, r"advance\(0\);\s*continueRender\(")

    @unittest.skipUnless(shutil.which("node") and os.path.isdir(os.path.join(STUDIO, "node_modules", "three")), "requer node e remotion_studio/node_modules")
    def test_clip_choice_and_independent_skeletons(self):
        script = """
        const fs = require('fs'); const ts = require('typescript');
        const js = ts.transpileModule(fs.readFileSync('src/components/glbClips.ts', 'utf8'), { compilerOptions: { module: 'commonjs' } }).outputText;
        const m = { exports: {} }; new Function('module', 'exports', js)(m, m.exports);
        const clips = ['Idle', 'Run_Fast', 'Run'].map((name) => ({ name }));
        const pick = (w) => m.exports.pickClip(clips, w).name;
        (async () => {
          const THREE = await import('three');
          const { clone } = await import('three/examples/jsm/utils/SkeletonUtils.js');
          const bone = new THREE.Bone(); const mesh = new THREE.SkinnedMesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial());
          mesh.add(bone); mesh.bind(new THREE.Skeleton([bone])); const scene = new THREE.Group(); scene.add(mesh);
          const copy = clone(scene).children[0];
          console.log(JSON.stringify({
            picks: [pick(), pick(1), pick('run'), pick('FAST'), pick('nada'), pick(9), pick(-1), pick('')],
            empty: [m.exports.pickClip([], 'x'), m.exports.pickClip(undefined)],
            own: copy.skeleton.bones[0] === copy.children[0] && copy.skeleton.bones[0] !== bone,
          }));
        })();
        """
        done = subprocess.run(["node", "-e", script], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result["picks"], ["Idle", "Run_Fast", "Run", "Run_Fast", "Idle", "Idle", "Idle", "Idle"])
        self.assertEqual(result["empty"], [None, None])
        self.assertTrue(result["own"])


if __name__ == "__main__":
    unittest.main()
