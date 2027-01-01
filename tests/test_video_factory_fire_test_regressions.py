"""Sprint 6.5A: os 8 defeitos do teste de fogo, no pipeline integrado (bíblia, direção, contrato, manifesto, sob demanda e trava)."""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import asset_registry, entities, logic_gate, on_demand, places, species
from core.video_factory import asset_resolver as ar
from core.video_factory import script_generator as sg
from core.video_factory import stage_director as sd
from core.video_factory import story_bible
from core.video_factory.semantic_manifest import build_manifest
from core.video_factory.style_registry import UNIVERSAL_TEMPLATE_ID

STYLES = Path(__file__).resolve().parents[1] / "remotion_studio" / "src" / "styles"

# Paleta com o contraste parede/acabamento de 1,18 visto no controle.
PLACE = {
    "label": "lugar", "shell": "room", "lighting": "moonlit",
    "palette": {"wall": "#8FB4D9", "floor": "#3A4A6A", "ceiling": "#DCEBFA", "accent": "#E0B04A", "trim": "#86A8CC"},
    "anchors": [{"concept": "crate", "slot": "left_side"}, {"concept": "window", "slot": "wall_mount"}, {"concept": "barrel", "slot": "right_side"}],
}
SHEET = {"body_plan": "quadruped", "size_class": "small", "parts": {"head_shape": "rounded", "snout": "broad", "fur_color": "#7A4A2A"}}
BLUEPRINT = {"label": "peça", "size_class": "handheld", "socket": "hand", "grip_point": [0, 0, 0],
             "parts": [{"shape": "box", "at": [0, 0.5, 0], "size": [0.6, 1, 0.4], "color": "#8B5A2B"}]}
LOOK = {"hair_style": "short", "hair_color": "#D9B45A", "top": "suit", "top_color": "#1A1A1A"}


class FakeLlm:
    """LLM de assets: só o que o estúdio pergunta fora do roteiro e da direção."""

    def __init__(self, place=PLACE, words=None, detect=None):
        self.calls, self.place, self.words, self.detect = [], place, words or {}, detect

    def __call__(self, messages):
        system, asked = messages[0]["content"], messages[-1]["content"]
        self.calls.append(system[:24])
        if system.startswith("Você extrai fatos"):
            return json.dumps({"scenes": []})
        if system.startswith("Leia a fala"):
            return json.dumps(self.detect or {})
        if system.startswith("Traduza"):
            return json.dumps({"en": self.words[asked]} if asked in self.words else {})
        if system.startswith("Diga o que"):
            return json.dumps({"kind": "person"})
        if system.startswith("Você descreve um cenário"):
            return json.dumps(self.place) if self.place else ""
        if system.startswith("Você preenche"):
            return json.dumps(SHEET)
        return json.dumps(BLUEPRINT)


def member(actor_id, name, role="hero"):
    return {"actor_id": actor_id, "name": name, "role": role, "appearance": dict(LOOK)}


def run(tema, cast, scenes, llm=None, title="Um mistério"):
    """`(roteiro, relatório)` pelo mesmo caminho do gerador: `scenes` é `[(fala, atores, objetos)]` como o diretor devolve."""
    narrations = [s[0] for s in scenes]
    script = {
        "title": title, "tema": tema, "blueprint": {"mode": "historia"}, "style_id": "ps2",
        "scenes": [{"id": f"cena_{i + 1}", "narration": n, "visual_elements": {}} for i, n in enumerate(narrations)],
    }
    script["cast_bible"] = story_bible.normalize_cast_bible(cast, " ".join(narrations), (), tema)

    def director(messages):
        asked = messages[-1]["content"]
        # A cena pedida é a última fala citada no pedido.
        index = max(range(len(scenes)), key=lambda i: asked.rfind(narrations[i]))
        _, actors, props = scenes[index]
        return json.dumps({"headline": "Cena", "stage": {
            "world": "room", "actors": [{"id": a, "start_at": "left"} for a in actors], "props": props,
            "actions": [{"actor": actors[0], "do": "explain"}] if actors else [], "camera": [{"shot": "wide"}], "fx": [],
        }})

    script = sd.direct_scenes(script, director)
    script = sg.normalize_script(script, tema=tema, template_type=UNIVERSAL_TEMPLATE_ID, video_format="short_9_16")
    script["semantic_manifest"] = build_manifest(script, llm)
    return logic_gate.run_gate(on_demand.ensure_assets(script, llm))


