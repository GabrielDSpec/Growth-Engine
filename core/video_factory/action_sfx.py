# -*- coding: utf-8 -*-
"""
Foley sincronizado com a ação do palco: passos, maçaneta, porta, telefone, objetos, susto e ambiência.

A linha do tempo repete a de `remotion_studio/src/styles/stage/timeline.ts` e os tempos da porta repetem
`stage/door.ts` (um teste compara as duas). Cada som vem da biblioteca local; sem um que sirva, é sintetizado
só com a biblioteca padrão, sempre igual, e fica em cache.
"""

from __future__ import annotations

import math
import os
import random
import re
import struct
import unicodedata
import uuid
import wave
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.utils import registrar_log
from core.video_factory import asset_registry, stage_telemetry
from core.video_factory.grounding import is_fearful
from core.video_factory.prop_names import canonical_prop
from core.video_factory.sfx_organizer import load_sfx_index


DOOR_APPROACH, DOOR_APPROACH_MIN, DOOR_TAIL = 1.6, 0.4, 1.7
CLICK_AT, CREAK_AT = 0.38, 0.65
DOOR_SWING, DOOR_STEP_END, DOOR_STEP_TAIL = 1.45, 2.55, 2.65
RECOIL_ACTIONS = ("shock", "step_back", "panic", "fall", "collapse")
# Passos já dentro do cômodo, contados do fim do giro da folha.
ENTRY_STEPS = (0.25, 0.65)
STEP_EVERY = {"walk_to": 0.42, "run_to": 0.26}

# Susto só com um baque em cena ou medo na fala; pedido ao espectador nunca assusta.
SCARE_ACTIONS = ("shock", "step_back", "panic", "recoil", "fall", "collapse")
_CALL_TO_ACTION = re.compile(r"\b(deixe|deixa|comenta|comente|conta aqui)\b.*\b(comentarios?|ai)\b|\bcomenta ai\b|\binscreva|\bcompartilh|\bo que voce (acha|faria)\b|\bsiga o\b")
_WALKING = ("walk_to", "run_to", "open_door", "step_through", "step_back")

# Teto de volume por categoria: a narração manda. E no máximo três sons ao mesmo tempo.
VOLUME_CAPS = {"footstep": 0.16, "door": 0.28, "prop": 0.28, "phone": 0.28, "stinger": 0.28, "loop": 0.12, "ambience": 0.07}
OTHER_CAP = 0.2
MAX_VOICES = 3
_PRIORITY = {"door": 0, "phone": 1, "stinger": 2, "prop": 3, "ambience": 4, "footstep": 5, "loop": 6}

_POSITIONS = {"off_left": -0.16, "left": 0.14, "center_left": 0.32, "center": 0.5, "center_right": 0.68, "right": 0.86, "off_right": 1.16}
# Largura do palco em alturas de ator (vertical): só a duração dos passos depende disto.
_STAGE_RATIO = 1.45
_STONE, _WOOD = ("coast_lighthouse", "cave", "mountain"), ("room", "ocean_boat", "train")
_INSPECT_SOUNDS = {
    "key": "prop_key_jingle", "letter": "prop_page_turn", "photo": "prop_page_turn", "book": "prop_page_turn", "document": "prop_page_turn",
    "newspaper": "prop_page_turn", "control_panel": "panel_beep", "computer": "panel_beep", "tv": "panel_beep", "radio": "panel_beep", "tape_player": "panel_beep",
}
# Palavras que o nome de um arquivo local precisa ter para servir.
_LOCAL_KEYWORDS = {
    "footstep_stone": ("footstep", "stone"), "footstep_wood": ("footstep", "wood"), "footstep_foliage": ("footstep", "leaves"),
    "footstep_tile": ("footstep", "tile"), "door_handle_click": ("door", "handle"), "door_creak_open": ("door", "creak"),
    "phone_ring": ("phone", "ring"), "phone_pickup": ("phone", "pickup"), "prop_key_jingle": ("key", "jingle"),
    "prop_page_turn": ("page", "turn"), "panel_beep": ("beep",), "stinger_shock": ("stinger",), "fire_crackle": ("fire", "crackle"),
    "electric_buzz": ("electric", "buzz"), "ambience_ocean_wind": ("ocean", "wind"), "ambience_rain": ("rain",),
    "ambience_forest_night": ("forest", "night"), "ambience_room_hum": ("room", "tone"),
    "thunder": ("thunder",), "explosion": ("explosion",), "knock": ("knock",), "scream": ("scream",), "bark": ("dog", "bark"),
}

