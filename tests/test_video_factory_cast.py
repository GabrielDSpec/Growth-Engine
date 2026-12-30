"""Elenco persistente: ficha de aparência, `cast.json`, modelos `.glb` e formas de rosto."""

import json
import os
import struct
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from core.video_factory import appearance, cast_manager, character_generator
from core.video_factory.asset_resolver import glb_document
from core.video_factory.stage_contract import normalize_stage

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"


def node(code: str):
    loader = "const load = require('./tests_support/stage_loader.cjs');"
    done = subprocess.run(["node", "-e", loader + code], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def tiny_glb(texture: int = 0, required=()) -> bytes:
    """Triângulo de 2 m de altura, com uma textura quadrada opcional."""
    points = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0]], np.float32).tobytes()
    doc = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 2, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(points)}],
    }
    binary = points
    if texture:
        image = cv2.imencode(".png", np.random.default_rng(1).integers(0, 255, (texture, texture, 3), np.uint8))[1].tobytes()
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(points), "byteLength": len(image)})
        doc["images"] = [{"bufferView": 1, "mimeType": "image/png"}]
        binary += image
    if required:
        doc["extensionsRequired"] = list(required)
    doc["buffers"] = [{"byteLength": len(binary)}]
    return character_generator._join(doc, binary)


class AppearanceTests(unittest.TestCase):
    def test_ids_match_the_studio(self):
        lists = node("const a = load('styles/stage/appearance.ts'); console.log(JSON.stringify({build: a.BUILDS, hair_style: a.HAIR_STYLES, facial_hair: a.FACIAL_HAIR, eye_style: a.EYE_STYLES, glasses: a.GLASSES, hat: a.HATS, top: a.TOPS, bottom: a.BOTTOMS}));")
        self.assertEqual({k: tuple(v) for k, v in lists.items()}, appearance.OPTIONS)

    def test_names_in_portuguese_and_english_become_ids_and_colors(self):
        look = appearance.normalize_appearance({
            "skin_tone": "Negra", "height_scale": 9, "build": "gordo", "hair_style": "Cacheado", "hair_color": "dark brown", "facial_hair": "bigode", "eye_color": "#abcdef",
            "glasses": "óculos escuros", "hat": "boné", "top": "moletom", "top_color": "azul marinho", "bottom": "saia", "shoes_color": "cor de burro", "inventado": 1,
        })
        self.assertEqual(look, {
            "skin_tone": "#6E4229", "height_scale": 1.25, "build": "heavy", "hair_style": "curly", "hair_color": "#3A2517", "facial_hair": "mustache", "eye_color": "#ABCDEF",
            "glasses": "sunglasses", "hat": "cap", "top": "hoodie", "top_color": "#26355E", "bottom": "skirt",
        })
        self.assertEqual(appearance.normalize_appearance(look), look)
        self.assertEqual(appearance.normalize_appearance("alto"), {})

    def test_stage_keeps_the_sheet_and_only_cast_models(self):
        stage = normalize_stage({"world": "room", "actors": [
            {"id": "ana", "appearance": {"hair_style": "coque"}, "model_glb": "assets/cast/padrao/ana.glb", "clip_map": {"walk_to": "Walk", "voar": "Fly"}},
            {"id": "beto", "appearance": {"hair_style": "verde"}, "model_glb": "../../segredo.glb"},
        ], "actions": []})
        self.assertEqual(stage["actors"][0]["appearance"], {"hair_style": "bun"})
        self.assertEqual(stage["actors"][0]["clip_map"], {"walk_to": "Walk"})
        self.assertNotIn("appearance", stage["actors"][1])
        self.assertNotIn("model_glb", stage["actors"][1])

    def test_dress_changes_only_what_the_sheet_says(self):
        out = node("""
            const { dress, heightOf, fabrics, beardAt } = load('styles/stage/appearance.ts');
            const base = { skin: '#111111', shirt: '#222222', pants: '#333333', hair: '#444444' };
            const plain = dress({ id: 'a', shirt_color: '#ABCDEF' }, base);
            const tank = dress({ id: 'a', shirt_color: '#ABCDEF', appearance: { top: 'tank', bottom: 'shorts', build: 'heavy', top_color: '#00FF00' } }, base);
            const cut = (o) => fabrics({ ...o, top: o.shirt });
            console.log(JSON.stringify({ plain, height: heightOf({ id: 'a', scale: 0.5, appearance: { height_scale: 1.2 } }), tank, plainCut: cut(plain), tankCut: cut(tank),
              beard: [beardAt(undefined, 0, 0.8, 0.5), beardAt('full_beard', 0, 0.8, 0.5), beardAt('stubble', 0, 0.8, 0.5), beardAt('mustache', 0, 0.8, 0.5), beardAt('full_beard', 0, 0.5, 0.5)] }));""")
        self.assertEqual(out["plain"], {"skin": "#111111", "shirt": "#ABCDEF", "pants": "#333333", "hair": "#444444"})
        self.assertEqual(out["height"], 0.6)
        self.assertEqual(out["tank"]["shirt"], "#00FF00")
        self.assertGreater(out["tank"]["wear"]["girth"], 1.1)
        self.assertEqual((out["plainCut"]["upper"], out["plainCut"]["fore"]), ("#ABCDEF", "#111111"))
        self.assertEqual((out["tankCut"]["upper"], out["tankCut"]["shin"]), ("#111111", "#111111"))
        # Queixo coberto pela barba cheia, sombreado na rala e livre no bigode; a boca nunca some.
        self.assertEqual(out["beard"], [0, 1, 0.38, 0, 0])

    def test_every_body_wears_the_sheet(self):
        rigs = STUDIO / "src" / "styles" / "stage3d" / "rigs"
        for name in ("LowPoly", "Voxel", "Toy", "Slim", "Facet", "Hero", "Anatomy"):
            source = (rigs / f"Rig{name}.tsx").read_text(encoding="utf-8")
            for part in ("<HeadParts3D", "<TorsoParts3D", "fabrics(", "<Physique wear={wear}>"):
                self.assertIn(part, source, name)
        parts = (rigs / "CharacterParts3D.tsx").read_text(encoding="utf-8") + (STUDIO / "src/styles/stage2d/Wardrobe2D.tsx").read_text(encoding="utf-8")
        for option in ("buzz", "curly", "bun", "ponytail", "medium", "long", "fedora", "beanie", "cap", "sunglasses", "hoodie", "jacket", "suit", "shirt", "tank", "skirt"):
            self.assertGreaterEqual(parts.count(f"'{option}'"), 2, option)


class CastFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"VF_CAST_DIR": folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_save_reload_and_delete(self):
        saved = cast_manager.save_actor("Canal Ção", {"name": "Dona Célia", "appearance": {"hair_color": "branco"}, "voice_id": "voz/../1", "scale": 9})
        self.assertEqual(saved, {"actor_id": "dona_celia", "name": "Dona Célia", "appearance": {"hair_color": "#E9E9EC"}, "scale": 1.5, "voice_id": "voz..1"})
        self.assertEqual(cast_manager.load_cast("canal ção"), [saved])
        character_generator.import_model("Canal Ção", "dona_celia", tiny_glb())
        model = self.folder / "canal-cao" / "dona-celia.glb"
        self.assertTrue(model.is_file())
        # Salvar a ficha pela tela não desliga o modelo.
        cast_manager.save_actor("canal-cao", {"actor_id": "dona_celia", "name": "Célia", "appearance": {}})
        self.assertEqual(cast_manager.load_cast("canal-cao")[0]["model_glb"], "assets/cast/canal-cao/dona-celia.glb")
        self.assertTrue(cast_manager.delete_actor("canal-cao", "dona_celia"))
        self.assertFalse(model.exists())
        self.assertFalse(cast_manager.delete_actor("canal-cao", "dona_celia"))

    def test_broken_file_and_nameless_actor(self):
        (self.folder / "x").mkdir()
        (self.folder / "x" / "cast.json").write_text("{", encoding="utf-8")
        self.assertEqual(cast_manager.load_cast("x"), [])
        with self.assertRaises(ValueError):
            cast_manager.save_actor("x", {"appearance": {}})

    def test_cast_dresses_the_script_and_survives_a_missing_model(self):
        cast_manager.save_actor("c", {"actor_id": "vigia", "appearance": {"hat": "cap", "top": "shirt"}, "model_glb": "assets/cast/c/vigia.glb", "clip_map": {"idle": "Parado"}})
        cast_manager.save_actor("padrao", {"actor_id": "moca", "appearance": {"hat": "fedora"}})

        def scenes():
            return [{"visual_elements": {"stage": {"actors": [{"id": "vigia", "appearance": {"hat": "none", "glasses": "round"}}, {"id": "moca"}]}}}, {"visual_elements": {}}, {}]

        script = scenes()
        self.assertEqual(len(cast_manager.apply_cast(script, "c")), 1)
        vigia, moca = script[0]["visual_elements"]["stage"]["actors"]
        self.assertEqual(vigia, {"id": "vigia", "appearance": {"hat": "cap", "glasses": "round", "top": "shirt"}})
        # O elenco de demonstração não invade os outros canais.
        self.assertEqual(moca, {"id": "moca"})
        character_generator.import_model("c", "vigia", tiny_glb())
        script = scenes()
        self.assertEqual(cast_manager.apply_cast(script, "c"), [])
        self.assertEqual(script[0]["visual_elements"]["stage"]["actors"][0]["clip_map"], {"idle": "Parado"})

    def test_import_refuses_what_the_studio_cannot_draw(self):
        for blob in (b"MZ" + b"\0" * 40, tiny_glb(required=["KHR_draco_mesh_compression"])):
            with self.assertRaises(character_generator.CharacterError):
                character_generator.import_model("c", "ana", blob)
        self.assertEqual(cast_manager.load_cast("c"), [])

    def test_textures_shrink_and_geometry_stays(self):
        heavy = tiny_glb(texture=1024)
        light = character_generator.lighten_glb(heavy)
        self.assertLess(len(light), len(heavy) / 3)
        doc, binary = character_generator._split(light)
        view = doc["bufferViews"][1]
        image = cv2.imdecode(np.frombuffer(binary[view["byteOffset"]:view["byteOffset"] + view["byteLength"]], np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (512, 512))
        self.assertEqual(binary[:36], character_generator._split(heavy)[1][:36])

    def test_generation_falls_back_to_the_procedural_body(self):
        cast_manager.save_actor("c", {"actor_id": "ana", "appearance": {"top": "suit"}})
        broken = character_generator.CharacterError("sem ferramenta")
        with mock.patch.object(character_generator, "_with_browser", side_effect=broken), mock.patch.object(character_generator, "_with_blender", side_effect=broken):
            result = character_generator.generate_model("c", "ana")
        self.assertFalse(result["generated"])
        self.assertEqual(result["profile"], cast_manager.find_actor("c", "ana"))
        with mock.patch.object(character_generator, "_with_browser", side_effect=broken), mock.patch.object(character_generator, "_with_blender", return_value=tiny_glb()):
            self.assertTrue(character_generator.generate_model("c", "ana")["generated"])

    def test_recipes_use_the_sheet(self):
        profile = cast_manager.normalize_profile({"name": "Ana", "appearance": {"skin_tone": "negra", "hair_style": "bald", "facial_hair": "stubble", "eye_color": "azul", "top": "suit"}})
        web = character_generator.recipe_for(profile)
        self.assertEqual((web["hair"]["style"], web["beard"], web["eyes"], web["outfit"]), (None, "paint_stubble", "blue", "male_elegantsuit01"))
        blender = character_generator.blender_recipe(profile)
        self.assertNotIn("hair", blender)
        self.assertIn("african", blender["skin"])


class MakerServerTests(unittest.TestCase):
    def test_serves_only_the_editor_and_only_takes_the_requested_avatar(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"VF_AVATAR_MAKER_DIR": folder}):
            (Path(folder) / "web").mkdir()
            (Path(folder) / "web" / "a.txt").write_text("editor", encoding="utf-8")
            (Path(folder) / "segredo.txt").write_text("nada", encoding="utf-8")
            manual, robot = character_generator.MakerServer(0), character_generator.MakerServer(0, {"name": "Ana"})
            try:
                def status(server, path, body=None):
                    try:
                        with urllib.request.urlopen(urllib.request.Request(server.origin + path, data=body), timeout=5) as reply:
                            return reply.status, reply.read()
                    except urllib.error.HTTPError as exc:
                        return exc.code, b""

                self.assertEqual(status(manual, "/web/a.txt"), (200, b"editor"))
                self.assertEqual(status(manual, "/segredo.txt")[0], 404)
                self.assertEqual(status(manual, "/web/../segredo.txt")[0], 404)
                self.assertEqual(status(manual, "/web/%2e%2e/segredo.txt")[0], 404)
                self.assertEqual(status(manual, "/__robot__/avatar", b"x")[0], 404)
                self.assertEqual(json.loads(status(robot, "/__robot__/recipe")[1]), {"name": "Ana"})
                self.assertEqual(status(robot, "/__robot__/avatar", b"glb")[0], 200)
                self.assertTrue(robot.done.wait(2))
                self.assertEqual(robot.result, ("avatar", b"glb"))
            finally:
                for server in (manual, robot):
                    server.shutdown()
                    server.server_close()


