"""Legendas com abreviação e pontos cegos do Auto-QA (tela preta curta, silêncio, áudio ausente)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from core.video_factory import video_qa_auditor as qa
from core.video_factory.tts_engine import _fallback_word_timings, _group_words_into_captions

ROOT = Path(__file__).resolve().parents[1]


class CaptionAbbreviationTests(unittest.TestCase):
    def test_abbreviations_and_currency_stay_with_the_next_word(self):
        for text in (
            "O Sr. Silva chegou cedo e o Dr. Lima só apareceu depois.",
            "Na Av. Paulista, o prof. Souza mora no n. 42 desde sempre.",
            "Custa R$ 2,5 milhões e a Sra. Rosa não paga, né?!",
        ):
            cues = _group_words_into_captions(_fallback_word_timings(text, 6.0), 0.0, 99.0, narration=text)
            self.assertEqual(" ".join(c["text"] for c in cues), text)
            for cue in cues:
                self.assertNotIn(cue["text"].split()[-1].lower(), {"sr.", "sra.", "dr.", "prof.", "av.", "n.", "r$"}, [c["text"] for c in cues])


FFMPEG = shutil.which("ffmpeg") or str(ROOT / "ffmpeg.exe")


@unittest.skipUnless(Path(FFMPEG).is_file(), "requer ffmpeg")
class AutoQaBlindSpotTests(unittest.TestCase):
    """Defeitos injetados num vídeo sintético: o Auto-QA precisa ver cada um, e nada num vídeo bom."""

    def _audit(self, video: str, sound: str, style: str = "vox"):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "v.mp4")
            subprocess.run(
                [FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=270x480:rate=30:duration=12",
                 "-f", "lavfi", "-i", "sine=frequency=300:duration=12", "-vf", video, "-af", sound, "-pix_fmt", "yuv420p", "-shortest", out],
                check=True, capture_output=True, timeout=120,
            )
            report = qa.audit_universal_render(out, {"fps": 30, "durationInFrames": 360, "scenes": [], "captions": [], "styleId": style, "audioSrc": "x"})
        return {i["code"] for i in report["video_issues"]}

    def test_black_stretch_and_silence_are_reported(self):
        black = "drawbox=color=black:t=fill:enable='between(t,4,6.5)'"
        self.assertEqual(self._audit(black, "volume=0:enable='between(t,7,10)'"), {"black_segment", "audio_gap"})

    def test_clean_video_and_dark_style_stay_quiet(self):
        self.assertEqual(self._audit("null", "volume=0:enable='between(t,7,7.4)'"), set())
        self.assertEqual(self._audit("drawbox=color=black:t=fill:enable='between(t,4,6.5)'", "anull", style="dan_koe"), set())


if __name__ == "__main__":
    unittest.main()
