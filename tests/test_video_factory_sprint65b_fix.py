"""Hotfix 6.5B: elenco de roteiro antigo coerente com o tema, folga da manchete, dentes do castor no 3D e cenário
coerente com a hora e o material do lugar."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from core.video_factory import logic_gate, places

STUDIO = Path(__file__).resolve().parents[1] / "remotion_studio"
READY = shutil.which("node") and (STUDIO / "node_modules" / "esbuild").is_dir()
THEME = "Uma arqueóloga idosa com lanterna descobre um baú trancado dentro de uma caverna de gelo"
# O elenco que o Teste de Fogo gravou: homem de terno na aparência, sem gênero nem idade.
OLD_LOOK = {"build": "slim", "hair_style": "short", "hair_color": "#ACAB00", "top": "jacket", "top_color": "#1A1A1A", "bottom": "trousers", "bottom_color": "#1A1A1A"}


def old_script(theme=THEME, **member):
    actor = {"id": "arqueologa", "role": "extra", "start_at": "center", "shirt_color": "#1A1A1A", "appearance": dict(OLD_LOOK)}
    return {
        "tema": theme,
        "cast_bible": [{"actor_id": "arqueologa", "name": "Maria", "role": "extra", "appearance": dict(OLD_LOOK), **member}],
        "scenes": [{"id": f"cena_{i}", "narration": "Maria ilumina o baú na caverna de gelo.", "visual_elements": {"stage": {"world": "room", "actors": [dict(actor)], "actions": [], "camera": []}}} for i in (1, 2)],
    }


def actors_of(script):
    return [s["visual_elements"]["stage"]["actors"][0] for s in script["scenes"]]


class OldCastTests(unittest.TestCase):
    def test_old_look_is_redressed_in_bible_and_every_scene(self):
        script, report = logic_gate.run_gate(old_script())
        member = script["cast_bible"][0]
        self.assertEqual((member["gender"], member["age"], member["profession"]), ("female", "elder", "archaeologist"))
        for actor in [*actors_of(script), member]:
            look = actor["appearance"]
            self.assertEqual(look["hair_color"], "#C9CCD3")
            self.assertEqual(look["hair_style"], "bun")
            self.assertNotEqual(look["top"], "suit")
            self.assertEqual((look["top_color"], look["bottom_color"]), ("#A8956A", "#5E6B3A"))
        self.assertEqual(actors_of(script)[0]["age"], "elder")
        self.assertTrue(any("figurino" in r["reason"] for r in report["repairs"]))

    def test_channel_profile_and_coherent_look_are_left_alone(self):
        script, _ = logic_gate.run_gate(old_script(cast_profile="arqueologa"))
        self.assertEqual(actors_of(script)[0]["appearance"]["top_color"], "#1A1A1A")
        once, _ = logic_gate.run_gate(old_script())
        _, report = logic_gate.run_gate(once)
        self.assertFalse(any("figurino" in r["reason"] for r in report["repairs"]))


class PlaceCoherenceTests(unittest.TestCase):
    def test_night_and_space_never_show_a_daylight_picture(self):
        for lighting, label in (("moonlit", "salão"), ("warm_indoor", "observatório"), ("dim_industrial", "estação espacial")):
            for kind in ("whiteboard", "banner", "window", "porthole", "mapa_estelar"):
                self.assertEqual(places.surface_detail(kind, "wall_mount", lighting, label), "stars", (kind, label))
        self.assertEqual(places.surface_detail("monitor", "wall_mount", "moonlit", "observatório"), "gauges")
        self.assertEqual(places.surface_detail("whiteboard", "wall_mount", "warm_indoor", "escritório"), "frame_art")

    def test_saved_set_of_an_old_script_is_refreshed(self):
        script = old_script("Um robô cuida de uma flor")
        script["scenes"][0]["narration"] = "Ele rega a flor."
        built = places.set_for("estacao_espacial")
        built["anchors"][0]["surface_detail"] = "window_panes"
        script["scenes"][0]["visual_elements"]["stage"]["set_3d"] = built
        fixed, repairs = logic_gate.apply_places(script)
        self.assertEqual(fixed["scenes"][0]["visual_elements"]["stage"]["set_3d"]["anchors"][0]["surface_detail"], "stars")
        self.assertTrue(any(r["code"] == "C2" for r in repairs))


SCRIPT = """
import { dress } from './src/styles/stage/appearance';
import { cameraAt } from './src/styles/stage/camera';
import { buckTeethAt, headTop } from './src/styles/stage/creature';
import { coversTitle, onScreen2D, shotTimes, titleBand } from './src/styles/stage/headline';
import { supportOf } from './src/styles/stage/props';
import { rigFor } from './src/styles/stage/rig';
import { resolveStage } from './src/styles/stage/timeline';
import { projectPoint } from './src/styles/stage3d/camera3d';

