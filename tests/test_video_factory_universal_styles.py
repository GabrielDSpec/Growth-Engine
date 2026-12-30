"""StyleRegistry universal: famílias, roteiro, props 9:16/16:9, estilo por canal/job e Auto-QA do vídeo final."""

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from core.video_factory import checkpoints, dna_guard, pipeline, remotion_renderer, script_generator, script_guard
from core.video_factory import storage, style_registry as sr
from core.video_factory import video_qa_auditor as qa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUDIO = os.path.join(ROOT, "remotion_studio")
FAMILIES = {"editorial_collage", "board_lineart", "character_2d", "data_maps_hud", "webgl_3d", "cinema_abstract"}
PILOTS = {"vox", "dan_koe", "whiteboard", "stick_figure", "graph", "ps2", "hologram_hud"}
T = sr.UNIVERSAL_TEMPLATE_ID


def _read(*parts):
    with open(os.path.join(STUDIO, *parts), encoding="utf-8") as handle:
        return handle.read()


def _script(**extra):
    return {
        "title": "Atenção",
        "scenes": [
            {
                "id": "a",
                "narration": "Passamos 143 minutos por dia nas redes e só 16 lendo.",
                "headline": "Sua atenção vale mais",
                "visual_elements": {
                    "chart_points": [{"label": "Redes", "value": "143", "unit": "min"}, {"label": "Leitura", "value": 16}],
                    "character_pose": "voar",
                    "highlight_words": ["atenção"],
                },
            },
            {"id": "b", "narration": "Tudo começou na praça central da cidade.", "headline": "O começo", "visual_elements": {"map_focus": "Praça central"}},
        ],
        **extra,
    }


def _tts(n=2):
    return {
        "total_duration_sec": 4.0 * n,
        "scenes_timing": [{"start_sec": 4.0 * i, "duration_sec": 4.0} for i in range(n)],
        "captions": [{"text": "olá mundo", "start_sec": 0.2, "end_sec": 1.0, "words": []}],
    }


class RegistryTests(unittest.TestCase):
    def test_six_families_cover_every_style(self):
        families = sr.list_families()
        self.assertEqual({f["id"] for f in families}, FAMILIES)
        self.assertTrue(all(f["styles"] for f in families))
        self.assertEqual(sum(len(f["styles"]) for f in families), len(sr.list_styles()))
        self.assertEqual({s["id"] for s in sr.list_styles() if s["pilot"]}, PILOTS)

    def test_styles_are_declarative_and_supported_by_the_studio(self):
        engines = set(re.findall(r"^  (\w+): \w+Engine,$", _read("src", "compositions", "UniversalStyleVideo.tsx"), re.M))
        fonts = _read("src", "styles", "primitives", "fonts.ts")
        textures = _read("src", "styles", "primitives", "Background.tsx")
        for style in sr.list_styles():
            with self.subTest(style=style["id"]):
                self.assertIn(style["engine"], engines)
                self.assertEqual(set(style["palette"]), {"bg", "surface", "ink", "accent", "accent2", "muted"})
                for color in style["palette"].values():
                    self.assertRegex(color, r"^#[0-9A-Fa-f]{6}$")
                for font in style["fonts"].values():
                    self.assertRegex(fonts, rf"\b'?{re.escape(font)}'?: '")
                if style["texture"] != "none":
                    self.assertIn(f"'{style['texture']}'", textures)

    def test_poses_icons_and_fonts_match_the_studio(self):
        icons = re.findall(r"^  (\w+): 'M", _read("src", "styles", "primitives", "icons.ts"), re.M)
        self.assertEqual(set(icons), set(sr.ICONS))
        poses = re.findall(r"^  (\w+): \{ lean", _read("src", "styles", "engines", "rig.tsx"), re.M)
        self.assertEqual({*poses, "walk", "run"}, set(sr.CHARACTER_POSES))
        for name in re.findall(r"'([\w-]+\.woff2)'", _read("src", "styles", "primitives", "fonts.ts")):
            self.assertTrue(os.path.isfile(os.path.join(STUDIO, "public", "fonts", name)), name)

    def test_style_resolution(self):
        self.assertEqual(sr.resolve_style_id("nao_existe", "", "PS2"), "ps2")
        self.assertEqual(sr.resolve_style_id(None), sr.default_style_id())
        self.assertEqual(sr.normalize_style_id(""), "")
        with self.assertRaises(ValueError):
            sr.normalize_style_id("nao_existe")