class LocalModelTests(unittest.TestCase):
    """Os personagens `.glb` de validação que acompanham o projeto."""

    def test_two_light_models_with_skeleton_and_face_shapes(self):
        folder = STUDIO / "public" / "assets" / "cast" / "padrao"
        actors = [a for a in json.loads((folder / "cast.json").read_text(encoding="utf-8"))["actors"] if "model_glb" in a]
        self.assertGreaterEqual(len(actors), 2)
        for actor in actors:
            blob = (STUDIO / "public" / actor["model_glb"]).read_bytes()
            self.assertLess(len(blob), 5 * 1024 * 1024)
            vrm = glb_document(blob)["extensions"]["VRMC_vrm"]
            self.assertIn("leftUpperArm", vrm["humanoid"]["humanBones"])
            self.assertLessEqual({"aa", "ih", "ou", "ee", "oh", "blink", "happy", "angry", "surprised"}, set(vrm["expressions"]["preset"]))

    def test_mouth_stays_shut_without_speaking(self):
        out = node("""
            const { faceWeights, applyMorphs } = load('components/glbHumanoid.ts');
            const mesh = { morphTargetInfluences: [0.7, 0.4, 0.2] };
            const binds = new Map([['aa', [{ mesh, index: 0, weight: 1 }]], ['blink', [{ mesh, index: 1, weight: 1 }]], ['happy', [{ mesh, index: 2, weight: 0.5 }]]]);
            const off = faceWeights('happy', true, null);
            applyMorphs({ binds }, off);
            const closed = [...mesh.morphTargetInfluences];
            applyMorphs({ binds }, faceWeights('neutral', false, { open: 0.8, wide: 0.2 }));
            console.log(JSON.stringify({ off, closed, open: mesh.morphTargetInfluences }));""")
        self.assertEqual(out["off"], {"happy": 0.8, "blink": 1})
        self.assertEqual(out["closed"], [0, 1, 0.4])
        self.assertGreater(out["open"][0], 0.4)
        self.assertEqual(out["open"][1:], [0, 0])

    def test_any_named_skeleton_follows_the_stage_pose(self):
        out = node("""
            const THREE = require('three');
            const { readHumanoid, poseHumanoid } = load('components/glbHumanoid.ts');
            const root = new THREE.Group();
            const bone = (name, parent, x, y, z) => { const b = new THREE.Bone(); b.name = name; b.position.set(x, y, z); parent.add(b); return b; };
            const hips = bone('mixamorigHips', root, 0, 1, 0), spine = bone('mixamorigSpine', hips, 0, 0.2, 0), neck = bone('mixamorigNeck', spine, 0, 0.4, 0); bone('mixamorigHead', neck, 0, 0.1, 0);
            for (const [side, s] of [['Left', 1], ['Right', -1]]) {
              const arm = bone(`mixamorig${side}Arm`, spine, 0.2 * s, 0.35, 0), fore = bone(`mixamorig${side}ForeArm`, arm, 0.3 * s, 0, 0); bone(`mixamorig${side}Hand`, fore, 0.3 * s, 0, 0);
              const up = bone(`mixamorig${side}UpLeg`, hips, 0.1 * s, 0, 0), low = bone(`mixamorig${side}Leg`, up, 0, -0.5, 0); bone(`mixamorig${side}Foot`, low, 0, -0.45, 0);
            }
            const h = readHumanoid({ animations: [] }, root);
            const limb = (x, y0, y1) => ({ root: [x, y0, 0], joint: [x, (y0 + y1) / 2, 0], end: [x, y1, 0] });
            const pose = { hip: [0, 43.8, 0], neck: [0, 70, 0], hipRest: 43.8, nod: 0, turn: 0, arms: [limb(10, 66, 40), limb(-10, 66, 92)], legs: [limb(5, 43.8, 0), limb(-5, 43.8, 0)] };
            const ok = poseHumanoid(h, pose); poseHumanoid(h, pose);
            root.updateMatrixWorld(true);
            const at = (n) => h.bones.get(n).getWorldPosition(new THREE.Vector3()).toArray().map((v) => Math.round(v * 100) / 100);
            console.log(JSON.stringify({ ok, left: at('leftHand'), right: at('rightHand'), foot: at('leftFoot'), hips: at('hips') }));""")
        self.assertTrue(out["ok"])
        # Da T-pose: um braço desce, o outro sobe, e o pé continua no lugar mesmo repetindo o quadro.
        self.assertEqual(out["left"][:2], [0.2, 0.95])
        self.assertEqual(out["right"][:2], [-0.2, 2.15])
        self.assertEqual(out["foot"][1], 0.05)
        self.assertEqual(out["hips"], [0, 1, 0])


if __name__ == "__main__":
    unittest.main()