# Sons que o manifesto pede e nenhuma ação do palco já produz (telefone, porta, chuva e passos têm o seu).
_ON_DEMAND = ("thunder", "explosion", "knock", "scream", "bark")
# Receita declarativa: camadas de tom ou ruído. Voz de gente e de bicho não tem receita segura: sem arquivo, silêncio.
SOUND_RECIPES: Dict[str, Dict[str, Any]] = {
    "thunder": {"layers": [{"wave": "noise", "start": 0.0, "seconds": 2.2, "smooth": 0.975, "decay": 1.4, "gain": 1.0},
                           {"wave": "noise", "start": 0.05, "seconds": 0.3, "smooth": 0.6, "decay": 12, "gain": 0.5}]},
    "explosion": {"layers": [{"wave": "noise", "start": 0.0, "seconds": 1.4, "smooth": 0.93, "decay": 3.0, "gain": 1.0},
                             {"wave": "tone", "freq": 55, "start": 0.0, "seconds": 0.9, "decay": 4.5, "gain": 0.8}]},
    "knock": {"layers": [{"wave": "noise", "start": at, "seconds": 0.09, "smooth": 0.8, "decay": 55, "gain": 1.0} for at in (0.0, 0.22, 0.44)]},
}
_RECIPE_LIMITS = {"start": (0.0, 2.0), "seconds": (0.02, 3.0), "decay": (0.0, 200.0), "gain": (0.0, 1.0)}
MAX_LAYERS = 6
_LOOPS = ("phone_ring", "fire_crackle", "electric_buzz", "ambience_")


# --- Síntese de reserva -------------------------------------------------------------------------------------------

RATE = 22050


def _noise(seed: str, seconds: float, smooth: float) -> List[float]:
    """Ruído reproduzível passado por um filtro de um polo: `smooth` perto de 1 é grave, perto de 0 é chiado."""
    rng, last, out = random.Random(seed), 0.0, []
    for _ in range(int(seconds * RATE)):
        last = last * smooth + (rng.random() * 2 - 1) * (1 - smooth)
        out.append(last)
    return out


def _tone(seconds: float, freq: Callable[[float], float], env: Callable[[float], float]) -> List[float]:
    phase, out = 0.0, []
    for i in range(int(seconds * RATE)):
        t = i / RATE
        phase += 2 * math.pi * freq(t) / RATE
        out.append(math.sin(phase) * env(t))
    return out


def _mix(*parts: Tuple[float, float, List[float]]) -> List[float]:
    """Soma `(início em segundos, ganho, amostras)`."""
    size = max(int(at * RATE) + len(data) for at, _, data in parts)
    out = [0.0] * size
    for at, gain, data in parts:
        start = int(at * RATE)
        for i, value in enumerate(data):
            out[start + i] += value * gain
    return out


def _hit(seed: str, seconds: float, smooth: float, decay: float) -> List[float]:
    return [v * math.exp(-i / RATE * decay) for i, v in enumerate(_noise(seed, seconds, smooth))]


def _footstep(name: str, smooth: float, decay: float, thump: float) -> List[float]:
    return _mix((0, 1.0, _hit(name, 0.22, smooth, decay)), (0, thump, _tone(0.16, lambda t: 95 - 180 * t, lambda t: math.exp(-t * 32))))


def _loop(seed: str, seconds: float, smooth: float, swell: float, extra: Optional[List[float]] = None) -> List[float]:
    """Ambiência que emenda em si mesma: o fim é fundido no começo."""
    cross = int(0.5 * RATE)
    base = _noise(seed, seconds + 0.5, smooth)
    peak = max(abs(v) for v in base) or 1.0
    base = [v / peak * (0.65 + 0.35 * math.sin(2 * math.pi * swell * i / RATE)) for i, v in enumerate(base)]
    body = base[: len(base) - cross]
    for i in range(cross):
        k = i / cross
        body[i] = body[i] * k + base[len(body) + i] * (1 - k)
    if extra:
        body = [v + (extra[i] if i < len(extra) else 0.0) for i, v in enumerate(body)]
    return body