def stages(script):
    return [s["visual_elements"]["stage"] for s in script["scenes"]]


def codes(report):
    return [b["code"] for b in report["blocks"]]


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {
            "VF_GENERATED_DIR": tmp.name, "VF_ASSET_REGISTRY": str(self.tmp / "registry.json"),
            "VF_PROPS_CACHE_DIR": str(self.tmp / "props"), "VF_ASSETS_OFFLINE": "1",
        })
        patch.start()
        self.addCleanup(patch.stop)


class UnsupportedSpeciesTests(Isolated):
    def test_eagle_and_falcon_are_blocked_and_never_become_human(self):
        for bird in ("águia", "falcão"):
            name = f"{bird.title()} Detetive"
            told = f"{name} paira sobre o vagão lotado e examina cada rosto."
            script, report = run(f"{name} e o roubo no trem", [member(bird, name)], [(told, [bird], [])], FakeLlm())
            self.assertEqual(report["status"], "blocked", bird)
            self.assertIn("C1", codes(report), bird)
            actor = stages(script)[0]["actors"][0]
            self.assertEqual((actor["species"], actor["body_plan"]), ("bird", "bird"))

    def test_animal_only_in_the_theme_still_blocks(self):
        script, report = run("A água-viva perdida", [member("maria", "Maria")], [("Maria procura no escuro da noite.", ["maria"], [])])
        self.assertEqual((report["status"], codes(report)), ("blocked", ["C1"]))

    def test_animal_without_sheet_blocks_instead_of_becoming_human(self):
        scene = [("O texugo relojoeiro olha o relógio quebrado.", ["texugo_relojoeiro"], [])]
        cast = [member("texugo_relojoeiro", "Texugo Relojoeiro")]
        _, report = run("Um texugo relojoeiro", cast, scene)
        self.assertIn("C1", codes(report))
        script, report = run("Um texugo relojoeiro", cast, scene, FakeLlm())
        actor = stages(script)[0]["actors"][0]
        self.assertEqual((report["status"], actor["species"], actor["body_plan"]), ("ok", "texugo", "animal_biped"))

    def test_beaver_watchmaker_stands_up_and_stays_small(self):
        scene = [("O castor relojoeiro olha o relógio quebrado.", ["castor_relojoeiro"], [])]
        script, report = run("Um castor relojoeiro", [member("castor_relojoeiro", "Castor Relojoeiro")], scene)
        actor = stages(script)[0]["actors"][0]
        self.assertEqual((report["status"], actor["species"], actor["body_plan"], actor["profession"]), ("ok", "castor", "animal_biped", "watchmaker"))
        self.assertLess(species.biped_scale(actor), 1.0)

    def test_profession_is_not_a_new_species(self):
        llm = FakeLlm(detect={"animals": ["robô jardineiro"]})
        script, report = run("Um robô jardineiro", [member("robo_jardineiro", "Robô Jardineiro")],
                             [("Robô Jardineiro monitora a flor rara.", ["robo_jardineiro"], [])], llm)
        actor = stages(script)[0]["actors"][0]
        self.assertEqual((actor["species"], actor["profession"]), ("robot", "gardener"))
        self.assertEqual(asset_registry.entries("species"), {})
        self.assertEqual(species.split_species("macaco cientista"), ("monkey", "scientist"))


