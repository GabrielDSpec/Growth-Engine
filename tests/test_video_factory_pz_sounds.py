"""Testes do extrator/catalogador de sons oficiais do Project Zomboid e integração no SFX."""

import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.video_factory import pz_pack_reader, pz_sound_catalog, sfx_organizer


def _build_synthetic_fsb5_bank(path: Path, sample_names, mode: int = 2) -> None:
    """Cria um banco binário FSB5 sintético válido para testar parser + fatiador."""
    num_s = len(sample_names)
    # Name table: uint32 offsets + null-terminated UTF-8 strings
    str_blob = bytearray()
    offsets = []
    base_off = 4 * num_s
    for nm in sample_names:
        offsets.append(base_off + len(str_blob))
        str_blob += nm.encode("utf-8") + b"\x00"
    nt_bytes = b"".join(struct.pack("<I", o) for o in offsets) + bytes(str_blob)

    # Sample data: cada sample ocupa 32 bytes (múltiplo de stride=16)
    data_chunks = [bytes([i + 1]) * 32 for i in range(num_s)]
    data_bytes = b"".join(data_chunks)

    # Sample headers: uint64 (bit 0=0, freq_idx=5, ch=0, raw_off_28=offset//16, num_pcm=16)
    sh_bytes = bytearray()
    for i in range(num_s):
        raw_off = (i * 32) // 16
        hdr_u64 = (0) | (5 << 1) | (0 << 5) | (raw_off << 6) | (16 << 34)
        sh_bytes += struct.pack("<Q", hdr_u64)

    fsb_hdr = (
        struct.pack("<4sIIIIII", b"FSB5", 1, num_s, len(sh_bytes), len(nt_bytes), len(data_bytes), mode)
        + b"\x00" * 32
    )
    prefix = b"RIFFFAKEBANKDATA"
    path.write_bytes(prefix + fsb_hdr + bytes(sh_bytes) + nt_bytes + data_bytes)


