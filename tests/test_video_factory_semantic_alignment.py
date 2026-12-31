"""A imagem segue a fala: ícones literais, aula sem teatro, cenários coerentes e objetos citados em cena."""

import inspect
import json
import unittest

from core.video_factory import grounding, pipeline
from core.video_factory import stage_director as sd
from core.video_factory.icon_resolver import resolve_icon
from core.video_factory.stage_contract import ALL_WORLDS, enrich_cadence, guard_tone
from core.video_factory.stage_layout_qa import audit_semantic_coherence
from core.video_factory.style_registry import apply_style_to_script, drop_unspoken_facts
from core.video_factory.style_vocabulary import ICONS

KEYS = ("gancho", "loop", "contexto", "valor_1", "objecao", "valor_2", "payoff", "resultado")

LESSON = (
    "Sua bateria acaba antes do fim do dia.",
    "Existe um vilão que quase ninguém percebe.",
    "O brilho da tela gasta muita energia.",
    "Desligue o GPS quando não for usar.",
    "Mas e o modo avião, ajuda mesmo?",
    "Sinal fraco faz o celular procurar rede.",
    "Reduzir o brilho e o GPS resolve.",
    "Sua bateria dura o dia inteiro.",
)

STORY = (
    "O faroleiro sumiu numa noite sem vento.",
    "Só restou uma chave enferrujada no chão.",
    "O relógio antigo parou às três.",
    "Atrás dele havia um painel solto.",
)


def hostile_llm(world="nocturnal_alley"):
    """Modelo que teatraliza tudo: beco, queda, ângulo de suspense e nenhum objeto."""
    calls = []

    def llm(messages, temperature, schema):
        calls.append((messages, schema))
        stage = {
            "world": world,
            "actors": [{"id": "ana", "start_at": "center", "expression": "scared"}],
            "actions": [{"actor": "ana", "do": "kneel"}, {"actor": "ana", "do": "wave"}],
            "camera": [{"shot": "dutch_angle"}, {"shot": "fixed_cam", "handheld": True}],
            "vfx": ["rain"],
        }
        return json.dumps({scene_id: stage for scene_id in schema["properties"]})

    llm.calls = calls
    return llm


def script(lines, style, mode, worlds=None):
    scenes = [{"id": f"cena_{i + 1}", "narration": text, "step": {"key": KEYS[i]}} for i, text in enumerate(lines)]
    blueprint = {"mode": mode, **({"allowed_worlds": worlds} if worlds else {})}
    return {"scenes": scenes, "blueprint": blueprint, "style_id": style}


def stages(out):
    return [(s.get("visual_elements") or {}).get("stage") for s in out["scenes"]]


class EditorialLessons(unittest.TestCase):
    def test_only_presenter_scenes_are_staged_and_order_is_kept(self):
        llm = hostile_llm()
        out = sd.direct_batches(script(LESSON, "vox", "educativo"), llm)
        self.assertEqual([s["id"] for s in out["scenes"]], [f"cena_{i}" for i in range(1, 9)])
        self.assertEqual([i for i, stage in enumerate(stages(out)) if stage], [0, 4, 7])
        asked = {scene_id for _, schema in llm.calls for scene_id in schema["properties"]}
        self.assertEqual(asked, {"cena_1", "cena_5", "cena_8"})
        self.assertIn("comment_card", [p["kind"] for p in stages(out)[4]["props"]])

    def test_presenter_stays_in_the_studio_without_drama(self):
        out = sd.direct_batches(script(LESSON, "vox", "educativo"), hostile_llm())
        for stage in filter(None, stages(out)):
            self.assertEqual(stage["world"], "studio_paper")
            self.assertLessEqual({a["do"] for a in stage["actions"]}, set(grounding.LESSON_ACTIONS))
            self.assertLessEqual({c["shot"] for c in stage["camera"]}, set(grounding.LESSON_SHOTS))
            self.assertFalse(stage.get("vfx"))
            self.assertNotIn("scared", [a.get("expression") for a in stage["actors"]])

    def test_every_tip_gets_the_icon_of_its_own_sentence(self):
        out = sd.direct_batches(script(LESSON, "vox", "educativo"), hostile_llm())
        final = drop_unspoken_facts(apply_style_to_script(out, "vox"))
        icons = [s["visual_elements"]["icon"] for s in final["scenes"]]
        self.assertEqual(icons[2], "brightness")
        self.assertEqual(icons[3], "map_marker")
        self.assertEqual(icons[5], "signal")
        for scene, icon in zip(final["scenes"], icons):
            self.assertNotEqual(icon, "idea", scene["narration"]) if grounding.concept_icon(scene["narration"]) else None
            if icon not in ICONS:
                self.assertIn(icon, scene["visual_elements"]["icon_paths"])

    def test_icons_survive_being_normalized_again(self):
        # O pipeline normaliza o roteiro salvo outra vez antes de renderizar.
        out = sd.direct_batches(script(LESSON, "vox", "educativo"), hostile_llm())
        once = apply_style_to_script(out, "vox")
        twice = apply_style_to_script(once, "vox")
        for name in ("brightness", "map_marker", "signal"):
            self.assertIn(name, [s["visual_elements"]["icon"] for s in twice["scenes"]])
        self.assertNotEqual(resolve_icon("map_marker"), resolve_icon("map"))

    def test_every_concept_and_object_has_a_drawing(self):
        for name, _ in (*grounding._CONCEPTS, *grounding._OBJECTS):
            self.assertTrue(name in ICONS or resolve_icon(name), name)

    def test_pure_stage_lesson_stages_every_scene_calmly(self):
        out = sd.direct_batches(script(LESSON, "flat_vector", "educativo"), hostile_llm())
        self.assertTrue(all(stages(out)))
        for stage in stages(out):
            self.assertIn(stage["world"], grounding.LESSON_WORLDS)
            self.assertLessEqual({a["do"] for a in stage["actions"]}, set(grounding.LESSON_ACTIONS))