class PropTests(Isolated):
    def test_unknown_prop_survives_the_contract_and_gets_a_blueprint(self):
        llm = FakeLlm(words={"manivela": "hand_crank"})
        script, report = run("Um inventor", [member("inventor", "Inventor")], [("O inventor olha a oficina.", ["inventor"], ["manivela"])], llm)
        self.assertEqual([p["kind"] for p in stages(script)[0]["props"]], ["hand_crank"])
        ar.prepare_props(script["scenes"], "ps2", llm)
        self.assertEqual(stages(script)[0]["props"][0]["source"], "blueprint")

    def test_hammer_chest_and_flower_reach_real_assets(self):
        script, report = run("Uma arqueóloga", [member("arqueologa", "Maria")], [
            ("Maria ilumina o baú na penumbra.", ["arqueologa"], []),
            ("Ao lado nasce uma flor muito antiga.", ["arqueologa"], []),
            ("Maria pega o martelo e decide agir.", ["arqueologa"], []),
        ])
        self.assertEqual((report["status"], report["blocks"]), ("ok", []))
        first, second, third = stages(script)
        self.assertIn("chest", [p["kind"] for p in first["props"]])
        self.assertIn("flower", [p["kind"] for p in second["props"]])
        self.assertEqual(third["actors"][0]["prop_in_hand"], "hammer")
        ar.prepare_props(script["scenes"], "ps2")
        self.assertNotIn("missing", [p["source"] for s in stages(script) for p in s.get("props") or []])

    def test_object_alone_never_becomes_a_person(self):
        cast = [member("castor_relojoeiro", "Castor Relojoeiro"), member("relogio_quebrado", "Relógio de Bolso")]
        narration = "Relógio de bolso antigo não funciona mais."
        script, report = run("Um castor relojoeiro", cast, [(narration, ["relogio_quebrado"], [])], FakeLlm())
        self.assertEqual([c["actor_id"] for c in script["cast_bible"]], ["castor_relojoeiro"])
        stage = stages(script)[0]
        self.assertEqual([a["id"] for a in stage["actors"]], ["castor_relojoeiro"])
        self.assertIn("pocket_watch", [p["kind"] for p in stage["props"]] + [stage["actors"][0].get("prop_in_hand")])
        # Sem ninguém na bíblia, o plano é do objeto: nenhum humano é inventado.
        script, _ = run("O relógio parado", [], [(narration, ["relogio_quebrado"], [])])
        self.assertEqual([a.get("hidden") for a in stages(script)[0]["actors"]], [True])

    def test_flower_is_a_thing_but_a_girl_called_rosa_is_not(self):
        self.assertEqual([c["actor_id"] for c in story_bible.normalize_cast_bible(
            [member("robo", "Robô"), member("flor_rara", "Flor Rara")], "O robô protege a flor rara.")], ["robo"])
        self.assertEqual([c["actor_id"] for c in story_bible.normalize_cast_bible([member("rosa", "Rosa")], "Rosa abre a janela.")], ["rosa"])


class PlaceTests(Isolated):
    def test_missing_biome_and_modified_biome_are_generated(self):
        for narration, word in (("Maria caminha pela estação espacial abandonada.", "estacao_espacial"),
                                ("Maria treme na penumbra da caverna de gelo.", "caverna_de_gelo")):
            script, report = run("Uma exploradora", [member("maria", "Maria")], [(narration, ["maria"], []), ("Maria respira fundo e segue.", ["maria"], [])], FakeLlm())
            self.assertEqual((report["status"], report["blocks"]), ("ok", []), narration)
            for stage in stages(script):
                self.assertEqual((stage["set_3d"]["place"], "biome" in stage["set_3d"]), (word, False))
            palette = stages(script)[0]["set_3d"]["palette"]
            self.assertGreaterEqual(on_demand._contrast(palette["wall"], palette["trim"]), 1.4)

    def test_failed_generation_blocks_instead_of_showing_the_sofa(self):
        for narration in ("Maria caminha pela estação polar abandonada.", "Maria treme na caverna de cristal."):
            for llm in (None, FakeLlm(place=None)):
                _, report = run("Uma exploradora", [member("maria", "Maria")], [(narration, ["maria"], [])], llm)
                self.assertEqual(report["status"], "blocked", narration)
                self.assertTrue({"C1", "C2"} & set(codes(report)), narration)

    def test_biome_list_is_what_both_renderers_mount(self):
        source = (STYLES / "stage3d" / "CustomSet3D.tsx").read_text(encoding="utf-8")
        block = re.search(r"const BIOMES[^=]*= \{\n(.*?)\n\};", source, re.S).group(1)
        self.assertEqual(tuple(re.findall(r"^  (\w+):", block, re.M)), tuple(places.MOUNTED_BIOMES))
        self.assertIn("<Set2D", (STYLES / "stage2d" / "Stage2DEngine.tsx").read_text(encoding="utf-8"))
        self.assertEqual((places.classify("estação espacial"), places.classify("caverna de gelo"), places.classify("caverna")), ("estacao_espacial", "caverna_de_gelo", "biome"))
        self.assertEqual(places.classify("caverna de cristal"), "unknown")


