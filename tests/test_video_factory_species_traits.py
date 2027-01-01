"""Sprint 4: espécie por dados, traços e figurino na ficha, C1/C2 de elenco, C3 de gênero e pureza dos palcos."""

import re
import unittest
from pathlib import Path

from core.video_factory import logic_gate, species as sp
from core.video_factory.stage_contract import normalize_stage

ROOT = Path(__file__).resolve().parents[1]
STYLES = ROOT / "remotion_studio" / "src" / "styles"
LAB = "Um macaco cego e um cientista de jaleco entram no laboratório."


def script(narration, *actor_ids, bible=None):
    stage = {"world": "room", "actors": [{"id": a, "start_at": "left"} for a in actor_ids], "actions": [{"actor": actor_ids[0], "do": "explain"}], "camera": [], "fx": []}
    out = {"title": "t", "scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": normalize_stage(stage, narration)}}]}
    if bible:
        out["cast_bible"] = bible
    return out


def actors(done):
    return {a["id"]: a for a in done["scenes"][0]["visual_elements"]["stage"]["actors"]}


class SheetTests(unittest.TestCase):
    def test_blind_monkey_and_scientist_in_lab_coat(self):
        cast = {c["species"]: c for c in sp.characters([LAB], [])}
        monkey, person = cast["monkey"], cast["human"]
        self.assertEqual(monkey["body_plan"], "animal_biped")
        self.assertEqual([monkey["parts"][k] for k in ("snout", "ears", "tail", "head_shape")], ["muzzle", "round_side", "long_curled", "primate"])
        self.assertEqual((monkey["traits"], person["wardrobe"], person["traits"]), (["blind"], ["lab_coat"], []))

    def test_gate_writes_the_sheet_on_the_actors(self):
        done, report = logic_gate.run_gate(script(LAB, "macaco", "cientista"))
        cast = actors(done)
        self.assertEqual((cast["macaco"]["species"], cast["macaco"]["body_plan"], cast["macaco"]["traits"]), ("monkey", "animal_biped", ["blind"]))
        self.assertEqual(cast["cientista"]["wardrobe"], ["lab_coat"])
        self.assertNotIn("body_plan", cast["cientista"])
        self.assertEqual((report["status"], report["warnings"]), ("ok", []))

    def test_species_are_rows_of_data(self):
        seen = set()
        for word, name, plan in (("raposa", "fox", "animal_biped"), ("urso", "bear", "animal_biped"), ("robô", "robot", "robot_biped")):
            row = sp.characters([f"Um {word} abre a porta."], [])[0]
            self.assertEqual((row["species"], row["body_plan"]), (name, plan))
            seen.add(tuple(row["parts"][k] for k in ("snout", "ears", "tail", "head_shape")))
        self.assertEqual(len(seen), 3)
        # Nenhum rig conhece espécie pelo nome: só partes e cores.
        for path in STYLES.rglob("*.tsx"):
            self.assertIsNone(re.search(r"species\s*===?\s*['\"]", path.read_text(encoding="utf-8")), path.name)

    def test_new_biped_needs_only_parts_and_colors(self):
        actor = sp.normalize_character({"species": "axolotl", "parts": {"ears": "antennae", "tail": "cat_long", "fur_color": "#F29BB0"}})
        self.assertEqual((actor["body_plan"], actor["parts"]["tail"], actor["parts"]["fur_color"]), ("animal_biped", "cat_long", "#F29BB0"))
        self.assertEqual(sp.normalize_character({"species": "axolotl"})["body_plan"], "other")
        self.assertEqual(sp.normalize_character({}), {})

    def test_ts_and_python_share_the_closed_lists(self):
        source = (STYLES / "stage" / "creature.ts").read_text(encoding="utf-8")
        for name, values in (("BODY_PLANS", sp.BODY_PLANS), ("SNOUTS", sp.PARTS["snout"]), ("EARS", sp.PARTS["ears"]), ("TAILS", sp.PARTS["tail"]), ("TRAITS", sp.TRAITS), ("WARDROBE", sp.WARDROBE)):
            found = re.search(rf"export const {name} = \[(.*?)\]", source).group(1)
            self.assertEqual(sorted(re.findall(r"'(\w+)'", found)), sorted(values), name)


class GateTests(unittest.TestCase):
    def test_octopus_judge_never_becomes_a_person(self):
        for actor_id in ("juiz", "polvo", "ator_1"):
            done, report = logic_gate.run_gate(script("O polvo juiz bate o martelo.", actor_id))
            self.assertEqual(actors(done)[actor_id]["body_plan"], "tentacled", actor_id)
            self.assertEqual(report["status"], logic_gate.BLOCKED_STATUS, actor_id)
            self.assertIn("C1", [b["code"] for b in report["blocks"]], actor_id)

    def test_passing_mention_of_an_unsupported_animal_only_warns(self):
        _, report = logic_gate.run_gate(script("Ana olha o polvo no aquário.", "ana", bible=[{"actor_id": "ana", "aliases": ["ana"]}]))
        self.assertEqual(report["status"], "ok")
        self.assertEqual([w["code"] for w in report["warnings"]], ["C1"])

    def test_c3_title_against_cast_gender(self):
        bible = [{"actor_id": "caio", "aliases": ["caio"], "gender": "male"}]
        _, report = logic_gate.run_gate(script("A Dra. Caio entra. Ele anota.", "caio", bible=bible))
        self.assertIn("C3", [b["code"] for b in report["blocks"]])
        _, report = logic_gate.run_gate(script("O Dr. Caio entra. Ele anota.", "caio", bible=bible))
        self.assertNotIn("C3", [b["code"] for b in report["blocks"]])


class PurityTests(unittest.TestCase):
    def test_stages_stay_pure(self):
        banned = re.compile(r"Math\.random|Date\.now|\buseState\b|\buseFrame\b|\buseEffect\b|\bshadowMap\b|\bcastShadow\b")
        for folder in ("stage", "stage2d", "stage3d"):
            for path in (STYLES / folder).rglob("*.ts*"):
                self.assertIsNone(banned.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()