class ScriptTests(unittest.TestCase):
    def test_visual_elements_are_normalized_without_inventing_data(self):
        first, second = (sr.normalize_visual_elements(s) for s in _script()["scenes"])
        self.assertEqual([p["value"] for p in first["chart_points"]], [143.0, 16.0])
        self.assertEqual(first["character_pose"], "")
        self.assertIsNone(first["metric"])
        self.assertEqual(second["map_focus"]["label"], "Praça central")
        self.assertEqual(second["chart_points"], [])
        self.assertIsNone(second["metric"])

    def test_bad_llm_values_are_dropped(self):
        ve = sr.normalize_visual_elements({
            "headline": "Teste", "narration": "Sem número.",
            "visual_elements": {"metric": {"value": "none"}, "map_focus": {"label": "null"}, "callout": None,
                                "chart_points": [{"label": "A", "value": "muito"}, {"label": "B", "value": "nan"}, "x"]},
        })
        self.assertEqual((ve["metric"], ve["map_focus"], ve["chart_points"], ve["callout"]), (None, None, [], ""))

    def test_single_point_becomes_metric(self):
        ve = sr.normalize_visual_elements({"headline": "x", "visual_elements": {"chart_points": [{"label": "Alta", "value": 12.5, "unit": "%"}]}})
        self.assertEqual(ve["metric"], {"value": "12,5%", "label": "Alta"})
        self.assertEqual(ve["chart_points"], [])

    def test_normalize_and_validate_keep_style_and_elements(self):
        checked = script_guard.validate_script(_script(style_id="graph"), video_format="short_9_16", template_type=T)
        script = script_generator.normalize_script(checked["sanitized_script"], template_type=T, video_format="short_9_16")
        self.assertEqual((script["style_id"], script["family_id"]), ("graph", "data_maps_hud"))
        self.assertEqual(len(script["scenes"][0]["visual_elements"]["chart_points"]), 2)

    def test_other_templates_are_untouched(self):
        script = script_generator.normalize_script(_script(), template_type="dna_2d")
        self.assertNotIn("style_id", script)

    def test_llm_prompt_uses_universal_schema(self):
        seen = []

        def fake_llm(messages, **_kwargs):
            seen.append(messages[-1]["content"])
            return json.dumps(_script(), ensure_ascii=False)

        channel = {"id": 1, "nome": "Canal", "slug": "", "formato": "9:16", "dna_config_json": '{"style_id": "whiteboard"}'}
        with mock.patch.object(script_generator, "call_llm_chat", side_effect=fake_llm), mock.patch.object(
            script_generator, "list_topic_history", return_value=[]
        ):
            script = script_generator.generate_script(channel, "Atenção", template_type=T, video_format="short_9_16")
        self.assertEqual(script["style_id"], "whiteboard")
        for field in ("headline", "metric", "chart_points", "map_focus", "character_pose", "callout", "highlight_words"):
            self.assertIn(f'"{field}"', seen[0])
        self.assertNotIn("room_id", seen[0])

    def test_demo_script(self):
        script = script_generator.build_demo_script({"nome": "C", "style_id": "ps2"}, "Foco", T, "short_9_16")
        self.assertEqual(script["style_id"], "ps2")
        self.assertTrue(script_guard.validate_script(script, "short_9_16", template_type=T)["valid"])


class RenderPropsTests(unittest.TestCase):
    def _props(self, video_format, style_id="ps2"):
        script = script_generator.normalize_script(_script(style_id=style_id), template_type=T, video_format=video_format)
        return remotion_renderer.build_remotion_props({"nome": "C"}, script, _tts(), "http://x/a.wav", video_format=video_format)

    def test_props_for_both_aspect_ratios(self):
        for video_format, aspect in (("short_9_16", "9:16"), ("long_16_9", "16:9")):
            with self.subTest(aspect=aspect):
                props = self._props(video_format)
                self.assertEqual((props["aspectRatio"], props["styleId"], props["familyId"]), (aspect, "ps2", "webgl_3d"))
                self.assertFalse(props["showSafeArea"])
                self.assertEqual(len(props["scenes"][0]["visual_elements"]["chart_points"]), 2)
                self.assertEqual(sum(s["duration_frames"] for s in props["scenes"]), props["durationInFrames"])

    def test_safe_area_debug_env(self):
        with mock.patch.dict(os.environ, {"VF_SHOW_SAFE_AREA": "1"}):
            self.assertTrue(self._props("short_9_16")["showSafeArea"])

    def test_cloud_env_controls_cli(self):
        env = {"VF_REMOTION_GL": "egl", "VF_REMOTION_CONCURRENCY": "4", "VF_REMOTION_BROWSER": "/usr/bin/chromium"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(remotion_renderer.primary_gl_renderer(), "egl")
            self.assertEqual(remotion_renderer._remotion_concurrency(), 4)
            self.assertEqual(remotion_renderer._browser_args(), ["--browser-executable=/usr/bin/chromium"])

    def test_fingerprint_changes_with_style_only_when_present(self):
        base = {"scenes": [], "title": "x"}
        fp = [checkpoints.compute_render_fingerprint(s, "", T, "short_9_16") for s in (base, {**base, "style_id": "vox"}, {**base, "style_id": "ps2"})]
        self.assertEqual(len(set(fp)), 3)

    def test_cover_is_a_clean_still_of_the_composition(self):
        for video_format, scaled in (("short_9_16", False), ("long_16_9", True)):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                remotion_renderer, "_run_remotion_still_cli", return_value=(True, "")
            ) as still:
                self.assertTrue(remotion_renderer._render_universal_cover(self._props(video_format), os.path.join(tmp, "c.jpg"), "angle"))
                with open(os.path.join(tmp, "cover_props.json"), encoding="utf-8") as handle:
                    self.assertEqual(json.load(handle)["captions"], [])
                args = still.call_args.kwargs["extra_args"]
                self.assertIn("--frame=108", args)
                self.assertEqual(any(a.startswith("--scale=") for a in args), scaled)


class ChannelAndJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"VF_RENDER_DIR": self.tmp.name})
        self.env.start()
        self.channel_id = storage.create_channel(nome="Canal Estilos Teste", formato="9:16", default_template=T, style_id="dan_koe")
        self.jobs = []

    def tearDown(self):
        for job_id in self.jobs:
            storage.delete_video_job(job_id)
        storage.delete_channel(self.channel_id)
        self.env.stop()
        self.tmp.cleanup()

    def _start(self, **kwargs):
        with mock.patch.object(pipeline, "_run_video_pipeline_worker"):
            job_id = pipeline.start_video_production(self.channel_id, "Foco", sync=True, **kwargs)
        self.jobs.append(job_id)
        return storage.enrich_video_job(storage.get_video_job(job_id))

    def test_channel_style_round_trip(self):
        channel = storage.get_channel(self.channel_id, enriched=True)
        self.assertEqual((channel["style_id"], channel["default_template"]), ("dan_koe", T))
        self.assertEqual(storage.update_channel(self.channel_id, style_id="ps2") and storage.get_channel(self.channel_id, enriched=True)["style_id"], "ps2")
        with self.assertRaises(ValueError):
            storage.update_channel(self.channel_id, style_id="nao_existe")
        self.assertIn("style_id", dna_guard.PRESERVED_CHANNEL_KEYS)

    def test_job_style_priority(self):
        self.assertEqual(self._start(template_type=T)["style_id"], "dan_koe")
        self.assertEqual(self._start(template_type=T, roteiro_manual=_script(style_id="graph"))["style_id"], "graph")
        self.assertEqual(self._start(template_type=T, style_id="vox", roteiro_manual=_script(style_id="graph"))["style_id"], "vox")
        self.assertEqual(self._start(template_type="dna_2d")["style_id"], "")
        with self.assertRaises(ValueError):
            self._start(template_type=T, style_id="nao_existe")

    def test_worker_renders_with_job_style(self):
        """Pipeline inteira com TTS, mixagem e render simulados: o estilo do job chega ao renderizador."""
        rendered = {}

        def fake_render(**kwargs):
            rendered.update(kwargs)
            raise ValueError("fim do teste")

        audio = os.path.join(self.tmp.name, "a.wav")
        with open(audio, "wb") as handle:
            handle.write(b"x")
        tts = {**_tts(), "audio_path": audio, "scene_hashes": []}
        with mock.patch.object(pipeline, "synthesize_script_audio", return_value=tts), mock.patch.object(
            pipeline, "mix_and_normalize_audio", return_value={"audio_path": audio, "duration_sec": 8.0, "bgm_used": "", "normalized_lufs": -14}
        ), mock.patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render):
            job_id = pipeline.start_video_production(self.channel_id, "Foco", template_type=T, style_id="hologram_hud", modo_teste_rapido=True, sync=True)
        self.jobs.append(job_id)
        self.assertEqual(rendered.get("composition_id"), "UniversalStyleVideo", storage.get_video_job(job_id)["erro"])
        self.assertEqual(rendered["script"]["style_id"], "hologram_hud")
        self.assertTrue(all(s["visual_elements"]["icon"] for s in rendered["script"]["scenes"]))


