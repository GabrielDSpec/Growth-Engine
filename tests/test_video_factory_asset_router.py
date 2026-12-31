"""Roteador de animação contextual, Lottie local, estados de `AnimatedProp2D/3D` e legendas por pontuação."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from core.video_factory import prop_names as pn
from core.video_factory import stage_contract as sc
from core.video_factory import tts_engine as tts
from core.video_factory import visual_asset_router as router

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
STYLES = STUDIO / "src" / "styles"
HAS_STUDIO = bool(shutil.which("node")) and (STUDIO / "node_modules" / "typescript").is_dir()
REQUIRED = {"ringing_phone", "alert_pulse", "attention_arrow", "fire_spark", "sound_waves", "ticking_clock", "result_check", "chat_bubble"}


def source(*parts):
    return STYLES.joinpath(*parts).read_text(encoding="utf-8")


class RouterTests(unittest.TestCase):
    def test_context_picks_animated_or_static_and_override_wins(self):
        for context in router.LIVE_CONTEXTS:
            self.assertEqual(router.route_asset("payphone", context)["mode"], "animated", context)
        for context in router.STATIC_CONTEXTS:
            route = router.route_asset("payphone", context)
            self.assertEqual((route["mode"], route["renderer"], route["lottie"]), ("static", "iconify", ""), context)
        self.assertEqual(router.route_asset("payphone", "stage_prop", "static")["renderer"], "iconify")
        self.assertEqual(router.route_asset("relogio", "badge", "animated")["lottie"], "ticking_clock")
        self.assertEqual(router.route_asset("aviso", "alert")["lottie"], "alert_pulse")
        self.assertEqual(router.route_asset("chair", "stage_prop", glb="assets/props_cache/a.glb")["renderer"], "glb")

    def test_anim_comes_from_actions_then_narration_then_kind(self):
        answer = [{"do": "answer_phone", "target_prop": "p"}]
        self.assertEqual(router.prop_anim("payphone", "p", answer), "ringing")
        self.assertEqual(router.prop_anim("payphone", "p", [], "De repente, o telefone tocou."), "ringing")
        self.assertEqual(router.prop_anim("payphone", "p", [], "Ele passou pelo orelhão."), "idle")
        self.assertEqual(router.prop_anim("door", "d", [{"do": "open_door", "target_prop": "d"}]), "opening")
        self.assertEqual(router.prop_anim("door", "d", [], "A porta se abriu sozinha."), "opening")
        self.assertEqual([router.prop_anim(k) for k in ("tv", "lamp", "vhs_tape", "clock", "radio", "chair")], ["flickering", "flickering", "spinning", "swaying", "pulsing", "idle"])
        self.assertEqual(router.route_asset("payphone", "stage_prop")["lottie"], "")

    def test_stage_contract_stamps_anim_and_stays_idempotent(self):
        stage = sc.normalize_stage({
            "actors": [{"id": "a", "start_at": "left"}], "actions": [{"actor": "a", "do": "answer_phone"}],
            "props": [{"kind": "orelhão"}, {"kind": "crt_tv"}, {"kind": "cadeira"}, {"kind": "lamp", "asset_mode": "static", "anim": "flickering"}],
        }, "O telefone toca.")
        by_kind = {p["kind"]: p for p in stage["props"]}
        self.assertEqual((by_kind["payphone"]["anim"], by_kind["tv"]["anim"]), ("ringing", "flickering"))
        self.assertNotIn("anim", by_kind["chair"])
        self.assertNotIn("anim", by_kind["lamp"])
        self.assertEqual(sc.normalize_stage(stage, "O telefone toca."), stage)
        chosen = sc.normalize_stage({"props": [{"kind": "tv", "anim": "swaying"}, {"kind": "radio", "anim": "explodindo"}]}, "")
        self.assertEqual([p["anim"] for p in chosen["props"]], ["swaying", "pulsing"])
        for name in ("relógio", "fogueira", "comentário"):
            self.assertIn(pn.canonical_prop(name), pn.PROP_KINDS)

    def test_anim_ids_match_the_studio(self):
        block = re.search(r"STAGE_PROP_ANIMS = \[(.*?)\] as const", source("stage", "contract.ts"), re.S).group(1)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", block)), router.STAGE_PROP_ANIMS)
        spec = re.search(r"interface StagePropSpec \{(.*?)\n\}", (STUDIO / "src" / "types.ts").read_text(encoding="utf-8"), re.S).group(1)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", re.search(r"anim\?: ([^;]+);", spec).group(1))), router.STAGE_PROP_ANIMS)


class LottieAssetTests(unittest.TestCase):
    def test_manifest_resolves_offline_to_light_valid_files(self):
        manifest = router.lottie_manifest()
        self.assertLessEqual(REQUIRED, set(manifest))
        for lottie_id, entry in manifest.items():
            path = router.lottie_file(lottie_id)
            self.assertIsNotNone(path, lottie_id)
            self.assertLess(path.stat().st_size, 20_000)
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            self.assertTrue(data["layers"] and data["op"] > data["ip"] and data["fr"] == 30, lottie_id)
            self.assertEqual(data["assets"], [])
            self.assertNotRegex(raw, r'https?://|"x":"')
            self.assertTrue(entry["keywords"], lottie_id)
            self.assertIn(f"{lottie_id}: ", source("stage2d", "LottieMark.tsx"))

    def test_keywords_and_kinds_find_the_animation(self):
        for name, expected in (("orelhão", "ringing_phone"), ("fogo", "fire_spark"), ("rádio", "sound_waves"), ("tempo", "ticking_clock"), ("comentário", "chat_bubble"), ("atenção", "attention_arrow"), ("cadeira", ""), ("", "")):
            self.assertEqual(router.find_lottie(name), expected, name)

    def test_playback_follows_the_frame(self):
        mark = source("stage2d", "LottieMark.tsx")
        self.assertIn("<Freeze frame={", mark)
        self.assertIn("Math.floor(sec * data.fr)", mark)
        for part in (("stage2d", "AnimatedProp2D.tsx"), ("stage2d", "LottieMark.tsx"), ("stage", "propMotion.ts"), ("stage3d", "props", "AnimatedProp3D.tsx")):
            self.assertNotRegex(source(*part), r"Math\.random|Date\.now|new Date|performance\.now|useState|useFrame|setTimeout|useEffect", part)


@unittest.skipUnless(HAS_STUDIO, "requer node e remotion_studio/node_modules")
class PropMotionTests(unittest.TestCase):
    def test_states_are_deterministic_and_follow_the_actions(self):
        script = """
        const load = require('./tests_support/stage_loader.cjs');
        const tl = load('styles/stage/timeline.ts'); const { propMotion } = load('styles/stage/propMotion.ts');
        const geo = { x: 100, w: 880, ground: 1200, actorH: 640, screen: 1080 };
        const props = [['p','payphone','ringing'],['d','door',undefined],['t','tv','flickering'],['v','vhs_tape','spinning'],['r','radio','pulsing'],['c','clock','swaying'],['u','umbrella',undefined],['s','chair',undefined],['m','tv','flickering'],['k','comment_card',undefined]]
          .map(([id, kind, anim]) => ({ id, kind, anim, x: 'right', ...(id === 'm' ? { asset_mode: 'static' } : {}) }));
        const actions = [{ actor: 'a', do: 'answer_phone', target_prop: 'p', at: 0 }, { actor: 'a', do: 'open_door', target_prop: 'd', at: 4 }];
        const plan = tl.resolveStage({ world: 'street', actors: [{ id: 'a', start_at: 'left' }], actions, camera: [], fx: [], props }, geo, [], 9, 30, 0);
        const at = (id, sec) => propMotion(plan, plan.props.find((x) => x.spec.id === id), sec);
        const series = (id) => Array.from({ length: 90 }, (_, i) => at(id, i / 10));
        const out = {};
        for (const [id] of props.map((x) => [x.id])) out[id] = series(id);
        out.same = JSON.stringify(series('p')) === JSON.stringify(series('p'));
        console.log(JSON.stringify(out));
        """
        done = subprocess.run(["node", "-e", script], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        out = json.loads(done.stdout)
        self.assertTrue(out["same"])
        phone = out["p"]
        self.assertTrue(phone[1]["ringing"] and phone[1]["dx"] and len(phone[1]["waves"]) == 3)
        self.assertFalse(any(m["ringing"] or m["dx"] for m in phone[60:]), "atendido, para de tocar")
        door = [m["open"] for m in out["d"]]
        self.assertEqual((door[0], door[-1]), (0, 1))
        self.assertEqual(door, sorted(door))
        self.assertGreater(len({round(m["light"], 3) for m in out["t"]}), 5)
        self.assertGreater(len({m["spin"] for m in out["v"]}), 5)
        self.assertGreater(len({m["scale"] for m in out["r"]}), 5)
        self.assertGreater(len({m["tilt"] for m in out["c"]}), 5)
        self.assertGreater(len({m["dy"] for m in out["u"]}), 5, "objeto sem desenho próprio nunca fica parado")
        self.assertEqual({(m["dx"], m["dy"], m["tilt"], m["scale"]) for m in out["s"]}, {(0, 0, 0, 1)})
        self.assertEqual({m["light"] for m in out["m"]}, {1})
        self.assertEqual((out["k"][0]["enter"], out["k"][-1]["enter"]), (0, 1))

    def test_both_stages_use_the_animated_props(self):
        self.assertIn("<AnimatedProp2D", source("stage2d", "Props2D.tsx"))
        self.assertIn("<AnimatedProp3D", source("stage3d", "props", "StageProps3D.tsx"))


def words(text, gaps=(), step=0.3):
    """Palavras com tempos; `gaps` = índices seguidos de uma pausa de 0,5 s."""
    out, cursor = [], 0.0
    for index, word in enumerate(text.split()):
        out.append({"word": word, "start_sec": round(cursor, 3), "end_sec": round(cursor + step, 3)})
        cursor += step + (0.5 if index in gaps else 0.0)
    return out


def cues(narration, spoken=None, max_words=7, gaps=()):
    bare = spoken if spoken is not None else re.sub(r"[.!?…;:,]", "", narration)
    return [c["text"] for c in tts._group_words_into_captions(words(bare, gaps), 0.0, 60.0, max_words, narration=narration)]


class CaptionPhrasingTests(unittest.TestCase):
    def test_sentences_never_share_a_cue(self):
        self.assertEqual(cues("Ele parou. O telefone tocou! Quem era? Ninguém… Fim: acabou; pronto."),
                         ["Ele parou.", "O telefone tocou!", "Quem era?", "Ninguém…", "Fim:", "acabou;", "pronto."])

    def test_comma_breaks_only_when_there_is_something_to_read(self):
        self.assertEqual(cues("Naquela noite, ele voltou."), ["Naquela noite,", "ele voltou."])
        self.assertEqual(cues("Sim, ele voltou."), ["Sim, ele voltou."])
        self.assertEqual(cues("Infelizmente, ele voltou."), ["Infelizmente,", "ele voltou."])

    def test_real_pause_breaks_but_not_after_a_connector_or_before_a_lone_word(self):
        self.assertEqual(cues("ele entrou correndo ninguém viu nada", gaps=(2,)), ["ele entrou correndo", "ninguém viu nada"])
        self.assertEqual(cues("ele olhou para o armário velho", gaps=(2,)), ["ele olhou para o armário velho"])
        self.assertEqual(cues("ele nunca mais voltou.", gaps=(2,)), ["ele nunca mais voltou."])

    def test_no_cue_ends_on_a_connector(self):
        self.assertEqual(cues("o homem abriu a porta do quarto", max_words=4), ["o homem abriu", "a porta do quarto"])
        long = "ela guardou a carta que o pai deixou para a filha na gaveta da mesa de um quarto sem luz"
        result = cues(long)
        self.assertEqual(" ".join(result), long)
        for cue in result[:-1]:
            self.assertNotIn(cue.split()[-1], tts._CONNECTORS, result)
        self.assertTrue(all(len(c.split()) <= 7 for c in result))

    def test_splits_are_balanced(self):
        self.assertEqual(cues("ele correu muito rápido ontem.", max_words=4), ["ele correu muito", "rápido ontem."])
        self.assertEqual([len(c.split()) for c in cues("um dois três quatro cinco seis sete oito.")], [4, 4])

    def test_punctuation_survives_imperfect_alignment(self):
        # O alinhador ouve "dez" onde o roteiro escreveu "10" e perde uma palavra.
        self.assertEqual(cues("Foram 10 anos. Depois, tudo mudou.", spoken="Foram dez anos Depois tudo mudou"), ["Foram dez anos.", "Depois, tudo mudou."])
        self.assertEqual(cues("Ele viu a luz. Fugiu.", spoken="Ele viu luz Fugiu"), ["Ele viu luz.", "Fugiu."])
        self.assertEqual(cues("Espere ... agora."), ["Espere...", "agora."])
        self.assertEqual(cues("Primeira cena de teste.", spoken="Teste ok"), ["Teste ok"])
        self.assertEqual([c["text"] for c in tts._group_words_into_captions(words("a b"), 1.0, 9.0)], ["a b"])
        self.assertEqual(tts._group_words_into_captions([], 0.0, 1.0, narration="x."), [])


if __name__ == "__main__":
    unittest.main()