def staged(narration, actions, props=(), step="valor_1", world="room", icon=""):
    stage = {
        "world": world,
        "actors": [{"id": "ana", "role": "hero", "start_at": "center", "expression": "neutral"}],
        "actions": [{"actor": "ana", "do": do} for do in actions],
        "camera": [{"shot": "wide"}, {"shot": "closeup", "target": "ana"}],
        "props": [{"id": p, "kind": p, "x": "right"} for p in props],
    }
    return {"id": "cena_1", "narration": narration, "step": {"key": step}, "visual_elements": {"stage": stage, "icon": icon}}


class NarrationJustifiedActions(unittest.TestCase):
    CALM = "João entende que precisa manter a memória viva."

    def moves(self, narration, actions, props=()):
        stage = staged(narration, actions, props)["visual_elements"]["stage"]
        return [a["do"] for a in grounding.justify_actions(stage, narration)["actions"]]

    def test_calm_line_has_no_dramatic_action(self):
        moves = self.moves(self.CALM, ["step_back", "kneel", "shock", "answer_phone", "open_door", "inspect_prop"])
        self.assertLessEqual(set(moves), {"explain", "look_down"})

    def test_justified_actions_stay(self):
        self.assertEqual(self.moves("Com medo, ela caiu de joelhos.", ["step_back", "kneel"]), ["step_back", "kneel"])
        self.assertEqual(self.moves("O telefone tocou.", ["answer_phone"]), ["answer_phone"])
        self.assertEqual(self.moves("Ele abriu a porta.", ["open_door"], ["door"]), ["open_door"])
        self.assertEqual(self.moves("Ele achou a chave.", ["inspect_prop"], ["key"]), ["inspect_prop"])

    def test_step_back_is_never_repeated(self):
        self.assertEqual(self.moves("Um susto terrível.", ["step_back", "step_back"]), ["step_back", "explain"])

    def test_wave_in_a_neutral_line_of_a_tense_story_does_not_become_a_retreat(self):
        for narration, wanted in ((self.CALM, "explain"), ("Ela sentiu medo.", "step_back")):
            actions = [{"actor": "ana", "do": "wave"}]
            guard_tone([{"id": "ana"}], actions, narration, [], tense=True)
            self.assertEqual(actions[0]["do"], wanted)

    def test_cadence_does_not_invent_a_retreat(self):
        narration = "Na escuridão da noite ele esperou bastante tempo até o sol nascer outra vez sobre o mar."
        out = enrich_cadence(staged(narration, [])["visual_elements"]["stage"], narration)
        self.assertNotIn("step_back", [a["do"] for a in out["actions"]])

    def test_comment_card_only_on_the_objection(self):
        for step, kept in (("objecao", True), ("resultado", False)):
            stage = staged("Qual hábito ajuda?", [], ["comment_card"], step)["visual_elements"]["stage"]
            self.assertEqual(bool(grounding.drop_stray_comment(stage, "Qual hábito ajuda?", step)["props"]), kept)


