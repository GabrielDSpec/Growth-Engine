"""Cenário e objetos em geometria no palco 3D: contrato `set_3d`, roteamento, peças `.glb` e objetos em volume."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import asset_resolver as ar
from core.video_factory import backdrop_generator as bg
from core.video_factory import grounding, pipeline, storage
from core.video_factory import stage_contract as sc
from core.video_factory import style_registry as sr

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
STYLES = STUDIO / "src" / "styles"
READY = bool(shutil.which("node")) and (STUDIO / "node_modules" / "esbuild").is_dir()


def _source(path):
    return (STYLES / path).read_text(encoding="utf-8")


def _stage(**extra):
    return sc.normalize_stage({"world": "dark_reveal", "actors": [{"id": "ana"}], **extra}, "fala curta")


def _story(*narrations, mode="historia", world="dark_reveal"):
    return {
        "title": "Mistério", "blueprint": {"mode": mode},
        "scenes": [{"id": f"cena_{i + 1}", "narration": n, "visual_elements": {"stage": {
            "world": world, "actors": [{"id": "ana"}], "backdrop": {"image": "assets/worlds_cache/a.jpg"}}}} for i, n in enumerate(narrations)],
    }


def _stages(script):
    return [s["visual_elements"]["stage"] for s in script["scenes"]]


class ContractTests(unittest.TestCase):
    def test_valid_set_survives_and_junk_is_dropped(self):
        out = _stage(set_3d={"biome": "forest", "time": "meio", "ground_color": "#112233", "water_color": "azul", "pieces": [
            {"id": "a", "kind": "rock", "x": 1, "z": -3, "scale": 99, "glb": "../x.glb"},
            {"kind": "rock", "x": 0, "z": 0}, {"kind": "dragon", "x": 0, "z": -9}, {"kind": "rock", "x": -5, "z": 0},
            {"kind": "pine_tree", "x": 0, "z": -4, "glb": "assets/props_cache/pine-tree-1.glb"},
        ]})["set_3d"]
        self.assertEqual((out["biome"], out["time"], out["ground_color"]), ("forest", "night", "#112233"))
        self.assertNotIn("water_color", out)
        self.assertEqual([(p["kind"], p["x"]) for p in out["pieces"]], [("rock", 1), ("rock", -5), ("pine_tree", 0)])
        self.assertEqual(out["pieces"][0]["scale"], 4)
        self.assertNotIn("glb", out["pieces"][0])
        self.assertIn("glb", out["pieces"][2])
        self.assertNotIn("set_3d", _stage(set_3d={"biome": "lua"}))

    def test_pieces_are_capped(self):
        pieces = [{"kind": "rock", "x": 0, "z": -5}] * 20
        self.assertEqual(len(_stage(set_3d={"biome": "cave", "pieces": pieces})["set_3d"]["pieces"]), sc.MAX_SET_PIECES)

    def test_typescript_mirrors_the_python_lists(self):
        text = _source("stage/contract.ts")
        for name, values in (("SET_BIOMES", sc.SET_BIOMES), ("SET_TIMES", sc.SET_TIMES), ("SET_PIECE_KINDS", sc.SET_PIECE_KINDS), ("SET_COLOR_KEYS", sc.SET_COLOR_KEYS)):
            listed = re.search(rf"{name} = \[(.*?)\]", text, re.S).group(1)
            self.assertEqual(tuple(re.findall(r"'(\w+)'", listed)), values, name)
        for name, value in (("MAX_SET_PIECES", sc.MAX_SET_PIECES), ("SET_CORRIDOR_Z", sc.SET_CORRIDOR_Z), ("SET_FLANK_X", sc.SET_FLANK_X)):
            self.assertIn(f"{name} = {value};", text)
        types = (STUDIO / "src" / "types.ts").read_text(encoding="utf-8")
        for key in (*sc.SET_COLOR_KEYS, "biome", "time", "pieces", "rot_y", "glb"):
            self.assertRegex(types, rf"\b{key}\??:")

    def test_composer_builds_every_biome_and_piece(self):
        text = _source("stage3d/CustomSet3D.tsx")
        scenes = re.search(r"const SCENES[^=]*= \{(.*?)\n\};", text, re.S).group(1)
        self.assertEqual(set(re.findall(r"(\w+): \w+", scenes)), set(sc.SET_BIOMES))
        heights = re.search(r"const PIECE_HEIGHTS[^=]*= \{(.*?)\n\};", text, re.S).group(1)
        self.assertEqual(set(re.findall(r"(\w+): [\d.]+", heights)), set(sc.SET_PIECE_KINDS))


class RoutingTests(unittest.TestCase):
    def test_each_place_becomes_a_biome_with_valid_pieces(self):
        cases = {
            "O farol da ilha nunca apaga.": "coast_lighthouse", "Ele caminhou pela praia.": "coast_lighthouse",
            "Na floresta, algo se mexeu.": "forest", "O navio sumiu no mar.": "ocean_boat", "A montanha estalou.": "mountain",
            "No deserto, só dunas.": "desert", "A caverna engoliu a luz.": "cave", "O hospital estava vazio.": "hospital", "O trem não parou.": "train",
        }
        for narration, biome in cases.items():
            script = _story(narration)
            grounding.prepare_sets_3d(script)
            stage = _stages(script)[0]
            self.assertNotIn("backdrop", stage, narration)
            self.assertEqual(stage["set_3d"]["biome"], biome, narration)
            normalized = sc.normalize_stage(stage, narration)["set_3d"]
            self.assertEqual(len(normalized["pieces"]), len(stage["set_3d"]["pieces"]), biome)

    def test_indoor_scenes_and_lessons_keep_their_room(self):
        script = _story("O farol da ilha nunca apaga.", "Dentro da casa, a porta rangeu.", world="room")
        self.assertEqual([u["scene"] for u in grounding.prepare_sets_3d(script)], ["cena_1"])
        self.assertEqual([("set_3d" in s, "backdrop" in s) for s in _stages(script)], [(True, False), (False, False)])
        lesson = _story("O farol da ilha nunca apaga.", mode="educativo")
        self.assertEqual(grounding.prepare_sets_3d(lesson), [])
        self.assertNotIn("set_3d", _stages(lesson)[0])

    def test_time_of_day_comes_from_the_story(self):
        for narration, time in (("A noite cai no farol.", "night"), ("Pela manhã, o farol.", "day"), ("No entardecer, o farol.", "dusk")):
            self.assertEqual(grounding.set_3d_for("coast_lighthouse", narration)["time"], time, narration)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"VF_RENDER_DIR": os.path.join(self.tmp.name, "render"), "VF_ASSETS_OFFLINE": "1", "VF_PROPS_CACHE_DIR": self.tmp.name, "GEMINI_API_KEY": "chave-de-teste"})
        env.start()
        self.addCleanup(env.stop)
        patch = mock.patch.object(bg, "PUBLIC_DIR", self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)

    def _render(self, style):
        channel = storage.create_channel(nome=f"Canal Set {style}", formato="9:16")
        self.addCleanup(storage.delete_channel, channel)
        audio = os.path.join(self.tmp.name, "a.wav")
        Path(audio).write_bytes(b"x")
        tts = {"total_duration_sec": 4.0, "audio_path": audio, "scene_hashes": [], "captions": [], "scenes_timing": [{"start_sec": 0.0, "duration_sec": 4.0}]}
        manual = {"title": "Farol", "blueprint": {"mode": "historia"}, "scenes": [{"id": "a", "narration": "O farol da ilha nunca apaga.", "headline": "Farol", "visual_elements": {"stage": {
            "world": "dark_reveal", "actors": [{"id": "joao"}]}}}]}
        rendered = {}

        def fake_render(**kwargs):
            rendered.update(kwargs)
            raise ValueError("fim do teste")

        with mock.patch.object(pipeline, "synthesize_script_audio", return_value=tts), mock.patch.object(
            pipeline, "mix_and_normalize_audio", return_value={"audio_path": audio, "duration_sec": 4.0, "bgm_used": "", "normalized_lufs": -14}
        ), mock.patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render), mock.patch.object(
            bg, "_gemini", side_effect=RuntimeError("sem cota")
        ) as gemini, mock.patch.object(bg, "generate_backdrop", wraps=bg.generate_backdrop) as painted:
            job = pipeline.start_video_production(
                channel, "Farol", template_type=sr.UNIVERSAL_TEMPLATE_ID, style_id=style, roteiro_manual=manual, sync=True, auto_resume=False)
        self.addCleanup(storage.delete_video_job, job)
        self.assertIn("script", rendered, storage.get_video_job(job)["erro"])
        return rendered["script"]["scenes"][0]["visual_elements"]["stage"], gemini, painted

    def test_3d_styles_get_geometry_and_never_call_an_image_generator(self):
        for style in ("minecraft", "ps1", "stylized_3d"):
            stage, gemini, painted = self._render(style)
            self.assertEqual(stage["set_3d"]["biome"], "coast_lighthouse", style)
            self.assertNotIn("backdrop", stage, style)
            gemini.assert_not_called()
            painted.assert_not_called()

    def test_2d_styles_keep_the_painted_backdrop(self):
        stage, _, painted = self._render("stick_figure")
        self.assertNotIn("set_3d", stage)
        self.assertTrue(bg.backdrop_exists(stage["backdrop"]["image"]))
        painted.assert_called()


class SetPieceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"VF_ASSETS_OFFLINE": "1", "VF_PROPS_CACHE_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def _scenes(self, *kinds):
        return [{"visual_elements": {"stage": {"set_3d": {"biome": "forest", "pieces": [{"id": k, "kind": k, "x": 0, "z": -5, "glb": "velho"} for k in kinds]}}}}]

    def test_offline_without_cache_falls_back_to_code(self):
        scenes = self._scenes("rock", "pine_tree", "lighthouse")
        self.assertEqual(ar.prepare_set_pieces(scenes), ["rock", "pine_tree", "lighthouse"])
        self.assertFalse(any("glb" in p for p in scenes[0]["visual_elements"]["stage"]["set_3d"]["pieces"]))

    def test_cached_model_is_used_without_network(self):
        scenes = self._scenes("rock")
        with mock.patch.object(ar, "fetch_prop", return_value={"glb": "assets/props_cache/small-rock-1.glb", "size": [1, 1, 1]}):
            self.assertEqual(ar.prepare_set_pieces(scenes), [])
        self.assertEqual(scenes[0]["visual_elements"]["stage"]["set_3d"]["pieces"][0]["glb"], "assets/props_cache/small-rock-1.glb")


SCRIPT = """
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { LookContext } from './src/styles/stage3d/kit';
import { iconSolid, IconMesh3D } from './src/styles/stage3d/props/IconMesh3D';
import { ITEM_SHAPES, ProceduralProp3D } from './src/styles/stage3d/props/ProceduralProp3D';

