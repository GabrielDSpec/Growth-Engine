"""Auto-QA de enquadramento: cada regra acusa um defeito proposital e fica quieta em cena correta."""

import json
import os
import re
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

from core.video_factory import stage_layout_qa as qa
from core.video_factory import video_qa_auditor as auditor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES = os.path.join(ROOT, "remotion_studio", "src", "styles")


def scene(actors=None, actions=(), camera=(), fx=(), headline="Distância é proteção", **visual):
    stage = {
        "world": "street", "actions": list(actions), "camera": list(camera), "fx": list(fx),
        "actors": actors or [{"id": "a", "role": "hero", "scale": 1.0, "start_at": "center_left"}, {"id": "b", "role": "short", "scale": 0.55, "start_at": "right"}],
    }
    return {"id": "c1", "start_frame": 0, "duration_frames": 120, "headline": headline, "visual_elements": {"stage": stage, **visual}}


def codes(item, vertical=True):
    return {i["code"] for i in qa.audit_scene_layout(item, vertical)}


class GeometryTests(unittest.TestCase):
    def test_valid_scenes_are_clean_in_both_formats(self):
        entering = scene(
            actors=[{"id": "a", "start_at": "center"}, {"id": "b", "start_at": "off_left"}],
            actions=[{"actor": "b", "do": "run_to", "target": "a"}, {"actor": "a", "do": "walk_to", "to": "off_right"}],
            camera=[{"shot": "wide"}, {"shot": "closeup", "target": "a"}, {"shot": "pan"}],
            fx=[{"type": "stopwatch"}, {"type": "alert_banner", "label": "Afaste-se"}],
        )
        for vertical in (True, False):
            for item in (scene(), entering, scene(fx=[{"type": "bar_graph"}, {"type": "geiger_dial"}], callout="Longe é mais seguro")):
                self.assertEqual(codes(item, vertical), set())

    def test_actor_that_never_enters(self):
        self.assertEqual(codes(scene(actors=[{"id": "a", "start_at": "center"}, {"id": "b", "start_at": "off_left"}])), {"actor_out_of_frame"})
        self.assertIn("actor_out_of_frame", codes(scene(actors=[{"id": "a", "start_at": -0.4}])))

    def test_actor_that_ends_out_of_frame(self):
        self.assertIn("actor_out_of_frame", codes(scene(actions=[{"actor": "a", "do": "walk_to", "to": 1.4}])))
        alone = [{"id": "a", "start_at": "center"}]
        self.assertIn("actor_out_of_frame", codes(scene(actors=alone, actions=[{"actor": "a", "do": "run_to", "to": "off_right"}])))

    def test_wide_shot_that_crops_the_lead(self):
        cropped = scene(actors=[{"id": "a", "start_at": 0.02}], camera=[{"shot": "wide", "zoom": 2.4}])
        self.assertIn("actor_out_of_frame", codes(cropped))

    def test_box_rules(self):
        safe = qa.screen_layout(True)["safe"]
        head = qa.Rect(480, 700, 130, 130)
        good = {"título": qa.Rect(110, 220, 860, 80), "stopwatch": qa.Rect(100, 330, 880, 230), "legenda": qa.Rect(100, 1290, 880, 200)}
        self.assertEqual(qa.find_box_issues(good, safe, head), [])
        cases = {
            "hud_outside_safe": {**good, "stopwatch": qa.Rect(40, 330, 880, 230)},
            "hud_overlap": {**good, "stopwatch": qa.Rect(100, 260, 880, 230)},
            "hud_over_head": {**good, "stopwatch": qa.Rect(100, 600, 880, 230)},
        }
        for code, boxes in cases.items():
            self.assertEqual({i["code"] for i in qa.find_box_issues(boxes, safe, head)}, {code})

    def test_endless_title(self):
        self.assertIn("title_too_small", codes(scene(headline="palavra comprida " * 22)))

    def test_malformed_stage_never_raises(self):
        broken = scene()
        broken["visual_elements"]["stage"]["actors"] = [{"start_at": "center"}]
        self.assertEqual([i["code"] for i in qa.audit_stage_layout([broken], True)["c1"]], ["layout_unreadable"])

    def test_numbers_match_the_engine(self):
        def read(*parts):
            with open(os.path.join(STYLES, *parts), encoding="utf-8") as handle:
                return handle.read()

        def table(source, name):
            body = re.search(name + r"[^=]*= \{([^}]*)\}", source).group(1)
            return {k: float(v) for k, v in re.findall(r"(\w+): ([\d.]+)", body)}

        self.assertEqual(table(read("stage", "contract.ts"), "POSITIONS"), qa.POSITIONS)
        self.assertEqual(table(read("stage", "useStage.ts"), "HUD_HEIGHT"), qa.HUD_HEIGHT)
        self.assertEqual(table(read("stage", "camera.ts"), "const ZOOM"), qa.ZOOM)
        boxes = re.findall(r"(safe|content|caption): \{ x: (\d+), y: (\d+), w: (\d+), h: (\d+) \}", read("primitives", "layout.ts"))
        self.assertEqual(len(boxes), 6)
        for (name, *numbers), vertical in zip(boxes, [True] * 3 + [False] * 3):
            self.assertEqual(tuple(map(int, numbers)), tuple(qa.screen_layout(vertical)[name]))


