"""Itens que o estúdio não tem: ícones do Iconify, modelos do Polyfork e objetos com lugar no palco."""

import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import asset_resolver as ar
from core.video_factory import icon_resolver as ir
from core.video_factory import prop_names as pn
from core.video_factory import stage_contract as sc
from core.video_factory import style_registry as sr
from core.video_factory.style_vocabulary import ICONS

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "remotion_studio" / "src"


def read(*parts):
    return (SRC.joinpath(*parts)).read_text(encoding="utf-8")


def glb(low, high, translation=(0, 0, 0)):
    doc = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"children": [1], "translation": list(translation)}, {"mesh": 0, "scale": [2, 1, 1]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}], "accessors": [{"min": low, "max": high}],
    }
    body = json.dumps(doc).encode()
    body += b" " * (-len(body) % 4)
    return b"glTF" + struct.pack("<II", 2, 20 + len(body)) + struct.pack("<I", len(body)) + b"JSON" + body


class IconTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for prefix, icons in {
            "lucide": {"flashlight": {"body": '<path d="M12 13v1m5-12a1 1 0 01.6 1.8z"/>'}},
            "tabler": {"door": {"body": '<rect x="2" y="2" width="8" height="20" rx="2"/><circle cx="12" cy="12" r="2"/>'}},
            "mdi": {"grave-stone": {"body": "<path d='M0 0h24v24H0z'/>"}, "torto": {"body": '<g transform="scale(2)"><path d="M0 0h1"/></g>'}},
        }.items():
            Path(self.folder.name, f"{prefix}.json").write_text(json.dumps({"icons": icons, "width": 24, "height": 24}), encoding="utf-8")
        patch = mock.patch.dict(os.environ, {"VF_ICONIFY_DIR": self.folder.name})
        patch.start()
        self.addCleanup(patch.stop)
        ir.resolve_icon.cache_clear()
        self.addCleanup(ir.resolve_icon.cache_clear)

    def test_paths_are_moved_to_the_studio_grid(self):
        # Marcas do arco coladas ao número (`0 01.6`) e relativos preservados.
        self.assertEqual(ir.resolve_icon("lanterna"), "M50,53.67 v3.67 m18.33,-44 a3.67,3.67,0,0,1,2.2,6.6 z")
        self.assertEqual(ir.scale_path("m1 1 2 2", 2, 10, 20), "M12,22 l4,4")
        door = ir.resolve_icon("porta")
        self.assertTrue(door.startswith("M20.67,13.33 h14.67") and door.count("Z") == 2, door)

    def test_unknown_or_unusable_icons_stay_out(self):
        self.assertEqual([ir.resolve_icon(n) for n in ("bazuca", "torto", "phone", "")], [""] * 4)
        self.assertEqual(ir.icon_paths(["idea", "lanterna", "xpto"]).keys(), {"lanterna"})

    def test_render_only_server_uses_what_the_script_already_carries(self):
        saved = {"dragao": "M1,1 L2,2", "mau": "<script>"}
        self.assertEqual(ir.icon_paths(["dragao", "mau", "outro"], saved), {"dragao": "M1,1 L2,2"})

    def test_scene_gets_the_drawing_and_keeps_the_fixed_vocabulary(self):
        visual = sr.normalize_visual_elements({"narration": "x", "visual_elements": {"icon": "lanterna"}})
        self.assertEqual((visual["icon"], list(visual["icon_paths"])), ("flashlight", ["flashlight"]))
        self.assertNotIn("icon_paths", sr.normalize_visual_elements({"narration": "x", "visual_elements": {"icon": "brain"}}))
        source = read("styles", "primitives", "icons.ts")
        for name in ICONS:
            self.assertIn(f"  {name}: '", source)
        self.assertIn("addIcons(scene.visual_elements?.icon_paths)", read("compositions", "UniversalStyleVideo.tsx"))


@unittest.skipUnless(ir.icon_set_file("lucide").is_file(), "requer os pacotes @iconify-json instalados")
class InstalledIconTests(unittest.TestCase):
    def test_story_objects_exist_in_the_real_collection(self):
        for name in ("orelhão", "fita vhs", "lanterna", "mala", "porta", "guarda-chuva", "lápide"):
            self.assertRegex(ir.resolve_icon(name), r"^M[\d.]+,", name)


class PolyforkTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patch = mock.patch.dict(os.environ, {"VF_PROPS_CACHE_DIR": self.folder.name, "VF_ASSETS_OFFLINE": ""})
        patch.start()
        self.addCleanup(patch.stop)
        ar._failed.clear()

    def test_the_local_catalog_finds_objects_and_refuses_lookalikes(self):
        self.assertTrue(ar.find_asset("payphone")["id"].startswith("payphone-stand"))
        self.assertTrue(ar.find_asset("suitcase")["id"].startswith("suitcase-"))
        # Só existe um menino com lanterna: isso não é uma lanterna.
        for kind in ("flashlight", "vhs_tape", "door", "xpto"):
            self.assertIsNone(ar.find_asset(kind), kind)

    def test_embedded_catalog_covers_a_missing_file(self):
        with mock.patch.dict(os.environ, {"VF_POLYFORK_CATALOG": os.path.join(self.folder.name, "nada.json")}):
            self.assertEqual(ar.find_asset("payphone")["id"], "payphone-stand-f97728")

    def test_model_is_downloaded_once_and_measured(self):
        with mock.patch.object(ar, "_get", return_value=glb([-0.5, 0, -0.1], [0.5, 2, 0.1])) as get:
            first, second = ar.fetch_prop("payphone"), ar.fetch_prop("payphone")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(first, second)
        self.assertEqual(first, {"glb": "assets/props_cache/payphone-stand-f97728.glb", "size": [2.0, 2.0, 0.2]})

    def test_failure_is_tried_once_and_leaves_the_procedural_drawing(self):
        scene = {"visual_elements": {"stage": {"props": [{"id": "p", "kind": "payphone", "x": "right"}, {"id": "f", "kind": "vhs_tape", "x": "left"}]}}}
        with mock.patch.object(ar, "_get", side_effect=ar.AssetError("fora do ar")) as get:
            self.assertEqual(ar.prepare_props([scene, {}, scene]), ["payphone", "vhs_tape"])
        self.assertEqual(get.call_count, 1)
        self.assertNotIn("glb", scene["visual_elements"]["stage"]["props"][0])
        with mock.patch.object(ar, "_get", return_value=b"<html>") as get:
            ar._failed.clear()
            self.assertIsNone(ar.fetch_prop("payphone"))
        self.assertEqual(os.listdir(self.folder.name), [])

    def test_offline_never_touches_the_network(self):
        with mock.patch.dict(os.environ, {"VF_ASSETS_OFFLINE": "1"}), mock.patch.object(ar, "_get") as get:
            self.assertIsNone(ar.fetch_prop("payphone"))
        get.assert_not_called()