// O leitor de SVG só precisa do elemento raiz e do caminho.
(globalThis as any).DOMParser = class {
  parseFromString(text: string) {
    const node = (nodeName: string, attrs: Record<string, string>, childNodes: any[]) => ({
      nodeType: 1, nodeName, childNodes, getAttribute: (k: string) => attrs[k] ?? null, hasAttribute: (k: string) => k in attrs,
    });
    return { documentElement: node('svg', {}, [node('path', { d: /d="([^"]*)"/.exec(text)![1] }, [])]) };
  }
};

const draw = (el: React.ReactElement) => renderToStaticMarkup(<LookContext.Provider value={{ kind: 'hero', finish: 'stylized' }}>{el}</LookContext.Provider>);
const count = (html: string, tag: string) => html.split('<' + tag).length - 1;
const out: any = {};
const shape = { w: 0.68, h: 0.68, d: 0.68, z: -0.6 };
for (const kind of [...Object.keys(ITEM_SHAPES), 'crate', 'umbrella', 'skull']) {
  const html = draw(<ProceduralProp3D kind={kind} shape={ITEM_SHAPES[kind] || shape} sec={1} />);
  out[kind] = { mesh: count(html, 'mesh'), plane: count(html.toLowerCase(), 'planegeometry') };
}
const solid = iconSolid('M10,10 L90,10 L90,90 Z M50,30 A10,10 0 1 0 51,30', true)!;
const depth = (g: any) => { g.computeBoundingBox(); return g.boundingBox.max.z - g.boundingBox.min.z; };
out.solid = { relief: depth(solid.relief), body: depth(solid.body), triangles: solid.relief.attributes.position.count / 3, cached: solid === iconSolid('M10,10 L90,10 L90,90 Z M50,30 A10,10 0 1 0 51,30', true) };
out.icon = count(draw(<IconMesh3D kind="skull" w={1} h={1} />), 'mesh');
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(READY, "precisa de Node e das dependências do estúdio")
class TrueVolumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = (
            "require('esbuild').buildSync({stdin:{contents:require('fs').readFileSync(0,'utf8'),resolveDir:process.cwd(),loader:'tsx'},"
            "bundle:true,platform:'node',write:false,logLevel:'error',jsx:'automatic'}).outputFiles.forEach(f=>process.stdout.write(f.text))"
        )
        code = subprocess.run(["node", "-e", build], input=SCRIPT, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", check=True).stdout
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "volume.cjs"
            file.write_text(code, encoding="utf-8")
            done = subprocess.run(["node", str(file)], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        cls.out = json.loads(done.stdout.strip().splitlines()[-1])

    def test_narrative_objects_are_built_from_solids(self):
        for kind in ("key", "control_panel", "lantern", "candle", "diary", "book", "bottle", "boat", "knife", "crate", "umbrella", "skull"):
            with self.subTest(kind=kind):
                self.assertGreaterEqual(self.out[kind]["mesh"], 1)
                self.assertEqual(self.out[kind]["plane"], 0)
        self.assertGreaterEqual(self.out["key"]["mesh"], 6)

    def test_icons_are_extruded_with_depth_and_reused(self):
        self.assertGreater(self.out["solid"]["relief"], 0.1)
        self.assertGreater(self.out["solid"]["body"], 0.04)
        self.assertGreater(self.out["solid"]["triangles"], 40)
        self.assertTrue(self.out["solid"]["cached"])
        self.assertGreaterEqual(self.out["icon"], 1)


if __name__ == "__main__":
    unittest.main()
