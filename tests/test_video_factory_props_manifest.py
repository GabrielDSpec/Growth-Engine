"""Sprint 3: manifesto com `evidence`, resolver por estilo, créditos CC BY 4.0, encaixes e V1/C1/C2."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import asset_resolver as ar
from core.video_factory import logic_gate, semantic_manifest as sm
from core.video_factory.prop_names import canonical_prop
from core.video_factory.stage_contract import normalize_stage

ROOT = Path(__file__).resolve().parents[1]
MODEL = {"glb": "assets/props_cache/lab-notebook-e60f7a.glb", "size": [0.252, 0.037, 0.3]}


def scene(narration, **stage):
    base = {"world": "room", "actors": [{"id": "ana", "start_at": "left"}], "actions": [{"actor": "ana", "do": "explain"}], "camera": [], "fx": []}
    return {"id": "c1", "narration": narration, "visual_elements": {"stage": normalize_stage({**base, **stage}, narration)}}


def gate(narration, **stage):
    script, report = logic_gate.run_gate({"title": "t", "scenes": [scene(narration, **stage)]})
    return script["scenes"][0]["visual_elements"]["stage"], report


class ManifestTests(unittest.TestCase):
    NARRATION = "A cientista segura o tubo de ensaio no laboratório. Depois anota no caderno."

    def test_items_without_literal_evidence_are_dropped(self):
        answer = {"scenes": [{"id": "c1", "props": [
            {"name_pt": "microscópio", "name_en": "microscope", "evidence": "olha pelo microscópio"},
            {"name_pt": "bússola", "name_en": "compass", "evidence": "segura o tubo de ensaio"},
            {"name_pt": "tubo de ensaio", "name_en": "test_tube", "socket": "hand", "evidence": "segura o tubo de ensaio"},
        ], "cast": [{"id": "gato", "species": "cat", "evidence": "um gato preto"}],
            "sounds": [{"name": "thunder", "evidence": "um trovão"}], "place": {"name": "moon", "evidence": "na lua"}}]}
        found = sm.build_manifest({"scenes": [{"id": "c1", "narration": self.NARRATION}]}, lambda _m: json.dumps(answer))[0]
        self.assertEqual(sorted(p["name_en"] for p in found["props"]), ["lab_notebook", "test_tube"])
        self.assertEqual((found["cast"], found["sounds"], found["place"]["name"]), ([], [], "laboratory"))
        for item in [*found["props"], found["place"]]:
            self.assertTrue(sm.has_evidence(item["evidence"], self.NARRATION), item)

    def test_lexicon_covers_a_dead_llm(self):
        def broken(_messages):
            raise RuntimeError("fora do ar")

        found = sm.build_manifest({"scenes": [{"id": "c1", "narration": self.NARRATION}]}, broken)[0]
        sockets = {p["name_en"]: p["socket"] for p in found["props"]}
        self.assertEqual(sockets, {"test_tube": "hand", "lab_notebook": "table"})

    def test_edited_narration_makes_the_manifest_stale(self):
        script = {"scenes": [{"id": "c1", "narration": self.NARRATION}]}
        script["semantic_manifest"] = sm.build_manifest(script)
        self.assertTrue(sm.is_current(script))
        script["scenes"][0]["narration"] = "Outra fala."
        self.assertFalse(sm.is_current(script))

    def test_paper_is_never_a_laptop(self):
        for name in ("caderno", "bloco de notas", "caderno de laboratório"):
            self.assertEqual(canonical_prop(name), "lab_notebook", name)
        self.assertEqual(canonical_prop("computador portátil"), "laptop")
        self.assertEqual([p["name_en"] for p in sm.scene_props("Ela abre o caderno.")], ["lab_notebook"])
        self.assertEqual(canonical_prop("tubo de ensaio"), "test_tube")


class ResolverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"VF_ASSET_REGISTRY": str(self.folder / "registry.json")})
        patch.start()
        self.addCleanup(patch.stop)

    def layers(self, kind, model=MODEL):
        with mock.patch.object(ar, "fetch_prop", return_value=model):
            return [ar.resolve_prop(kind, style)["layer"] for style in ("ps2", "minecraft", "stick_figure")]

    def test_priority_depends_on_the_style_family(self):
        self.assertEqual(self.layers("tubo de ensaio"), ["native", "native", "native"])
        self.assertEqual(self.layers("caderno"), ["polyfork", "native", "native"])
        self.assertEqual(self.layers("caderno", None), ["native", "native", "native"])
        self.assertEqual(self.layers("microscópio"), ["polyfork", "icon", "svg_icon"])

    def test_blocky_style_uses_a_model_only_as_last_resort(self):
        with mock.patch.object(ar, "fetch_prop", return_value=MODEL), mock.patch.object(ar, "resolve_icon", return_value=""):
            found = ar.resolve_prop("microscope", "minecraft")
        self.assertEqual((found["layer"], found["status"]), ("polyfork", "last_resort"))

    def test_polyfork_model_brings_credits_and_registry(self):
        scenes = [{"visual_elements": {"stage": {"actors": [{"id": "ana", "prop_in_hand": "test_tube"}],
                                                 "props": [{"id": "n", "kind": "lab_notebook", "x": "right", "socket": "table"}]}}}]
        with mock.patch.object(ar, "fetch_prop", return_value=MODEL):
            ar.prepare_props(scenes, "ps2")
        text = ar.write_credits(str(self.folder), scenes)
        self.assertIn("CC BY 4.0", text)
        self.assertIn("lab-notebook-e60f7a", text)
        self.assertEqual((self.folder / "credits.txt").read_text(encoding="utf-8"), text)
        self.assertEqual(ar.used_models(scenes)[0]["title"], "Lab Notebook")
        entry = json.loads((self.folder / "registry.json").read_text(encoding="utf-8"))["entries"]["lab_notebook|soft"]
        self.assertEqual((entry["layer"], entry["license"], entry["version"]), ("polyfork", "CC BY 4.0", ar.RESOLVER_VERSION))
        # Sem Polyfork no job, o arquivo antigo não fica para trás.
        ar.prepare_props(scenes, "minecraft")
        self.assertEqual(ar.write_credits(str(self.folder), scenes), "")
        self.assertFalse((self.folder / "credits.txt").exists())

    def test_catalog_search_reaches_lab_objects_and_buildings(self):
        for kind in ("lab_notebook", "microscope", "compass"):
            self.assertIsNotNone(ar.find_asset(kind), kind)
        self.assertIsNone(ar.find_asset("test_tube"))
        self.assertIn("building", ar._TYPES)
        self.assertIn("animal", ar._TYPES)

    def test_native_sets_match_the_studio_drawings(self):
        styles = ROOT / "remotion_studio" / "src" / "styles"
        flat = (styles / "stage2d" / "AnimatedProp2D.tsx").read_text(encoding="utf-8")
        solid = (styles / "stage3d" / "props" / "ProceduralProp3D.tsx").read_text(encoding="utf-8")
        # A porta tem desenho à parte (`Door2D`).
        for kind in ar.NATIVE_2D - {"door"}:
            self.assertIn(f"  {kind}:", flat, kind)
        # O caixote também: é o componente `Crate`.
        for kind in ar.NATIVE_3D - {"crate"}:
            self.assertIn(f"  {kind}:", solid, kind)


class HandlingGateTests(unittest.TestCase):
    def test_v1_puts_the_tube_in_hand_and_the_notebook_on_the_table(self):
        stage, report = gate("Segurando o tubo de ensaio, ela anota tudo no caderno sobre a bancada.")
        self.assertEqual(stage["actors"][0]["prop_in_hand"], "test_tube")
        self.assertEqual([(p["kind"], p["socket"]) for p in stage["props"]], [("lab_notebook", "table")])
        self.assertIn({"actor": "ana", "do": "inspect_prop", "target_prop": "lab_notebook"},
                      [{k: a[k] for k in ("actor", "do", "target_prop") if k in a} for a in stage["actions"]])
        self.assertEqual((report["status"], [r["code"] for r in report["repairs"]]), ("ok", ["V1"]))

    def test_v1_writing_without_an_object_gets_a_notebook(self):
        stage, _ = gate("A pesquisadora anota cada resultado.")
        self.assertEqual([p["kind"] for p in stage["props"]], ["lab_notebook"])

    def test_v1_blocks_hands_that_stay_empty(self):
        for narration in ("Ele pega o astrolábio e sorri.",):
            _, report = gate(narration)
            self.assertEqual((report["status"], [b["code"] for b in report["blocks"]]), ("blocked", ["V1"]), narration)
        _, report = gate("Uma fala qualquer.", actions=[{"actor": "ana", "do": "inspect_prop"}])
        self.assertEqual([b["code"] for b in report["blocks"]], ["V1"])

    def test_v1_ignores_idioms_body_parts_and_calls_to_the_viewer(self):
        for narration in ("O telefone toca sem parar.", "A floresta pega fogo.", "Ela toca a parede fria.",
                          "Escreve aqui nos comentários o que você faria.", "Ele segura a respiração."):
            stage, report = gate(narration)
            self.assertEqual((report["status"], report["repairs"]), ("ok", []), narration)
            self.assertFalse(stage["actors"][0].get("prop_in_hand"), narration)

    def test_c1_and_c2_are_written_warnings_that_do_not_block(self):
        _, report = gate("O macaco observa a sala.")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(sorted({w["code"] for w in report["warnings"]}), ["C1"])
        script = {"title": "t", "cast_bible": [{"actor_id": "ana", "aliases": ["ana"]}], "scenes": [scene("Ana veste o jaleco e o óculos.")]}
        # Sprint 4: o figurino da fala entra na ficha em vez de só virar aviso.
        repaired, report = logic_gate.run_gate(script)
        self.assertEqual(report["warnings"], [])
        self.assertIn("lab_coat", repaired["scenes"][0]["visual_elements"]["stage"]["actors"][0]["wardrobe"])
        _, report = gate("O macaco observa a sala.")
        with tempfile.TemporaryDirectory() as tmp:
            logic_gate.write_report(tmp, report)
            saved = json.loads((Path(tmp) / "gate_report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["warnings"][0]["action"], "W")


if __name__ == "__main__":
    unittest.main()