class AnchoredPropTests(unittest.TestCase):
    def stage(self, **raw):
        self.losses = []
        return sc.normalize_stage({"world": "nocturnal_alley", "actors": [{"id": "vigia", "start_at": "right"}], **raw}, "fala", self.losses)

    def test_simple_list_and_anchored_objects(self):
        stage = self.stage(props=["orelhão", {"id": "mala_velha", "kind": "mala", "x": 0.2, "z": -9}, "blorgh"])
        self.assertEqual(stage["props"], [
            {"id": "orelhao", "kind": "payphone", "x": "left"}, {"id": "mala_velha", "kind": "suitcase", "x": 0.2, "z": sc.PROP_DEPTH[0]},
            # Objeto inédito não some aqui: quem decide é o resolver.
            {"id": "blorgh", "kind": "blorgh", "x": "center_right"},
        ])
        self.assertEqual(self.losses, [])
        self.assertNotIn("props", self.stage())

    def test_object_never_covers_who_starts_there(self):
        stage = self.stage(props=[{"kind": "payphone", "x": "right"}, {"kind": "tv", "x": "left"}])
        self.assertEqual([p["x"] for p in stage["props"]], ["left", "center_right"])

    def test_actions_find_the_object_by_any_name(self):
        for raw in ({"target_prop": "telefone público"}, {"target": "payphone"}, {"to": "orelhao"}):
            stage = self.stage(props=["orelhão"], actions=[{"actor": "vigia", "do": "walk_to", **raw}])
            self.assertEqual(stage["actions"], [{"actor": "vigia", "do": "walk_to", "target_prop": "orelhao"}], raw)
        stage = self.stage(actions=[{"actor": "vigia", "do": "point", "target_prop": "nave"}])
        self.assertNotIn("target_prop", stage["actions"][0])
        self.assertEqual(self.losses, ["objeto que não está na cena: nave"])

    def test_object_cast_as_actor_becomes_scenery(self):
        stage = self.stage(actors=[{"id": "vigia"}, {"id": "orelhao"}], actions=[{"actor": "vigia", "do": "walk_to", "target": "orelhao"}])
        self.assertEqual(([a["id"] for a in stage["actors"]], stage["props"][0]["kind"], stage["actions"][0]["target_prop"]), (["vigia"], "payphone", "orelhao"))

    def test_model_reference_only_from_the_local_cache(self):
        good = {"kind": "payphone", "glb": "assets/props_cache/a-1.glb", "size": [1, 2, 1]}
        self.assertEqual(self.stage(props=[good])["props"][0]["glb"], good["glb"])
        for bad in ("http://x/y.glb", "assets/props_cache/../../x.glb"):
            self.assertNotIn("glb", self.stage(props=[{**good, "glb": bad}])["props"][0])

    def test_studio_draws_every_known_object(self):
        shapes = re.search(r"PROP_SHAPES[^=]*= \{\n(.*?)\n\};", read("styles", "stage", "props.ts"), re.S).group(1)
        self.assertEqual(tuple(re.findall(r"^  (\w+):", shapes, re.M)), pn.PROP_KINDS)
        for path in (("stage3d", "props", "ProceduralProp3D.tsx"), ("stage2d", "AnimatedProp2D.tsx")):
            source = read("styles", *path)
            for kind in set(pn.PROP_KINDS) - {"crate", "door"}:
                self.assertRegex(source, rf"\n  {kind}: ", f"{kind} em {path}")
        self.assertIn("door: ({", read("styles", "stage3d", "props", "ProceduralProp3D.tsx"))
        self.assertIn("<StageProps2D", read("styles", "stage2d", "Stage2DEngine.tsx"))
        for z in re.findall(r" z: (-?[\d.]+)", shapes):
            self.assertTrue(sc.PROP_DEPTH[0] <= float(z) <= sc.PROP_DEPTH[1])

    @unittest.skipUnless(shutil.which("node") and (ROOT / "remotion_studio" / "node_modules" / "typescript").is_dir(), "requer node e remotion_studio/node_modules")
    def test_actor_stops_beside_the_object_and_faces_it(self):
        script = """
        const m = require('./tests_support/stage_loader.cjs')('styles/stage/timeline.ts');
        const geo = { x: 100, w: 880, ground: 1200, actorH: 640, screen: 1080 };
        const out = [];
        for (const x of ['left', 'center', 'right', 0.94]) for (const from of ['left', 'right', 'off_left']) {
          const spec = { world: 'street', actors: [{ id: 'a', start_at: from }], actions: [{ actor: 'a', do: 'walk_to', target_prop: 'p', at: 0 }], camera: [], fx: [], props: [{ id: 'p', kind: 'payphone', x }] };
          const plan = m.resolveStage(spec, geo, [], 9, 30, 0);
          const st = m.actorAt(plan.actors, plan.actors[0], 8);
          out.push({ x, from, gap: Math.abs(st.x - plan.props[0].x), faces: Math.sign(st.dir) === Math.sign(plan.props[0].x - st.x), inside: st.x > 100 && st.x < 980, half: plan.props[0].shape.w * 640 / 1.8 / 2 });
        }
        console.log(JSON.stringify(out));
        """
        done = subprocess.run(["node", "-e", script], cwd=ROOT / "remotion_studio", capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        for case in json.loads(done.stdout):
            self.assertTrue(case["faces"] and case["inside"] and case["gap"] >= case["half"], case)


if __name__ == "__main__":
    unittest.main()
