"""Bloco 1 de assets sob demanda: ícones com movimento, balão com texto, estúdio limpo, cenário próprio e servidor com Range."""

import concurrent.futures
import http.client
import os
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from core.video_factory import grounding
from core.video_factory import remotion_renderer as renderer
from core.video_factory.stage_contract import BACKDROP_IMAGE_PATTERN, MAX_PROP_LABEL, normalize_stage
from core.video_factory.stage_layout_qa import audit_semantic_coherence
from core.video_factory.style_registry import apply_style_to_script
from core.video_factory.visual_asset_router import ICON_MOTIONS, icon_motion

SRC = Path(__file__).resolve().parents[1] / "remotion_studio" / "src"


def source(path):
    return (SRC / path).read_text(encoding="utf-8")


class IconMotion(unittest.TestCase):
    def test_each_icon_gets_its_preset(self):
        expected = {
            "map_marker": "radar", "signal": "radar", "wifi": "radar", "airplane": "fly", "rocket": "fly",
            "battery": "charge", "brightness": "glow", "fire": "glow", "phone": "ring", "clock": "tick",
            "book": "draw", "money": "draw",
        }
        for name, motion in expected.items():
            self.assertEqual(icon_motion(name), motion, name)

    def test_static_disables_motion_and_survives_renormalization(self):
        self.assertEqual(icon_motion("battery", "static"), "static")
        scene = {"id": "cena_1", "narration": "A bateria acabou.", "visual_elements": {"asset_mode": "static"}}
        once = apply_style_to_script({"scenes": [scene]}, "vox")
        twice = apply_style_to_script(once, "vox")
        self.assertEqual(twice["scenes"][0]["visual_elements"]["icon_motion"], "static")

    def test_component_implements_every_preset(self):
        code = source("styles/primitives/AnimatedIcon2D.tsx")
        listed = re.findall(r"'(\w+)'", re.search(r"ICON_MOTIONS = \[(.*?)\]", code).group(1))
        self.assertEqual(set(listed), {*ICON_MOTIONS, "draw", "static"})
        for motion in (*ICON_MOTIONS, "draw", "static"):
            self.assertIn(f"motion === '{motion}'", code)
        self.assertIn("<AnimatedIcon2D", source("styles/primitives/visuals.tsx"))


def lesson(narrations, keys):
    stage = {
        "world": "studio_paper",
        "actors": [{"id": "ana", "role": "hero", "start_at": "center"}],
        "actions": [{"actor": "ana", "do": "explain"}],
        "camera": [{"shot": "wide"}],
    }
    scenes = []
    for i, (text, key) in enumerate(zip(narrations, keys)):
        own = {**stage, **({"props": [{"kind": "comment_card"}]} if key == "objecao" else {})}
        scenes.append({"id": f"cena_{i + 1}", "narration": text, "step": {"key": key}, "visual_elements": {"stage": own}})
    return {"scenes": scenes, "blueprint": {"mode": "educativo"}}


class CommentCardAndPresenter(unittest.TestCase):
    NARRATIONS = ("Sua bateria acaba cedo.", "Entendi a dica. Mas o modo avião ajuda mesmo?", "Ative o brilho automático.")

    def audited(self):
        script, _ = audit_semantic_coherence(lesson(self.NARRATIONS, ("gancho", "objecao", "resultado")), "vox")
        return [s["visual_elements"] for s in script["scenes"]]

    def test_card_carries_the_question(self):
        card = self.audited()[1]["stage"]["props"][0]
        self.assertEqual(card["label"], "Mas o modo avião ajuda mesmo?")

    def test_presenter_does_not_cover_the_card(self):
        stage = {
            "actors": [{"id": "ana", "start_at": "center_right"}],
            "actions": [{"actor": "ana", "do": "walk_to", "to": "right"}],
            "props": [{"kind": "comment_card"}],
        }
        out = grounding.label_comment(stage, "Funciona mesmo?")
        self.assertEqual((out["actors"][0]["start_at"], out["props"][0]["x"]), ("left", "center_right"))
        self.assertEqual(out["actions"], [{"actor": "ana", "do": "explain"}])
        self.assertEqual(grounding.label_comment(out, "Funciona mesmo?"), out)

    def test_label_falls_back_to_the_headline_and_is_capped(self):
        self.assertEqual(grounding.comment_label("Sem pergunta.", "Modo avião"), "Modo avião")
        self.assertLessEqual(len(grounding.comment_label("Será " + "muito " * 30 + "longo?")), 60)

    def test_contract_sanitizes_the_label(self):
        stage = normalize_stage({"world": "room", "props": [{"kind": "comment_card", "label": "<b>Oi?</b>\n" + "x " * 80}]})
        label = stage["props"][0]["label"]
        self.assertNotRegex(label, r"[<>\n]")
        self.assertLessEqual(len(label), MAX_PROP_LABEL)

    def test_presenter_holds_the_topic_on_the_first_and_last_scene(self):
        visuals = self.audited()
        self.assertEqual(visuals[0]["stage"]["actors"][0]["prop_in_hand"], "battery")
        self.assertEqual(visuals[2]["stage"]["actors"][0]["prop_in_hand"], "brightness")
        self.assertIn("brightness", visuals[2]["icon_paths"])
        self.assertNotIn("prop_in_hand", visuals[1]["stage"]["actors"][0])

    def test_both_engines_draw_the_text(self):
        self.assertIn("text={label as string}", source("styles/stage2d/AnimatedProp2D.tsx"))
        self.assertIn("labelTexture(label", source("styles/stage3d/props/ProceduralProp3D.tsx"))