const words = Array.from({ length: 20 }, (_, i) => ({ word: 'w' + i, start: i * 12, end: i * 12 + 11 }));
const topOnScreen = (actor: any, shot: string, flat: boolean) => {
  const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080, flat };
  const plan = resolveStage({ world: 'room', actions: [], actors: [actor], camera: [{ shot, target: actor.id, at: 0 }], fx: [] } as never, geo, words as never, 8, 30, 0);
  const rig = rigFor(plan, { free: 400, strip: 1268, ground: 1224, split: false, wet: false, crown: 114, screen: 1080 });
  const cam = cameraAt(plan, rig, 2);
  const face = rig.faces!(2)[0];
  const sin = Math.sin(cam.roll);
  return cam.vy + ((face.x - cam.cx) * sin + (face.top - cam.cy) * Math.cos(cam.roll)) * cam.zoom - face.half * cam.zoom * Math.abs(sin);
};
const raccoon = { id: 'g', body_plan: 'animal_biped', size_class: 'small', start_at: 'center', parts: { ears: 'pointed' } };
const robot = { id: 'r', body_plan: 'robot_biped', start_at: 'center', parts: { ears: 'antennae', head_shape: 'angular_bot' } };
const elder = { id: 'm', age: 'elder', start_at: 'center', appearance: { hair_style: 'bun', hair_color: '#C9CCD3', top: 'jacket', top_color: '#A8956A' } };
const look = dress(elder as never, { skin: '#fff', shirt: '#000', pants: '#111', hair: '#ACAB00' });

const band = titleBand({ x: 100, y: 200, w: 880 }, { width: 500, height: 80 });
const cam = { cx: 540, cy: 900, vx: 540, vy: 900, zoom: 2, roll: 0 } as never;
const lens = { position: [0, 1, 5] as [number, number, number], target: [0, 1, 0] as [number, number, number], fov: 40, roll: 0, offset: [0, 0] as [number, number] };

console.log(JSON.stringify({
  tops: [raccoon, robot, elder].flatMap((a) => ['closeup', 'dutch_angle'].flatMap((s) => [true, false].map((flat) => topOnScreen(a, s, flat)))),
  ears: headTop(raccoon as never, 0.68), antennae: headTop(robot as never, 1), bun: headTop(elder as never, 1), bald: headTop({ id: 'x', appearance: { hair_style: 'bald' } } as never, 1),
  hair: look.hair, top: look.wear!.top, shirt: look.shirt,
  behind: coversTitle({ left: 500, right: 600, top: 150, bottom: 320 }, band), below: coversTitle({ left: 500, right: 600, top: 300, bottom: 600 }, band),
  aside: coversTitle({ left: 0, right: 200, top: 150, bottom: 320 }, band),
  zoomed: onScreen2D(cam, { left: 540, right: 640, top: 600, bottom: 900 }).top,
  times: shotTimes([{ start: 0 }, { start: 3, cut: true }], 8, 4),
  centre: projectPoint(lens, [0, 1, 0], 1080, 1920), up: projectPoint(lens, [0, 2, 0], 1080, 1920),
  teeth: ['short_snout', 'muzzle'].flatMap((snout) => [false, true].map((voxel) => { const t = buckTeethAt(snout, 10, 10, voxel); return { top: t.y + t.size[1] / 2, lip: t.lip, z: t.z }; })),
  supports: [supportOf({ shell: 'hull_tunnel', place: 'estacao_espacial' }), supportOf({ shell: 'room', place: 'caverna_de_gelo' }), supportOf(undefined, 'cave'), supportOf({ shell: 'room', place: 'library' })],
}));
"""


@unittest.skipUnless(READY, "node e esbuild do estúdio")
class StageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = (
            "const esbuild=require('esbuild');"
            "const b=esbuild.buildSync({stdin:{contents:require('fs').readFileSync(0,'utf8'),resolveDir:process.cwd(),loader:'ts'},"
            "bundle:true,write:false,platform:'node',format:'cjs',logLevel:'error'});"
            "new Function('require',b.outputFiles[0].text)(require);"
        )
        done = subprocess.run(["node", "-e", runner], input=SCRIPT, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise AssertionError(done.stderr[-2000:])
        cls.out = json.loads(done.stdout)

    def test_ears_antennae_and_hair_stay_below_the_headline(self):
        self.assertTrue(all(top >= 399 for top in self.out["tops"]), self.out["tops"])
        self.assertGreater(self.out["bun"], self.out["bald"])
        self.assertGreater(self.out["ears"], 115)
        self.assertGreater(self.out["antennae"], 111)

    def test_elder_archaeologist_is_drawn_grey_and_without_suit(self):
        self.assertEqual((self.out["hair"], self.out["top"], self.out["shirt"]), ("#C9CCD3", "jacket", "#A8956A"))

    def test_background_behind_the_title_leaves_the_shot(self):
        self.assertEqual((self.out["behind"], self.out["below"], self.out["aside"]), (True, False, False))
        self.assertEqual(self.out["zoomed"], 300)
        self.assertTrue(3 <= self.out["times"][0] < self.out["times"][-1] <= 8)
        self.assertEqual([round(v) for v in self.out["centre"]], [540, 960])
        self.assertLess(self.out["up"][1], 960)

    def test_teeth_hang_from_the_mouth_in_front_of_the_muzzle(self):
        for teeth in self.out["teeth"]:
            self.assertAlmostEqual(teeth["top"], teeth["lip"])
            self.assertTrue(-6.7 < teeth["lip"] < -3.4, teeth)
            self.assertGreater(teeth["z"], 12)

    def test_support_follows_the_place(self):
        self.assertEqual(self.out["supports"], ["metal", "ice", "stone", "wood"])


if __name__ == "__main__":
    unittest.main()