def _synth(name: str) -> List[float]:
    bell = lambda f, d: _tone(0.35, lambda t: f, lambda t: math.exp(-t * d))
    if name == "footstep_stone":
        return _footstep(name, 0.35, 45, 0.5)
    if name == "footstep_wood":
        return _footstep(name, 0.8, 34, 0.9)
    if name == "footstep_foliage":
        return _footstep(name, 0.15, 18, 0.15)
    if name == "footstep_tile":
        return _footstep(name, 0.2, 60, 0.35)
    if name == "door_handle_click":
        return _mix((0, 1.0, _hit(name, 0.05, 0.1, 110)), (0.0, 0.5, bell(2100, 38)), (0.085, 0.8, _hit(name + "b", 0.05, 0.3, 90)), (0.085, 0.4, bell(1250, 30)))
    if name == "door_creak_open":
        wobble = lambda t: 260 + 130 * t + 45 * math.sin(t * 34) + 20 * math.sin(t * 71)
        rasp = _tone(0.9, wobble, lambda t: math.sin(math.pi * min(1.0, t / 0.9)) * (0.55 + 0.45 * math.sin(t * 2 * math.pi * 23)))
        return _mix((0, 0.8, rasp), (0, 0.5, _tone(0.9, lambda t: wobble(t) * 2.02, lambda t: math.sin(math.pi * min(1.0, t / 0.9)) * 0.5)), (0, 0.7, _hit(name, 0.9, 0.7, 2.5)))
    if name == "phone_ring":
        ring = _tone(0.9, lambda t: 440.0, lambda t: (0.5 + 0.5 * math.sin(t * 2 * math.pi * 24)) * min(1.0, t * 40, (0.9 - t) * 40))
        high = _tone(0.9, lambda t: 480.0, lambda t: (0.5 + 0.5 * math.sin(t * 2 * math.pi * 24)) * min(1.0, t * 40, (0.9 - t) * 40))
        return _mix((0, 0.5, ring), (0, 0.5, high), (0.9, 0.0, [0.0] * int(0.7 * RATE)))
    if name == "phone_pickup":
        return _mix((0, 1.0, _hit(name, 0.08, 0.4, 70)), (0.09, 0.7, _hit(name + "b", 0.06, 0.2, 80)))
    if name == "prop_key_jingle":
        return _mix(*[(i * 0.055, 0.6, bell(f, 22)) for i, f in enumerate((3100, 3900, 2700, 4300, 3400, 2950))])
    if name == "prop_page_turn":
        swish = _noise(name, 0.45, 0.25)
        return [v * math.sin(math.pi * i / len(swish)) ** 2 for i, v in enumerate(swish)]
    if name == "panel_beep":
        beep = lambda f: _tone(0.09, lambda t: f, lambda t: min(1.0, t * 200, (0.09 - t) * 200))
        return _mix((0, 0.8, beep(880)), (0.13, 0.8, beep(1320)))
    if name == "stinger_shock":
        low = _tone(1.0, lambda t: 110 - 55 * t, lambda t: math.exp(-t * 3.2))
        cluster = [_tone(1.0, lambda t, f=f: f, lambda t: math.exp(-t * 4.5)) for f in (466.2, 493.9, 659.3)]
        return _mix((0, 1.0, low), *[(0, 0.35, c) for c in cluster], (0, 0.8, _hit(name, 0.3, 0.3, 14)))
    if name == "fire_crackle":
        rng = random.Random(name)
        pops = [(rng.random() * 2.3, 0.4 + rng.random() * 0.6, _hit(f"{name}{i}", 0.03, 0.2, 160)) for i in range(46)]
        return _mix((0, 0.35, _loop(name + "bed", 2.4, 0.9, 1.0)), *pops)
    if name == "electric_buzz":
        return _tone(2.0, lambda t: 120.0, lambda t: 0.6 + 0.4 * math.sin(t * 2 * math.pi * 7))
    if name == "ambience_ocean_wind":
        return _loop(name, 6.0, 0.95, 1 / 6)
    if name == "ambience_rain":
        return _loop(name, 4.0, 0.45, 0.5)
    if name == "ambience_forest_night":
        chirp = _tone(6.0, lambda t: 4200.0, lambda t: 0.12 * max(0.0, math.sin(t * 2 * math.pi * 16)) * (1.0 if (t % 1.5) < 0.32 else 0.0))
        return _loop(name, 6.0, 0.93, 1 / 6, chirp)
    if name == "ambience_room_hum":
        return _loop(name, 4.0, 0.985, 0.25, _tone(4.0, lambda t: 100.0, lambda t: 0.18))
    raise ValueError(f"som sem receita: {name}")