class FinalVideoQaTests(unittest.TestCase):
    PROPS = {
        "styleId": "vox", "fps": 30, "durationInFrames": 600, "captions": [{"text": "olá"}],
        "scenes": [{"id": "a", "start_frame": 0, "duration_frames": 300}, {"id": "b", "start_frame": 300, "duration_frames": 300}],
    }

    def _audit(self, black=0.0, frozen=(), duration=20.0, style="vox"):
        telemetry = {"duration_s": duration, "defects": {"black_frame_ratio": black, "frozen_segments": list(frozen)}}
        with mock.patch.object(qa, "analyze_video", return_value=telemetry), mock.patch.object(qa, "compact_telemetry", return_value={}):
            return qa.audit_universal_render("x.mp4", {**self.PROPS, "styleId": style})

    def test_clean_video(self):
        report = self._audit()
        self.assertEqual((report["status"], report["scenes_audited"], report["scenes_with_issues"]), ("ok", 2, 0))

    def test_defects_are_assigned(self):
        report = self._audit(black=0.6, frozen=[{"start_s": 11.0, "end_s": 19.0, "duration_s": 8.0}], duration=10.0)
        self.assertEqual({i["code"] for i in report["video_issues"]}, {"black_screen", "short_video"})
        self.assertEqual([r["status"] for r in report["scenes"]], ["ok", "com_alerta"])

    def test_dark_style_is_not_a_black_screen(self):
        self.assertEqual(self._audit(black=0.6, style="dan_koe")["status"], "ok")

    def test_unreadable_video_never_raises(self):
        self.assertEqual(qa.audit_universal_render("nao_existe.mp4", self.PROPS)["status"], "erro")


class EditorialMotionTests(unittest.TestCase):
    """Bloco 2: estilos sem palco também têm câmera, traço e dados guiados pela fala."""

    STYLES = os.path.join(ROOT, "remotion_studio", "src", "styles")

    def _read(self, *parts):
        with open(os.path.join(self.STYLES, *parts), encoding="utf-8") as handle:
            return handle.read()

    def test_whiteboard_hand_follows_the_real_stroke_tip(self):
        self.assertIn("getPointAtLength", self._read("primitives", "Mark.tsx"))
        board = self._read("engines", "Board.tsx")
        for part in ("<WritingHand tips={tips}", "<Doodles", "<MindMap", "const tips: Tip[] = [];"):
            self.assertIn(part, board)

    def test_every_script_icon_has_a_doodle_scene(self):
        doodles = self._read("engines", "Doodles.tsx")
        used = set(re.findall(r"'(\w+)'", " ".join(re.findall(r"icons: \[([^\]]+)\]", doodles))))
        icons = set(re.findall(r"^  (\w+):", self._read("primitives", "icons.ts"), re.M))
        self.assertTrue(used)
        self.assertLessEqual(used, icons)

    def test_motion_is_driven_by_the_spoken_words(self):
        for engine, cue in (("MindMap", "cueFrames"), ("Collage", "spokenAt"), ("Data", "cueFrames")):
            self.assertIn(cue, self._read("engines", f"{engine}.tsx"), engine)
        for engine in ("Collage", "Cinema"):
            self.assertRegex(self._read("engines", f"{engine}.tsx"), r"(layer|plane)\(0?\.?\d", engine)

    def test_new_code_is_a_pure_function_of_the_frame(self):
        banned = re.compile(r"Math\.random|Date\.now|new Date|performance\.now|useState|useFrame|setTimeout|useEffect")
        for path in ("engines/Board.tsx", "engines/Doodles.tsx", "engines/MindMap.tsx", "engines/Collage.tsx", "engines/Data.tsx", "engines/Cinema.tsx", "primitives/cues.ts", "primitives/WritingHand.tsx", "primitives/Mark.tsx"):
            self.assertIsNone(banned.search(self._read(*path.split("/"))), path)


class RoutesAndUiTests(unittest.TestCase):
    def test_styles_route(self):
        from core.video_factory import routes

        handler = mock.MagicMock()
        self.assertTrue(routes.handle_video_factory_request(handler, "GET", "/api/video-factory/styles", {}))
        payload = handler._send_json.call_args.args[0]
        self.assertEqual({f["id"] for f in payload["families"]}, FAMILIES)

    def test_ui_groups_styles_without_html_injection(self):
        with open(os.path.join(ROOT, "frontend", "video_factory.js"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("optgroup", source)
        self.assertEqual(source.count("buildStyleSelect({"), 4)
        self.assertNotIn("innerHTML", source)


if __name__ == "__main__":
    unittest.main()
