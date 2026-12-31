"""Ações narrativas com objeto, biblioteca de clipes `.glb`, MoMask opcional e partículas 3D."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import motion_provider as mp
from core.video_factory import stage_contract as sc
from core.video_factory.stage_layout_qa import audit_scene_layout

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
SRC = STUDIO / "src"
ANIMATIONS = STUDIO / "public" / "assets" / "animations"
NEW_ACTIONS = ("answer_phone", "listen_closely", "inspect_prop", "open_door", "kneel", "injured_crouch", "collapse")
HAS_STUDIO = (STUDIO / "node_modules" / "three").is_dir()


def source(*parts):
    return SRC.joinpath(*parts).read_text(encoding="utf-8")


def node(code: str):
    loader = "const load = require('./tests_support/stage_loader.cjs');"
    done = subprocess.run(["node", "-e", loader + code], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def normalize(actions, props=None, actors=None, **extra):
    return sc.normalize_stage({"world": "street", "actors": actors or [{"id": "a", "start_at": "left"}], "actions": actions, "props": props or [], **extra}, "o telefone toca")


class ActionContractTests(unittest.TestCase):
    def test_new_actions_exist_in_both_contracts(self):
        ts = source("styles", "stage", "contract.ts")
        for name in ("PROP_ACTIONS", "STAGE_VFX"):
            block = re.search(rf"{name} = \[(.*?)\]", ts, re.S).group(1)
            self.assertEqual(tuple(re.findall(r"'(\w+)'", block)), getattr(sc, name))
        self.assertLessEqual(set(NEW_ACTIONS) | {"step_back"}, set(sc.STAGE_ACTIONS))
        self.assertFalse(set(sc._ACTION_ALIASES) & set(sc.STAGE_ACTIONS))
        for action in NEW_ACTIONS:
            self.assertIn(f"`{action}`", sc.STAGE_RULES)

    def test_prop_actions_keep_their_target_and_open_door_finds_the_door(self):
        props = [{"kind": "payphone", "x": "right"}, {"kind": "door", "x": "center"}]
        stage = normalize([{"actor": "a", "do": "atender", "target_prop": "telefone publico"}, {"actor": "a", "do": "open"}, {"actor": "a", "do": "examine", "target": "payphone"}], props)
        self.assertEqual([(a["do"], a.get("target_prop")) for a in stage["actions"]], [("answer_phone", "payphone"), ("open_door", "door"), ("inspect_prop", "payphone")])
        self.assertEqual(sc.normalize_stage(stage, "o telefone toca"), stage)

    def test_actor_entering_to_use_a_prop_is_not_moved_on_screen(self):
        actors = [{"id": "a", "start_at": "off_left"}]
        stage = normalize([{"actor": "a", "do": "answer_phone", "target_prop": "payphone"}], [{"kind": "payphone"}], actors)
        self.assertEqual(stage["actors"][0]["start_at"], "off_left")
        issues = audit_scene_layout({"visual_elements": {"stage": stage}}, True)
        self.assertNotIn("actor_out_of_frame", [i["code"] for i in issues])
        self.assertNotEqual(normalize([{"actor": "a", "do": "answer_phone"}], actors=actors)["actors"][0]["start_at"], "off_left")

    def test_vfx_presets(self):
        self.assertNotIn("vfx", normalize([]))
        self.assertEqual(normalize([], vfx=[])["vfx"], [])
        self.assertEqual(normalize([], vfx="none")["vfx"], [])
        self.assertEqual(normalize([], vfx="chuva")["vfx"], ["rain"])
        losses = []
        stage = sc.normalize_stage({"vfx": ["Neblina", "sparks", "lava", "sparks", "snow", "smoke"]}, "", losses)
        self.assertEqual(stage["vfx"], ["fog_wisps", "sparks", "snow"])
        self.assertEqual(len(losses), 2, losses)
        self.assertEqual(sc.normalize_stage(stage), stage)
        self.assertNotIn("vfx", normalize([], vfx="lava"))


@unittest.skipUnless(HAS_STUDIO, "requer node e remotion_studio/node_modules")
class TimelineTests(unittest.TestCase):
    def test_actor_walks_to_the_prop_faces_it_and_gestures(self):
        result = node("""
        const tl = load('styles/stage/timeline.ts'); const pose = load('styles/stage2d/pose.ts');
        const geo = { x: 60, w: 960, ground: 1600, actorH: 600, screen: 1080 };
        const run = (action, kind) => {
          const spec = { world: 'street', actors: [{ id: 'a', start_at: 'left' }], camera: [], fx: [], props: [{ id: 'p', kind, x: 'right' }],
            actions: [{ actor: 'a', do: action, target_prop: 'p', at: 0.2 }] };
          const plan = tl.resolveStage(spec, geo, [], 6, 30, 0);
          const actor = plan.actors[0];
          const seg = actor.segs[1];
          const at = (sec) => tl.actorAt(plan.actors, actor, sec);
          const late = at(5);
          return { travel: seg.travel, prop: seg.prop && seg.prop.spec.id, gap: plan.props[0].x - late.x, start: at(0).x, end: late.x, dir: late.dir,
            walking: pose.poseAt2D(actor, at(0.2 + seg.travel / 2), 0.2 + seg.travel / 2, null).footN, pose: pose.poseAt2D(actor, late, 5, null) };
        };
        console.log(JSON.stringify({ phone: run('answer_phone', 'payphone'), door: run('open_door', 'door'), look: run('inspect_prop', 'table') }));
        """)
        for name, beat in result.items():
            with self.subTest(name):
                self.assertEqual(beat["prop"], "p")
                self.assertGreater(beat["travel"], 0.3)
                self.assertGreater(beat["end"], beat["start"] + 100)
                # Na porta o ator para do lado da maçaneta (o direito) e se volta para ela.
                side = -1 if name == "door" else 1
                self.assertGreater(beat["gap"] * side, 0)
                self.assertGreater(beat["dir"] * side, 0.9)
        self.assertLess(result["phone"]["pose"]["handN"][1], -5)
        self.assertGreater(result["door"]["pose"]["handN"][0], 25)
        self.assertGreater(result["look"]["pose"]["lean"], 15)

    def test_each_new_gesture_is_distinct(self):
        poses = node("""
        const tl = load('styles/stage/timeline.ts'); const pose = load('styles/stage2d/pose.ts');
        const out = {};
        for (const action of ['idle', 'fall', 'answer_phone', 'listen_closely', 'inspect_prop', 'open_door', 'kneel', 'injured_crouch', 'collapse']) {
          const plan = tl.resolveStage({ world: 'room', actors: [{ id: 'a' }], camera: [], fx: [], actions: [{ actor: 'a', do: action, at: 0 }] }, { x: 0, w: 1080, ground: 1600, actorH: 600, screen: 1080 }, [], 5, 30, 0);
          const p = pose.poseAt2D(plan.actors[0], tl.actorAt(plan.actors, plan.actors[0], 2), 2, null);
          out[action] = [p.lean, p.crouch, p.fall, ...p.handN, ...p.footF].map((v) => Math.round(v));
        }
        console.log(JSON.stringify(out));
        """)
        self.assertEqual(len({tuple(p) for p in poses.values()}), len(poses), poses)
        self.assertEqual(poses["collapse"][2], 0)
        self.assertGreater(poses["collapse"][1], poses["injured_crouch"][1])


class ClipLibraryTests(unittest.TestCase):
    def test_manifest_points_to_skeleton_only_files(self):
        clips = json.loads((ANIMATIONS / "animations.json").read_text(encoding="utf-8"))["clips"]
        self.assertTrue(clips)
        for clip in clips:
            data = (ANIMATIONS / clip["file"]).read_bytes()
            self.assertEqual(data[:4], b"glTF")
            doc = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
            self.assertNotIn("meshes", doc)
            self.assertTrue(doc["animations"])

    @unittest.skipUnless(HAS_STUDIO, "requer node e remotion_studio/node_modules")
    def test_synonyms_cover_every_action_and_clip_map_wins(self):
        result = node("""
        const c = load('components/glbClips.ts');
        const lib = [{ id: 'test_wave', file: 't.glb', clip: 'Wave', actions: ['wave'], auto: false }, { id: 'walk', file: 'w.glb' }];
        const pick = (...args) => c.resolveClip(...args);
        const rest = { hip: [0, 43.8, 0], neck: [0, 70.8, 0], hipRest: 43.8, nod: 0, turn: 0 };
        console.log(JSON.stringify({
          actions: Object.keys(c.ACTION_CLIPS),
          own: pick('walk_to', ['Armature|Walk_01'], lib), back: pick('walk_to', ['walk_back'], []), shared: pick('walk_to', [], lib),
          manual: pick('wave', [], lib), mapped: pick('wave', ['Idle'], lib, { wave: 'test_wave' }), mine: pick('point', ['Meu_Gesto'], lib, { point: 'meu_gesto' }),
          missing: pick('kneel', ['Idle'], lib, { kneel: 'nao_existe' }), once: pick('collapse', ['death', 'collapse'], []),
          times: [c.clipTime(2.5, 1, true), c.clipTime(2.5, 1, false)],
          still: c.rigidMotion(rest, 'idle', 1), kneel: c.rigidMotion({ ...rest, hip: [0, 23.8, 0], neck: [0, 50.8, 0] }, 'kneel', 1),
          walk: c.rigidMotion(rest, 'walk_to', 0.2), lean: c.rigidMotion({ ...rest, neck: [0, 66, 14] }, 'inspect_prop', 1),
        }));
        """)
        self.assertEqual(set(result["actions"]), set(sc.STAGE_ACTIONS))
        self.assertEqual(result["own"], {"from": "own", "name": "Armature|Walk_01", "loop": True})
        self.assertIsNone(result["back"])
        self.assertEqual(result["shared"]["file"], "w.glb")
        self.assertIsNone(result["manual"])
        self.assertEqual(result["mapped"]["file"], "t.glb")
        self.assertEqual(result["mine"]["name"], "Meu_Gesto")
        self.assertIsNone(result["missing"])
        self.assertEqual((result["once"]["name"], result["once"]["loop"]), ("collapse", False))
        self.assertEqual(result["times"][0], 0.5)
        self.assertAlmostEqual(result["times"][1], 0.999)
        # Sem esqueleto o corpo inteiro ainda se mexe.
        self.assertLess(result["kneel"]["scaleY"], 0.75)
        self.assertGreater(result["walk"]["y"], 1)
        self.assertGreater(result["lean"]["lean"], 0.5)
        self.assertLess(abs(result["still"]["scaleY"] - 1), 0.01)

    @unittest.skipUnless(HAS_STUDIO, "requer node e remotion_studio/node_modules")
    def test_library_clip_retargets_and_partial_skeletons_never_stay_in_t_pose(self):
        result = node("""
        const fs = require('fs'); const THREE = require('three');
        const h = load('components/glbHumanoid.ts');
        (async () => {
          const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
          const data = fs.readFileSync('public/assets/animations/test_skeleton.glb');
          const open = () => new Promise((ok, no) => new GLTFLoader().parse(data.buffer.slice(data.byteOffset, data.byteOffset + data.length), '', ok, no));
          const gltf = await open(); const other = await open();
          const target = h.readHumanoid(other, other.scene); const donor = h.readHumanoid(gltf, gltf.scene);
          const turn = (name) => target.bones.get(name).quaternion.toArray().map((v) => +v.toFixed(3));
          const reset = h.snapshotPose(donor.root);
          const at = (t) => { reset(); h.sampleClip(donor.root, gltf.animations[0], t); h.retargetHumanoid(target, donor); return [turn('rightLowerArm'), turn('leftUpperLeg')]; };
          const a = at(0); const b = at(0.25); const again = at(0);
          // Só tronco e um braço: não há pernas, mas o braço desce para a pose.
          const root = new THREE.Group(); const spine = new THREE.Object3D(); spine.name = 'Spine'; root.add(spine);
          const arm = new THREE.Object3D(); arm.name = 'LeftArm'; arm.position.set(0.2, 0.4, 0); spine.add(arm);
          const fore = new THREE.Object3D(); fore.name = 'LeftForeArm'; fore.position.set(0.3, 0, 0); arm.add(fore);
          const hand = new THREE.Object3D(); hand.name = 'LeftHand'; hand.position.set(0.3, 0, 0); fore.add(hand);
          const partial = h.readHumanoid({}, root);
          const limb = (x) => ({ root: [x * 10, 67, 0], joint: [x * 11, 52, 0], end: [x * 11, 38, 0] });
          const full = h.poseHumanoid(partial, { hip: [0, 43.8, 0], neck: [0, 70.8, 0], arms: [limb(-1), limb(1)], legs: [limb(-1), limb(1)], hipRest: 43.8, nod: 0, turn: 0 });
          root.updateMatrixWorld(true);
          console.log(JSON.stringify({ a, b, again, full, hand: hand.getWorldPosition(new THREE.Vector3()).y }));
        })();
        """)
        self.assertNotEqual(result["a"][0], result["b"][0])
        self.assertEqual(result["a"], result["again"])
        self.assertEqual(result["a"][1], [0, 0, 0, 1])
        self.assertFalse(result["full"])
        self.assertLess(result["hand"], 0.0)

    def test_component_falls_back_to_procedural_motion(self):
        model = source("components", "GlbModel3D.tsx")
        for part in ("resolveClip(act.name", "retargetHumanoid(prepared.humanoid", "poseHumanoid(prepared.humanoid, pose)", "rigidMotion(pose"):
            self.assertIn(part, model)
        self.assertIn("act={{ ...act, clipMap: spec.clip_map }}", source("styles", "stage3d", "rigs", "GlbActor3D.tsx"))


class MoMaskTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        env = mock.patch.dict(os.environ, {"VF_ANIM_DIR": self.folder.name, "VF_MOMASK_ENABLED": "1", "VF_MOMASK_CLI": ""})
        env.start()
        self.addCleanup(env.stop)

    def scenes(self):
        return [{"visual_elements": {"stage": {"actors": [{"id": "a", "model_glb": "assets/cast/padrao/a.glb"}, {"id": "b"}],
                "actions": [{"actor": "a", "do": "kneel"}, {"actor": "a", "do": "walk_to"}, {"actor": "b", "do": "wave"}]}}}]

    def fake(self):
        def bvh(provider, prompt, folder):
            return folder / "motion.bvh"

        def convert(provider, source_path, glb):
            glb.write_bytes(b"glTF-clip")

        return mock.patch.object(mp.MoMaskProvider, "_bvh", bvh), mock.patch.object(mp.MoMaskProvider, "_convert", convert)

    def test_disabled_by_default_and_does_nothing(self):
        with mock.patch.dict(os.environ, {"VF_MOMASK_ENABLED": ""}), mock.patch.object(mp.MoMaskProvider, "_bvh", side_effect=AssertionError):
            provider, scenes = mp.MoMaskProvider(), self.scenes()
            self.assertFalse(provider.enabled)
            self.assertIsNone(provider.generate("kneel"))
            self.assertEqual(provider.fill_motions(scenes), {"enabled": False, "clips": []})
            self.assertEqual(scenes, self.scenes())

    def test_generates_once_caches_and_links_only_glb_actors(self):
        bvh, convert = self.fake()
        with bvh, convert:
            scenes = self.scenes()
            report = mp.MoMaskProvider().fill_motions(scenes)
        actors = scenes[0]["visual_elements"]["stage"]["actors"]
        clip = actors[0]["clip_map"]["kneel"]
        self.assertEqual(report["clips"], [clip])
        self.assertNotIn("clip_map", actors[1])
        self.assertEqual(mp.load_manifest(), [{"id": clip, "file": f"{clip}.glb", "actions": ["kneel"], "auto": False, "loop": False}])
        with mock.patch.object(mp.MoMaskProvider, "_bvh", side_effect=AssertionError("deveria vir do cache")):
            self.assertEqual(mp.MoMaskProvider().generate("kneel"), clip)

    def test_offline_service_falls_back_quietly(self):
        with mock.patch.dict(os.environ, {"VF_MOMASK_URL": "http://127.0.0.1:1", "VF_MOMASK_TIMEOUT_SEC": "5"}):
            scenes = self.scenes()
            self.assertEqual(mp.MoMaskProvider().fill_motions(scenes)["clips"], [])
        self.assertEqual(scenes, self.scenes())
        self.assertEqual(mp.load_manifest(), [])


class VfxTests(unittest.TestCase):
    def test_layer_covers_every_preset_and_is_pure(self):
        layer, pure = source("styles", "stage3d", "Vfx3DLayer.tsx"), source("styles", "stage", "vfx.ts")
        for preset in sc.STAGE_VFX:
            self.assertRegex(layer, rf"\n  {preset}: \{{")
        for text in (layer, pure):
            self.assertNotRegex(text, r"Math\.random|Date\.now|new Date|performance\.now|useState|useFrame|setTimeout|useEffect|shadowMap|castShadow")
        self.assertIn("Swarm", layer)
        self.assertIn("wireframe={data}", layer)
        self.assertIn("<Vfx3DLayer spec={spec}", source("styles", "stage3d", "Stage3D.tsx"))

    @unittest.skipUnless(HAS_STUDIO, "requer node e remotion_studio/node_modules")
    def test_particles_depend_only_on_time_and_world_suggests_the_weather(self):
        result = node("""
        const v = load('styles/stage/vfx.ts'); const c = load('styles/stage/contract.ts');
        const area = { x: 0, w: 4, spark: [-1, 1.8, -0.7], floor: [1, 0, -0.7] };
        const bits = c.STAGE_VFX.map((k) => [k, v.vfxBits(k, 1.5, area), v.vfxBits(k, 1.5, area), v.vfxBits(k, 2.1, area), v.VFX_COUNT[k]]);
        console.log(JSON.stringify({
          same: bits.every(([, a, b]) => JSON.stringify(a) === JSON.stringify(b)), moves: bits.every(([, a, , d]) => JSON.stringify(a) !== JSON.stringify(d)),
          counts: bits.every(([, a, , d, n]) => a.length === n && d.length === n), finite: bits.every(([, a]) => a.every((x) => [...x.p, ...[x.s].flat()].every(Number.isFinite))),
          inferred: [v.vfxOf({ world: 'nocturnal_alley' }), v.vfxOf({ world: 'nocturnal_alley', vfx: [] }), v.vfxOf({ world: 'street' }), v.vfxOf({ world: 'street', vfx: 'rain' })],
        }));
        """)
        self.assertTrue(result["same"] and result["moves"] and result["counts"] and result["finite"], result)
        self.assertEqual(result["inferred"], [["fog_wisps"], [], [], ["rain"]])


if __name__ == "__main__":
    unittest.main()