class RealModelTests(Isolated):
    """O que a verificação com o modelo local de verdade mostrou."""

    def test_place_stated_only_by_the_theme_is_mounted_or_blocks(self):
        tema = "Um relojoeiro dentro de uma relojoaria antiga"
        scenes = [("Maria olha o relógio parado.", ["maria"], [])]
        _, report = run(tema, [member("maria", "Maria")], scenes, FakeLlm(place=None))
        self.assertEqual((report["status"], "C1" in codes(report)), ("blocked", True))
        script, report = run(tema, [member("maria", "Maria")], scenes, FakeLlm())
        self.assertEqual((report["status"], stages(script)[0]["set_3d"]["place"]), ("ok", "relojoaria_antiga"))
        self.assertEqual(places.theme_place("Um rato dentro de uma caixa"), "")

    def test_examining_furniture_is_not_empty_hands(self):
        _, report = run("Uma exploradora", [member("maria", "Maria")], [("Maria examina o baú trancado.", ["maria"], [])])
        self.assertEqual((report["status"], report["blocks"]), ("ok", []))

    def test_animal_detective_does_not_lock_a_person(self):
        self.assertEqual(entities.theme_attributes("Uma águia detetive investiga um roubo"), {"noun": "detetive", "profession": "detective"})

    def test_commented_reply_and_white_ice_floor_are_repaired(self):
        palette = {"wall": "#87CEEB", "floor": "#FFFFFF", "ceiling": "#87CEEB", "accent": "#00FFFF", "trim": "#00008B"}
        reply = json.dumps({**PLACE, "palette": palette}).replace('"accent"', '// gelo "claro"\n "accent"')
        self.assertEqual(on_demand.ensure_place("caverna de gelo", lambda m: reply), "caverna_de_gelo")


    def test_unreadable_reply_is_asked_twice_and_then_remembered(self):
        calls = []

        def garbled(messages):
            calls.append(1)
            return "{lugar: nenhum"

        self.assertEqual(on_demand._read("detect", "s", "fala", garbled), {})
        self.assertEqual((on_demand._read("detect", "s", "fala", garbled), len(calls)), ({}, 2))

    def test_idiom_is_not_a_flower_and_the_theme_watch_stays_a_pocket_watch(self):
        script, _ = run("Um relógio de bolso parado", [member("maria", "Maria")],
                        [("Maria, com os nervos à flor da pele, encara o relógio.", ["maria"], ["clock"])])
        self.assertEqual([p["kind"] for p in stages(script)[0]["props"]], ["pocket_watch"])


class ThemeTests(Isolated):
    SCENES = [("Maria abre o velho diário sobre a mesa.", ["arqueologa"], []), ("Maria respira fundo e segue em frente.", ["arqueologa"], [])]

    def test_theme_gender_and_age_hold_in_every_scene(self):
        script, report = run("Uma arqueóloga idosa encontra um segredo", [member("arqueologa", "Maria")], self.SCENES)
        self.assertEqual((report["status"], script["cast_bible"][0]["gender"], script["cast_bible"][0]["age"]), ("ok", "female", "elder"))
        for stage in stages(script):
            actor = stage["actors"][0]
            look = actor["appearance"]
            self.assertEqual((actor["age"], look["hair_color"], look["hair_style"], look["top"]), ("elder", "#C9CCD3", "bun", "jacket"))

    def test_cast_that_contradicts_the_theme_is_blocked(self):
        script, _ = run("Uma arqueóloga idosa", [member("arqueologa", "Maria")], self.SCENES)
        script["cast_bible"][0]["gender"] = "male"
        _, report = logic_gate.run_gate(script)
        self.assertIn("C3", codes(report))


class CacheTests(Isolated):
    def test_second_run_of_the_same_theme_asks_nothing(self):
        scenes = [("Maria treme na caverna de gelo.", ["arqueologa"], ["manivela"]), ("Maria respira fundo e segue.", ["arqueologa"], [])]
        first = FakeLlm(words={"manivela": "hand_crank"})
        run("Uma arqueóloga idosa", [member("arqueologa", "Maria")], scenes, first)
        self.assertTrue(first.calls)
        again = FakeLlm(words={"manivela": "hand_crank"})
        _, report = run("Uma arqueóloga idosa", [member("arqueologa", "Maria")], scenes, again)
        self.assertEqual((again.calls, report["status"]), ([], "ok"))

    def test_failed_call_is_not_cached(self):
        self.assertIsNone(asset_registry.reading("detect", "x", "1", lambda: None))
        self.assertEqual(asset_registry.reading("detect", "x", "1", lambda: {}), {})
        self.assertEqual(asset_registry.reading("detect", "x", "1", lambda: self.fail("já guardado")), {})


if __name__ == "__main__":
    unittest.main()