class FrameTests(unittest.TestCase):
    def frame(self, back=(30, 30, 30), ink=(255, 255, 255), text_at=(160, 1400), text="LEGENDA DA CENA"):
        image = np.full((1920, 1080, 3), back, np.uint8)
        cv2.putText(image, text, text_at, cv2.FONT_HERSHEY_SIMPLEX, 2.4, ink, 9, cv2.LINE_AA)
        return image

    def test_caption_contrast(self):
        self.assertGreater(qa.caption_contrast(self.frame()), 8)
        self.assertLess(qa.caption_contrast(self.frame(back=(150, 150, 150), ink=(178, 178, 178))), qa.MIN_CAPTION_CONTRAST)

    def test_gradient_is_not_mistaken_for_text(self):
        ramp = np.repeat(np.linspace(0, 255, 1080, dtype=np.uint8)[None, :, None], 1920, axis=0).repeat(3, axis=2)
        self.assertLess(qa.caption_contrast(ramp), qa.MIN_CAPTION_CONTRAST)

    def test_text_cut_at_the_safe_edge(self):
        cut = self.frame(text_at=(700, 900), text="MANCHETE")
        cv2.putText(cut, "EEEEE", (850, 700), cv2.FONT_HERSHEY_SIMPLEX, 2.4, (255, 255, 255), 9)
        cut[:, 980:] = 30
        self.assertEqual(qa.edge_cuts(cut), ["direita"])

    def test_panel_aligned_with_the_edge_is_fine(self):
        panel = self.frame()
        cv2.rectangle(panel, (100, 400), (979, 800), (240, 240, 240), -1)
        self.assertEqual(qa.edge_cuts(panel), [])

    def _audit(self, image):
        props = {
            "styleId": "vox", "fps": 30, "durationInFrames": 60, "aspectRatio": "9:16", "captions": [{"text": "olá", "start_frame": 30, "end_frame": 55}],
            "scenes": [{"id": "a", "start_frame": 0, "duration_frames": 60, "visual_elements": {}}],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "v.avi")
            writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (1080, 1920))
            for _ in range(60):
                writer.write(image)
            writer.release()
            with mock.patch.object(auditor, "auto_qa_enabled", return_value=True):
                return auditor.audit_universal_render(path, props)

    def test_whole_report_flags_and_approves(self):
        good = self._audit(self.frame())
        self.assertEqual((good["status"], good["scenes"][0]["issues"]), ("ok", []))
        bad = self._audit(self.frame(back=(150, 150, 150), ink=(178, 178, 178)))
        self.assertEqual((bad["status"], [i["code"] for i in bad["scenes"][0]["issues"]]), ("com_alerta", ["low_caption_contrast"]))

    def test_every_issue_has_a_readable_label(self):
        with open(os.path.join(ROOT, "core", "video_factory", "stage_layout_qa.py"), encoding="utf-8") as handle:
            used = set(re.findall(r'_issue\("(\w+)"', handle.read()))
        self.assertLessEqual(used, set(auditor.ISSUE_LABELS))


if __name__ == "__main__":
    unittest.main()