class CoherenceGate(unittest.TestCase):
    def audit(self, scene, mode, style="flat_vector", worlds=("room",)):
        script_ = {"scenes": [scene], "blueprint": {"mode": mode, "allowed_worlds": list(worlds)}}
        out, issues = audit_semantic_coherence(script_, style)
        again, repeated = audit_semantic_coherence(out, style)
        self.assertEqual(repeated, [], "a segunda passada não pode achar nada")
        return out["scenes"][0]["visual_elements"], issues

    def test_repairs_a_theatrical_lesson(self):
        visual, issues = self.audit(staged("Desligue o GPS.", ["kneel"], ["comment_card"], world="nocturnal_alley", icon="idea"), "educativo")
        self.assertIn(visual["stage"]["world"], grounding.LESSON_WORLDS)
        self.assertEqual(visual["icon"], "map_marker")
        self.assertIn("map_marker", visual["icon_paths"])
        self.assertNotIn("kneel", [a["do"] for a in visual["stage"]["actions"]])
        self.assertFalse(visual["stage"].get("props"))
        self.assertTrue(issues)

    def test_lesson_loses_decorations_the_line_never_mentions(self):
        visual, _ = self.audit(staged("Ative o brilho automático.", ["explain"], ["chart"]), "educativo")
        self.assertFalse(visual["stage"].get("props"))

    def test_repairs_a_story_scene(self):
        visual, issues = self.audit(staged("Restou uma chave no chão.", ["panic"], world="studio_paper"), "historia")
        self.assertEqual(visual["stage"]["world"], "room")
        self.assertEqual([p["kind"] for p in visual["stage"]["props"]], ["key"])
        self.assertNotIn("panic", [a["do"] for a in visual["stage"]["actions"]])
        self.assertTrue(issues)

    def test_hand_written_script_is_left_alone(self):
        script_ = {"scenes": [staged("Oi.", ["kneel"])]}
        self.assertEqual(audit_semantic_coherence(script_, "flat_vector"), (script_, []))

    def test_pipeline_runs_the_gate_before_rendering(self):
        source = inspect.getsource(pipeline)
        self.assertIn('"coherence_issues": coherence_issues', source)
        gate = source.index("audit_semantic_coherence(script, style_id)")
        self.assertGreater(source.find("render_video_with_remotion(", gate), gate)


class StoryCoherence(unittest.TestCase):
    def test_coastal_story_never_gets_city_or_science_worlds(self):
        worlds = grounding.story_worlds("historia", ["nocturnal_alley", "studio_paper", "dim_corridor"], "O farol no mar. " + " ".join(STORY), ALL_WORLDS)
        self.assertEqual(worlds, ["room", "dark_reveal"])

    def test_city_story_keeps_the_model_choice(self):
        worlds = grounding.story_worlds("historia", ["nocturnal_alley", "studio_paper"], "O vigia achou o orelhão no beco.", ALL_WORLDS)
        self.assertEqual(worlds, ["nocturnal_alley"])

    def test_director_cannot_teleport_out_of_the_allowed_worlds(self):
        llm = hostile_llm("nocturnal_alley")
        out = sd.direct_batches(script(STORY, "minecraft", "historia", ["room", "dark_reveal"]), llm)
        self.assertEqual({s["world"] for s in stages(out)}, {"room"})
        for _, schema in llm.calls:
            for scene in schema["properties"].values():
                self.assertEqual(scene["properties"]["world"]["enum"], ["room", "dark_reveal"])

    def test_spoken_objects_are_on_stage_and_examined(self):
        out = sd.direct_batches(script(STORY, "minecraft", "historia", ["room"]), hostile_llm())
        for index, kind in ((1, "key"), (2, "clock"), (3, "control_panel")):
            stage = stages(out)[index]
            prop = next(p for p in stage["props"] if p["kind"] == kind)
            self.assertIn(prop["id"], [a.get("target_prop") for a in stage["actions"]], kind)

    def test_story_keeps_its_dramatic_vocabulary(self):
        out = sd.direct_batches(script(STORY, "minecraft", "historia", ["room"]), hostile_llm())
        self.assertIn("dutch_angle", [c["shot"] for c in stages(out)[0]["camera"]])

    def test_radiation_cleanup_stays_inside_the_story_worlds(self):
        scene = {"id": "cena_1", "narration": "A porta abriu.", "visual_elements": {"stage": {"world": "split_diagram"}}}
        out = drop_unspoken_facts({"scenes": [scene], "blueprint": {"allowed_worlds": ["room"]}})
        self.assertEqual(out["scenes"][0]["visual_elements"]["stage"]["world"], "room")


if __name__ == "__main__":
    unittest.main()