class TestPzSoundCatalogAndSfx(unittest.TestCase):
    def test_fsb5_parser_and_slicer(self):
        with tempfile.TemporaryDirectory() as tmp:
            bank = Path(tmp) / "TestSound.bank"
            names = ["Zombie_Groan_01", "Fire_Crackle_01", "Window_Open_01"]
            _build_synthetic_fsb5_bank(bank, names, mode=2)

            blocks = pz_sound_catalog.parse_fsb5_bank(str(bank))
            self.assertEqual(len(blocks), 1)
            blk = blocks[0]
            self.assertTrue(blk["ffmpeg_supported"])
            self.assertEqual([s["name"] for s in blk["samples"]], names)
            self.assertEqual(blk["stride"], 16)

            out_fsb = Path(tmp) / "sliced.fsb"
            ok = pz_sound_catalog.slice_fsb5_sample(str(bank), blk, 1, str(out_fsb))
            self.assertTrue(ok)
            sliced = out_fsb.read_bytes()
            self.assertEqual(sliced[:4], b"FSB5")
            # numSamples deve ser 1 no header reconstruído
            _m, _ver, num_s, sh_sz, nt_sz, d_sz, mode = struct.unpack_from("<4sIIIIII", sliced, 0)
            self.assertEqual(num_s, 1)
            self.assertEqual(nt_sz, 0)
            self.assertEqual(d_sz, 32)
            self.assertEqual(mode, 2)
            # payload do sample 1 = bytes([2]) * 32
            self.assertEqual(sliced[60 + sh_sz:], bytes([2]) * 32)

            # Banco de música deve ser sempre ignorado
            music_bank = Path(tmp) / "ZomboidMusic.bank"
            _build_synthetic_fsb5_bank(music_bank, ["Music_Track_01"], mode=2)
            self.assertEqual(pz_sound_catalog.parse_fsb5_bank(str(music_bank)), [])

    def test_classify_pz_sound_name(self):
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("PZ_MaleZombie_01.wav"), "pz_zombie")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("oldSounds/zombie_agg02.ogg"), "pz_zombie")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("PZ_Fire.wav"), "pz_fire")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("campfire.ogg"), "pz_fire")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("windowopen.ogg"), "pz_window_door")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("smashwindow.ogg"), "pz_window_door")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("JumpScare_01.wav"), "pz_jumpscare")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("heart.wav"), "pz_jumpscare")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("HeavyRainFall.ogg"), "pz_rain_ambience")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("PZ_WoodFoot_03.wav"), "pz_footstep")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("PZ_OpenBag.wav"), "pz_loot_item")
        self.assertEqual(pz_sound_catalog.classify_pz_sound_name("PZ_Switch.wav"), "pz_ui")
        # Exclui armas e carros
        self.assertIsNone(pz_sound_catalog.classify_pz_sound_name("stormy9mmFire.wav"))
        self.assertIsNone(pz_sound_catalog.classify_pz_sound_name("car/04.wav"))
        self.assertIsNone(pz_sound_catalog.classify_pz_sound_name("newCar/zb_car_idle.wav"))

    def test_pick_sfx_prefers_pz_catalog_limits_jumpscare_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            def _make_ogg(rel, dur=0.9):
                p = Path(tmp) / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"OggSfake")
                return {"id": rel, "name": p.stem, "path": str(p), "duration_sec": dur}

            pz_cat = {
                "total": 6,
                "categories": {
                    "pz_zombie": [_make_ogg("pz/z1.ogg", 1.1)],
                    "pz_jumpscare": [_make_ogg("pz/js1.ogg", 0.8)],
                    "pz_fire": [_make_ogg("pz/fire.ogg", 1.5)],
                    "pz_window_door": [_make_ogg("pz/win.ogg", 0.7)],
                    "pz_loot_item": [_make_ogg("pz/bag.ogg", 0.6)],
                    "pz_footstep": [_make_ogg("pz/step.ogg", 0.4)],
                    "pz_ui": [_make_ogg("pz/ui.ogg", 0.25)],
                    "pz_rain_ambience": [_make_ogg("pz/rain.ogg", 10.0)],
                },
            }
            # Corrige campo category nos itens fake
            for c_key, arr in pz_cat["categories"].items():
                for it in arr:
                    it["category"] = c_key

            scenes = [
                {
                    "id": "1",
                    "start_frame": 0,
                    "duration_frames": 90,
                    "moodles": ["panic"],
                    "zombie_count": 1,
                    "director": {"weather": "rain_night", "hazard_state": "none", "character_action": "idle_alert", "hand_item": "none"},
                },
                {
                    "id": "2",
                    "start_frame": 90,
                    "duration_frames": 90,
                    "moodles": ["bleeding"],
                    "zombie_count": 1,
                    "director": {"weather": "rain_night", "hazard_state": "fire_small", "character_action": "idle_alert", "hand_item": "none"},
                },
                {
                    "id": "3",
                    "start_frame": 180,
                    "duration_frames": 90,
                    "moodles": [],
                    "zombie_count": 0,
                    "director": {"weather": "rain_night", "hazard_state": "fire_small", "character_action": "idle_alert", "hand_item": "none"},
                },
                {
                    "id": "4",
                    "start_frame": 270,
                    "duration_frames": 90,
                    "moodles": [],
                    "zombie_count": 0,
                    "director": {"weather": "rain_night", "hazard_state": "none", "character_action": "climb_window", "hand_item": "none"},
                },
            ]
            events = sfx_organizer.pick_sfx_for_video(
                scenes=scenes,
                fps=30,
                template_type="pz_3d_isometric",
                sfx_dir=tmp,
                scene_mode="pz_cutscene",
                pz_catalog=pz_cat,
                total_duration_frames=360,
            )
            cats = [e["category"] for e in events]
            self.assertEqual(cats.count("pz_rain_ambience"), 1)
            self.assertEqual(cats.count("pz_jumpscare"), 1)  # máximo 1 jumpscare no vídeo inteiro!
            self.assertIn("pz_zombie", cats)
            self.assertIn("pz_fire", cats)
            self.assertIn("pz_window_door", cats)

            amb_ev = next(e for e in events if e["category"] == "pz_rain_ambience")
            self.assertLessEqual(amb_ev["volume"], 0.06)
            punctual = [e for e in events if e["category"] != "pz_rain_ambience"]
            self.assertEqual(len(punctual), 4)
            for ev in punctual:
                self.assertLessEqual(ev["volume"], 0.18)
                self.assertGreaterEqual(ev["volume"], 0.12)

            # Fallback limpo para sfx_dir quando catálogo PZ estiver vazio
            fb_whoosh = Path(tmp) / "whoosh" / "whoosh_01.wav"
            fb_whoosh.parent.mkdir(parents=True, exist_ok=True)
            fb_whoosh.write_bytes(b"RIFFdata")
            with open(Path(tmp) / "sfx_index.json", "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "target_dir": tmp,
                        "items": [
                            {
                                "rel_path": "whoosh/whoosh_01.wav",
                                "category": "whoosh",
                                "clean_name": "whoosh_01",
                                "tags": ["whoosh"],
                                "duration_sec": 0.6,
                            }
                        ],
                    },
                    fh,
                )
            fb_scenes = [
                {"id": "1", "start_frame": 0, "duration_frames": 90, "moodles": [], "director": {"hazard_state": "none", "character_action": "idle_alert", "hand_item": "none"}},
                {"id": "2", "start_frame": 90, "duration_frames": 90, "moodles": [], "director": {"hazard_state": "none", "character_action": "idle_alert", "hand_item": "none"}},
            ]
            fb_events = sfx_organizer.pick_sfx_for_video(
                scenes=fb_scenes,
                fps=30,
                template_type="pz_3d_isometric",
                sfx_dir=tmp,
                scene_mode="pz_cutscene",
                pz_catalog={"total": 0, "categories": {}},
                total_duration_frames=180,
            )
            self.assertEqual([e["category"] for e in fb_events], ["whoosh"])

    def test_get_pz_status_exposes_pz_sounds_count(self):
        with patch.object(pz_sound_catalog, "load_pz_sound_catalog", return_value={"total": 42}):
            st = pz_pack_reader.get_pz_status(game_dir="", cache_dir=tempfile.gettempdir())
        self.assertEqual(st.get("pz_sounds_count"), 42)


if __name__ == "__main__":
    unittest.main()