def valid_recipe(recipe: Any) -> bool:
    layers = recipe.get("layers") if isinstance(recipe, dict) else None
    if not isinstance(layers, list) or not 1 <= len(layers) <= MAX_LAYERS:
        return False
    for layer in layers:
        if not isinstance(layer, dict) or layer.get("wave") not in ("tone", "noise"):
            return False
        if not all(isinstance(layer.get(k), (int, float)) and low <= layer[k] <= high for k, (low, high) in _RECIPE_LIMITS.items()):
            return False
        extra, low, high = ("freq", 30, 8000) if layer["wave"] == "tone" else ("smooth", 0.0, 0.99)
        if not isinstance(layer.get(extra), (int, float)) or not low <= layer[extra] <= high:
            return False
    return True


def _recipe_of(name: str) -> Optional[Dict[str, Any]]:
    entry = asset_registry.get("sfx", name)
    recipe = entry["payload"] if entry else SOUND_RECIPES.get(name)
    return recipe if valid_recipe(recipe) else None


def _render_recipe(name: str, recipe: Dict[str, Any]) -> List[float]:
    parts = []
    for index, layer in enumerate(recipe["layers"]):
        seconds, decay = float(layer["seconds"]), float(layer["decay"])
        if layer["wave"] == "tone":
            wave_ = _tone(seconds, lambda t, f=float(layer["freq"]): f, lambda t, d=decay: math.exp(-t * d))
        else:
            wave_ = [v * math.exp(-i / RATE * decay) for i, v in enumerate(_noise(f"{name}{index}", seconds, float(layer["smooth"])))]
        parts.append((float(layer["start"]), float(layer["gain"]), wave_))
    return _mix(*parts)


def synth_dir() -> str:
    return str(asset_registry.generated_dir() / "sfx")