class CleanStudio(unittest.TestCase):
    def test_2d_studio_has_no_landscape(self):
        code = source("styles/stage2d/Worlds2D.tsx")
        block = code[code.index("const StudioPaper"):code.index("const WORLDS")]
        for outdoors in ("CLOUD", "sway", "skin.sky", "circlePath"):
            self.assertNotIn(outdoors, block)

    def test_3d_studios_are_indoors(self):
        themed = source("styles/stage3d/worlds/WorldSet3D.tsx")
        block = themed[themed.index("const Studio"):themed.index("\n);\n", themed.index("const Studio"))]
        for outdoors in ("Tree", "Meadow", "Sky", "Hill"):
            self.assertNotIn(outdoors, block)
        self.assertIn("world === 'studio_paper') studio(put, half)", source("styles/stage3d/worlds/WorldVoxel3D.tsx"))


class Backdrop(unittest.TestCase):
    def stage(self, image, **extra):
        losses = []
        out = normalize_stage({"world": "room", "backdrop": {"image": image, **extra}}, "", losses)
        return out.get("backdrop"), losses

    def test_local_cache_image_is_accepted_with_clean_colors(self):
        backdrop, _ = self.stage("assets/worlds_cache/farol-1.webp", floor_color="#223344", fog_color="red", prompt="farol")
        self.assertEqual(backdrop, {"image": "assets/worlds_cache/farol-1.webp", "floor_color": "#223344", "prompt": "farol"})

    def test_traversal_remote_and_other_types_are_refused(self):
        for image in (
            "assets/worlds_cache/../../secret.png", "../assets/worlds_cache/a.png", "/assets/worlds_cache/a.png",
            "https://x.com/a.png", "assets/worlds_cache\\a.png", "assets/cast/a.png", "assets/worlds_cache/a.svg",
            "assets/worlds_cache/a.png\n",
        ):
            backdrop, losses = self.stage(image)
            self.assertIsNone(backdrop, image)
            self.assertTrue(losses, image)

    def test_typescript_contract_uses_the_same_pattern(self):
        written = re.search(r"BACKDROP_IMAGE_PATTERN = /\^(.*)\$/;", source("styles/stage/contract.ts")).group(1)
        self.assertEqual(written.replace("\\/", "/"), BACKDROP_IMAGE_PATTERN)

    def test_only_the_2d_stage_paints_it(self):
        self.assertIn("staticFile(backdrop.image)", source("styles/stage2d/Stage2DEngine.tsx"))
        self.assertNotIn("backdrop", source("styles/stage3d/Stage3D.tsx"))


class AssetServer(unittest.TestCase):
    DATA = bytes(range(256)) * 4096

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Path(folder.name, "narration_full.wav").write_bytes(self.DATA)
        server = renderer._LocalAssetServer(folder.name)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        self.port = urlsplit(server.base_url).port

    def get(self, byte_range=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request("GET", "/narration_full.wav", headers={"Range": byte_range} if byte_range else {})
            answer = connection.getresponse()
            return answer.status, dict(answer.getheaders()), answer.read()
        finally:
            connection.close()

    def test_full_download_announces_ranges(self):
        status, headers, body = self.get()
        self.assertEqual((status, body), (200, self.DATA))
        self.assertEqual(headers["Accept-Ranges"], "bytes")

    def test_ranges_return_partial_content_with_exact_length(self):
        size = len(self.DATA)
        for asked, start, end in (("bytes=100-199", 100, 199), (f"bytes={size - 10}-", size - 10, size - 1), ("bytes=-5", size - 5, size - 1)):
            status, headers, body = self.get(asked)
            self.assertEqual(status, 206, asked)
            self.assertEqual(headers["Content-Range"], f"bytes {start}-{end}/{size}")
            self.assertEqual(int(headers["Content-Length"]), end - start + 1)
            self.assertEqual(body, self.DATA[start:end + 1])

    def test_range_past_the_end_is_refused(self):
        status, headers, _ = self.get(f"bytes={len(self.DATA)}-")
        self.assertEqual(status, 416)
        self.assertEqual(headers["Content-Range"], f"bytes */{len(self.DATA)}")

    def test_concurrent_downloads_survive_an_aborted_one(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        connection.request("GET", "/narration_full.wav")
        connection.getresponse().read(10)
        connection.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            results = list(pool.map(lambda _: self.get(), range(48)))
        self.assertTrue(all(status == 200 and body == self.DATA for status, _, body in results))


if __name__ == "__main__":
    unittest.main()