def synth_wav(name: str, cache_dir: Optional[str] = None) -> str:
    """Caminho do `.wav` sintetizado; gera uma única vez, com pico em -1 dB."""
    folder = cache_dir or synth_dir()
    path = os.path.join(folder, f"{name}_v1.wav")
    if os.path.isfile(path) and os.path.getsize(path) > 44:
        return path
    os.makedirs(folder, exist_ok=True)
    recipe = _recipe_of(name)
    data = _render_recipe(name, recipe) if recipe else _synth(name)
    fade = 0 if name.startswith("ambience_") else min(len(data) // 2, int(0.004 * RATE))
    for i in range(fade):
        data[i] *= i / fade
        data[-1 - i] *= i / fade
    peak = max(abs(v) for v in data) or 1.0
    tmp = f"{path}.{uuid.uuid4().hex}.tmp"
    with wave.open(tmp, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(struct.pack(f"<{len(data)}h", *(int(v / peak * 29000) for v in data)))
    os.replace(tmp, path)
    if recipe and not asset_registry.get("sfx", name):
        asset_registry.put("sfx", name, recipe, "synth")
    return path


def resolve_sound(name: str, sfx_dir: Optional[str] = None, index: Optional[Dict[str, Any]] = None, cache_dir: Optional[str] = None) -> str:
    """Arquivo local cujo nome traz todas as palavras do som; sem um, o sintetizado."""
    idx = index if index is not None else load_sfx_index(sfx_dir)
    words = _LOCAL_KEYWORDS.get(name, ())
    looping = name.startswith(_LOOPS)
    for item in idx.get("items") or []:
        rel = str(item.get("rel_path") or "").replace("\\", "/")
        text = f"{rel} {item.get('clean_name', '')} {' '.join(item.get('tags') or [])}".lower()
        length = float(item.get("duration_sec") or 0)
        if rel and words and all(w in text for w in words) and (looping or 0 < length <= (1.2 if name.startswith("footstep") else 3.0)):
            full = os.path.join(idx.get("target_dir") or "", *rel.split("/"))
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                return full
    return synth_wav(name, cache_dir)


# --- Linha do tempo -----------------------------------------------------------------------------------------------

def _plain(word: Any) -> str:
    text = unicodedata.normalize("NFD", str(word or "").lower())
    return re.sub(r"[^a-z0-9]", "", text)


def _word_time(cue: Dict[str, Any], words: List[Tuple[str, float]]) -> Optional[float]:
    target = cue.get("at_word")
    if target is None or not words:
        return None
    if isinstance(target, (int, float)):
        return words[min(len(words) - 1, max(0, int(round(target))))][1]
    said = next((t for w, t in words if w == target), None)
    return said if said is not None else next((t for w, t in words if w.startswith(str(target))), None)


def _fraction(value: Any, fallback: float = 0.5) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return _POSITIONS.get(str(value or ""), fallback)


def scene_beats(stage: Dict[str, Any], words: List[Tuple[str, float]], duration: float) -> List[Dict[str, Any]]:
    """Ações do palco com início, deslocamento e, na porta, o instante do gesto. Tempos em segundos da cena."""
    def when(cue: Dict[str, Any]) -> Optional[float]:
        t = _word_time(cue, words)
        t = cue.get("at") if t is None else t
        return None if t is None else min(float(t), max(0.0, duration - 0.3))

    clock: Dict[str, float] = {}
    timed = []
    for order, action in enumerate(stage.get("actions") or []):
        start = when(action)
        start = clock.get(action.get("actor"), 0.25) if start is None else start
        clock[action.get("actor")] = start + float(action.get("duration_sec") or 1.1)
        timed.append((start, order, action))

    where = {a["id"]: [_fraction(a.get("start_at")), float(a.get("start_z") or 0.0)] for a in stage.get("actors") or []}
    scales = {a["id"]: float(a.get("scale") or (0.55 if a.get("role") == "short" else 1.0)) for a in stage.get("actors") or []}
    props = {p["id"]: p for p in stage.get("props") or []}
    beats: List[Dict[str, Any]] = []
    timed.sort(key=lambda item: item[:2])
    for number, (start, _, action) in enumerate(timed):
        me = where.get(action.get("actor"))
        if me is None:
            continue
        do, prop = action.get("do"), props.get(action.get("target_prop"))
        x, z = me
        approach = prop is not None and do in ("answer_phone", "inspect_prop", "open_door")
        if do in STEP_EVERY or approach:
            to = action.get("to")
            if to is not None:
                x = _fraction(to, x)
            elif prop is not None:
                x = _fraction(prop.get("x"), x)
            elif action.get("target") in where:
                x = where[action["target"]][0]
            elif action.get("to_z") is None:
                x = _POSITIONS["right" if x < 0.5 else "left"]
            z = float(action.get("to_z", -0.6 if approach else z))
            if approach and prop and canonical_prop(prop.get("kind")) in ("door", "mirror", "control_panel", "clock"):
                z = -3.2
        scale = scales.get(action.get("actor"), 1.0)
        distance = math.hypot((x - me[0]) * _STAGE_RATIO * 100 / scale, (z - me[1]) * 100 / 1.8 / scale)
        moving = (do in STEP_EVERY or approach) and distance > 4
        natural = max(0.35, distance / ((85 if approach or do == "walk_to" else 170) * math.sqrt(1 / scale)))
        beat, steps = None, False
        if do == "open_door" and prop is not None:
            full = min(DOOR_APPROACH, max(DOOR_APPROACH_MIN, duration - start - DOOR_STEP_TAIL))
            following = next(((t, a) for t, _, a in timed[number + 1:] if a.get("actor") == action.get("actor")), None)
            busy = following is not None and following[0] < start + full + DOOR_STEP_END + (1 if following[1].get("do") in RECOIL_ACTIONS else -0.05)
            walled = stage.get("world") not in ("split_diagram", "xray_dark")
            steps = bool(walled and canonical_prop(prop.get("kind")) == "door" and prop.get("portal")) and not busy
            hold = full if steps else min(DOOR_APPROACH, max(DOOR_APPROACH_MIN, duration - start - DOOR_TAIL))
            travel, beat = (hold if moving else 0.0), start + hold
        elif not moving:
            travel = 0.0
        elif approach:
            travel = min(natural, 2.4, max(0.4, duration - start - 0.8))
        else:
            travel = min(float(action.get("duration_sec") or natural), max(0.4, duration - start))
        beats.append({"do": do, "actor": action.get("actor"), "start": start, "travel": travel, "beat": beat, "prop": prop, "steps": steps})
        me[0], me[1] = x, z
    return beats


def scare_allowed(stage: Dict[str, Any], narration: Any) -> bool:
    text = unicodedata.normalize("NFD", str(narration or "").lower())
    plain = " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if unicodedata.category(c) != "Mn")))
    if _CALL_TO_ACTION.search(plain):
        return False
    return any(a.get("do") in SCARE_ACTIONS for a in stage.get("actions") or []) or is_fearful(narration)


def footsteps(telemetry: Dict[str, Any], stage: Dict[str, Any], origin: float, fps: int) -> List[Dict[str, Any]]:
    """S2: passos só dentro das janelas em que o motor desenha alguém andando."""
    events = []
    portals = {p.get("id"): p.get("portal") or {} for p in stage.get("props") or []}
    for actor in telemetry["actors"]:
        for move in actor["moving"]:
            do = move["do"]
            if do not in _WALKING:
                continue
            every = STEP_EVERY.get(do, STEP_EVERY["walk_to"])
            surface = _surface(stage)
            if do == "step_through":
                portal = portals.get(move.get("target_prop")) or {}
                surface = _surface({"world": portal.get("target_world") or "room", "set_3d": {"biome": portal.get("target_biome")}})
            # Na soleira são dois passos cronometrados com o giro da folha; no resto, a cadência da caminhada.
            steps = [move["start"] + at for at in ENTRY_STEPS] if do == "step_through" else []
            step = move["start"] + 0.15
            while do != "step_through" and step < move["end"] - 0.05:
                steps.append(step)
                step += every
            events += [_event(surface, "footstep", origin + at, min(0.22, move["end"] - at), 0.14, fps) for at in steps if at < move["end"] - 0.05]
    return events


def _surface(stage: Dict[str, Any]) -> str:
    place = (stage.get("set_3d") or {}).get("biome") or stage.get("world")
    return "footstep_stone" if place in _STONE else "footstep_wood" if place in _WOOD else "footstep_foliage" if place == "forest" else "footstep_tile"


def _ambience(stage: Dict[str, Any]) -> str:
    biome = (stage.get("set_3d") or {}).get("biome")
    if "rain" in (stage.get("vfx") or []):
        return "ambience_rain"
    if biome in ("coast_lighthouse", "ocean_boat"):
        return "ambience_ocean_wind"
    if biome == "forest":
        return "ambience_forest_night"
    return "ambience_room_hum" if (biome or stage.get("world")) in ("room", "retro_bedroom", "hospital", "train") else ""


def _event(name: str, category: str, at: float, seconds: float, volume: float, fps: int, loop: bool = False) -> Dict[str, Any]:
    return {"name": name, "category": category, "fromFrame": max(0, int(round(at * fps))),
            "durationInFrames": max(5, int(round(seconds * fps))), "volume": volume, "loop": loop}


def mix_sfx(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aplica o teto de volume e deixa no máximo `MAX_VOICES` sons soando em qualquer quadro."""
    kept: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda e: (_PRIORITY.get(e.get("category"), 7), e["fromFrame"])):
        start, end = event["fromFrame"], event["fromFrame"] + event["durationInFrames"]
        near = [(k["fromFrame"], k["fromFrame"] + k["durationInFrames"]) for k in kept]
        near = [(a, b) for a, b in near if a < end and b > start]
        # A lotação só muda onde um som começa.
        if any(sum(a <= f < b for a, b in near) >= MAX_VOICES for f in {start, *(a for a, _ in near if a > start)}):
            continue
        cap = VOLUME_CAPS.get(event.get("category"), OTHER_CAP)
        kept.append({**event, "volume": min(cap, float(event.get("volume") or cap))})
    return sorted(kept, key=lambda e: (e["fromFrame"], e.get("id", "")))


def build_action_sfx_events(script: Dict[str, Any], scene_audio_map: Dict[str, Any], fps: int = 30,
                            sfx_dir: Optional[str] = None, cache_dir: Optional[str] = None,
                            repairs: Optional[List[Dict[str, Any]]] = None,
                            missing: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Eventos de SFX presos às ações do palco.

    `scene_audio_map` são os props do Remotion (`scenes` com `start_frame`/`duration_frames` e `captions` com palavras).
    """
    scenes = scene_audio_map.get("scenes") or []
    scripted = {str(s.get("id")): s for s in script.get("scenes") or []}
    words = [w for cue in scene_audio_map.get("captions") or [] for w in cue.get("words") or []]
    events: List[Dict[str, Any]] = []
    beds: List[List[Any]] = []  # [som, início, fim]
    staged: List[Tuple[Dict[str, Any], float, float, List[Tuple[str, float]], str, str]] = []
    for index, scene in enumerate(scenes):
        stage = (scene.get("visual_elements") or {}).get("stage") or (scripted.get(str(scene.get("id"))) or {}).get("visual_elements", {}).get("stage")
        if not isinstance(stage, dict):
            continue
        first = int(scene.get("start_frame") or 0)
        frames = int(scene.get("duration_frames") or fps * 3)
        if index + 1 < len(scenes):
            frames = max(frames, int(scenes[index + 1].get("start_frame") or 0) - first)
        origin, duration = first / fps, frames / fps
        spoken = [(_plain(w.get("word")), (w["start_frame"] - first) / fps) for w in words if first <= w.get("start_frame", -1) < first + frames]
        if not spoken:
            said = str(scene.get("narration") or "").split()
            spoken = [(_plain(w), duration * i / len(said)) for i, w in enumerate(said)]
        said = scene.get("narration") or (scripted.get(str(scene.get("id"))) or {}).get("narration")
        staged.append((stage, origin, duration, spoken, str(said or ""), str(scene.get("id") or f"cena_{index + 1}")))

    moved = stage_telemetry.export(
        [{"stage": s, "duration": round(d, 3), "words": [(w, round(t, 3)) for w, t in spoken]} for s, _, d, spoken, _, _ in staged]
    ) if staged else []
    for number, (stage, origin, duration, spoken, said, name) in enumerate(staged):
        telemetry = moved[number] if moved else None
        scare = scare_allowed(stage, said)
        muted = False
        beats = scene_beats(stage, spoken, duration)
        listed = next((m for m in script.get("semantic_manifest") or [] if str(m.get("scene")) == name), {})
        for sound in listed.get("sounds") or []:
            asked = asset_registry.concept_key(sound.get("name"))
            if asked and asked not in ("phone_ring", "door_creak", "rain", "footsteps"):
                at = _word_time({"at_word": _plain(sound.get("trigger_word"))}, spoken)
                events.append(_event(asked, "prop", origin + (at or 0.0), 1.6, 0.24, fps))

        for beat in beats:
            start, travel, do, prop = origin + beat["start"], beat["travel"], beat["do"], beat["prop"]
            if telemetry is None and travel and (do in STEP_EVERY or do == "open_door"):
                every = STEP_EVERY.get(do, STEP_EVERY["walk_to"])
                step = 0.15
                while step < travel:
                    events.append(_event(_surface(stage), "footstep", start + step, 0.22, 0.14, fps))
                    step += every
            if beat["beat"] is not None:
                events.append(_event("door_handle_click", "door", origin + beat["beat"] + CLICK_AT, 0.45, 0.28, fps))
                events.append(_event("door_creak_open", "door", origin + beat["beat"] + CREAK_AT, 0.95, 0.24, fps))
            if beat["steps"] and telemetry is None:
                portal = prop.get("portal") or {}
                inside = _surface({"world": portal.get("target_world") or "room", "set_3d": {"biome": portal.get("target_biome")}})
                events += [_event(inside, "footstep", origin + beat["beat"] + DOOR_SWING + at, 0.22, 0.14, fps) for at in ENTRY_STEPS]
            if do == "inspect_prop" and prop:
                sound = _INSPECT_SOUNDS.get(canonical_prop(prop.get("kind")) or prop.get("kind"))
                if sound:
                    events.append(_event(sound, "prop", start + travel, 0.6, 0.22, fps))
            if do == "shock" and not scare:
                muted = True
            elif do == "shock":
                events.append(_event("stinger_shock", "stinger", start, 1.0, 0.24, fps))

        for cue in stage.get("camera") or []:
            if cue.get("shot") == "zoom_punch":
                at = _word_time(cue, spoken)
                at = origin + float(cue.get("at") or 0.0 if at is None else at)
                if not scare:
                    muted = True
                elif all(abs(e["fromFrame"] - at * fps) > fps * 0.5 for e in events if e["category"] == "stinger"):
                    events.append(_event("stinger_shock", "stinger", at, 1.0, 0.24, fps))

        if telemetry is not None:
            events += footsteps(telemetry, stage, origin, fps)
        if repairs is not None:
            if muted:
                repairs.append({"code": "S1", "action": "R", "scene": name, "reason": "susto removido: fala neutra ou pedido ao espectador"})
            if telemetry is not None and any(m["do"] in _WALKING for a in telemetry["actors"] for m in a["moving"]):
                repairs.append({"code": "S2", "action": "R", "scene": name, "reason": "passos limitados às janelas de caminhada desenhadas"})
            if telemetry is not None and any(c["shot"] == "zoom_punch" for c in telemetry["shots"]):
                repairs.append({"code": "V3", "action": "R", "scene": name, "reason": "zoom_punch fechado sobre o plano anterior"})

        phones = [p for p in stage.get("props") or [] if canonical_prop(p.get("kind")) == "payphone"]
        answered = next((b for b in beats if b["do"] == "answer_phone"), None)
        if answered or any(p.get("anim") == "ringing" for p in phones):
            pick = answered["start"] + answered["travel"] if answered else duration
            if pick > 0.2:
                events.append(_event("phone_ring", "phone", origin, pick, 0.22, fps, True))
            if answered:
                events.append(_event("phone_pickup", "phone", origin + pick, 0.3, 0.26, fps))
        for prop in stage.get("props") or []:
            sound = "fire_crackle" if canonical_prop(prop.get("kind")) == "fire" else "electric_buzz" if prop.get("anim") == "flickering" else ""
            if sound and prop.get("asset_mode") != "static":
                events.append(_event(sound, "loop", origin, duration, 0.1, fps, True))
                break

        bed = _ambience(stage)
        if bed:
            if beds and beds[-1][0] == bed and abs(beds[-1][2] - origin) < 0.5:
                beds[-1][2] = origin + duration
            else:
                beds.append([bed, origin, origin + duration])

    events += [_event(name, "ambience", start, end - start, 0.06, fps, True) for name, start, end in beds]
    total = int(scene_audio_map.get("durationInFrames") or 0)
    if total:
        events = [{**e, "durationInFrames": min(e["durationInFrames"], total - e["fromFrame"])} for e in events if e["fromFrame"] < total - 4]

    index_files = load_sfx_index(sfx_dir)
    files: Dict[str, str] = {}
    out: List[Dict[str, Any]] = []
    for number, event in enumerate(mix_sfx(events)):
        name = event["name"]
        if name not in files:
            try:
                files[name] = resolve_sound(name, sfx_dir, index_files, cache_dir)
            except (OSError, ValueError, wave.Error) as exc:
                # Nada que sirva com segurança: silêncio, nunca um som errado.
                registrar_log(f"[VideoFactory] SFX '{name}' indisponível: {exc}")
                files[name] = ""
                if missing is not None:
                    missing.append(name)
        if files[name]:
            out.append({**event, "id": f"foley_{name}_{number}", "file_path": files[name]})
    return out
