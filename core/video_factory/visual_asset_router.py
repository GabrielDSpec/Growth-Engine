"""Decide, pelo contexto, se um item visual é animado (palco) ou estático (marca editorial).

- Contexto vivo (objeto no palco, alvo de ação, gatilho de alerta/gancho): Lottie local, modelo `.glb` ou desenho
  animado por código (`AnimatedProp2D` / `AnimatedProp3D`), com o estado de `anim`.
- Contexto editorial (selo, marcador de tópico, legenda de gráfico, marca no quadro): ícone leve do `@iconify-json`.

Tudo é local: o manifesto e as animações ficam em `remotion_studio/public/assets/lottie/`.
"""

import json
import logging
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from core.video_factory.prop_names import canonical_prop, slug

logger = logging.getLogger(__name__)

LOTTIE_DIR = Path(__file__).resolve().parents[2] / "remotion_studio" / "public" / "assets" / "lottie"

# Mesmos ids de `remotion_studio/src/styles/stage/contract.ts`.
STAGE_PROP_ANIMS = ("idle", "ringing", "flickering", "opening", "spinning", "pulsing", "swaying")
ASSET_MODES = ("animated", "static")
LIVE_CONTEXTS = ("stage_prop", "action_prop", "alert", "hook")
STATIC_CONTEXTS = ("badge", "topic_marker", "legend", "board_mark")

# Estado de repouso de quem tem vida própria; os demais só se mexem quando a cena pede.
_KIND_ANIMS = {
    "tv": "flickering", "lamp": "flickering", "fire": "flickering", "candle": "flickering", "lantern": "flickering",
    "vhs_tape": "spinning", "tape_player": "spinning",
    "radio": "pulsing",
    "clock": "swaying", "tree": "swaying", "doll": "swaying", "key": "swaying", "keys": "swaying",
}
_PHONE_ACTIONS = ("answer_phone", "listen_closely")
# "o telefone tocou", "está chamando". Só vale para o telefone.
_RINGING = re.compile(r"\b(toc(a|ou|ando|ava)|cham(a|ando|ava))\b")
_OPENING = re.compile(r"\b(abr(e|iu|indo|ia|a))\b[^.!?]{0,30}\bport(a|ao)\b|\bporta\b[^.!?]{0,30}\b(se )?abr(e|iu|indo|ia)\b")


def _plain(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=2)
def _read_manifest(path: str) -> Dict[str, Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)["animations"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Manifesto de animações Lottie indisponível: %s", exc)
        return {}


def lottie_manifest() -> Dict[str, Dict[str, Any]]:
    """`{id: {"file", "keywords", "kinds"}}` das animações locais."""
    return _read_manifest(str(LOTTIE_DIR / "manifest.json"))


def lottie_file(lottie_id: str) -> Optional[Path]:
    entry = lottie_manifest().get(lottie_id)
    path = LOTTIE_DIR / str(entry.get("file")) if entry else None
    return path if path and path.is_file() else None


def find_lottie(name: Any) -> str:
    """Id da animação cujo objeto ou palavra-chave bate com o nome, ou vazio."""
    key, kind = slug(name), canonical_prop(name)
    if not key:
        return ""
    manifest = lottie_manifest()
    for lottie_id, entry in manifest.items():
        if key == lottie_id or kind in entry.get("kinds", ()):
            return lottie_id
    words = set(key.split("_"))
    return next((i for i, e in manifest.items() if words & {slug(k) for k in e.get("keywords", ())}), "")


# Movimento de cada ícone editorial (`styles/primitives/AnimatedIcon2D.tsx`); fora daqui ele é desenhado e flutua.
ICON_MOTIONS = {
    "radar": ("map_marker", "signal", "wifi", "antenna", "radio", "globe"),
    "fly": ("airplane", "rocket"),
    "charge": ("battery", "bolt", "lightning"),
    "glow": ("brightness", "sun", "lamp", "fire", "idea"),
    "ring": ("phone", "payphone", "bell", "alert"),
    "tick": ("clock", "watch"),
}


def icon_motion(name: Any, asset_mode: Any = None) -> str:
    """Preset de movimento do ícone; `static` quando o roteiro pede imagem parada."""
    if str(asset_mode or "").strip().lower() == "static":
        return "static"
    key = slug(name)
    return next((motion for motion, names in ICON_MOTIONS.items() if key in names), "draw")


def resolve_mode(context: str, asset_mode: Any = None) -> str:
    """`asset_mode` do roteiro manda; sem ele, o contexto decide."""
    wanted = str(asset_mode or "").strip().lower()
    if wanted in ASSET_MODES:
        return wanted
    return "animated" if context in LIVE_CONTEXTS else "static"


def prop_anim(kind: str, prop_id: str = "", actions: Iterable[Dict[str, Any]] = (), narration: Any = "") -> str:
    """Estado de animação do objeto: primeiro o que as ações fazem com ele, depois a fala, depois o repouso."""
    used = {a.get("do") for a in actions if a.get("target_prop") and a.get("target_prop") == prop_id}
    text = _plain(narration)
    if kind == "payphone" and (used & set(_PHONE_ACTIONS) or _RINGING.search(text)):
        return "ringing"
    if kind == "door" and ("open_door" in used or _OPENING.search(text)):
        return "opening"
    return _KIND_ANIMS.get(kind, "idle")


def route_asset(
    name: Any, context: str, asset_mode: Any = None, *, prop_id: str = "", glb: str = "",
    actions: Iterable[Dict[str, Any]] = (), narration: Any = "",
) -> Dict[str, str]:
    """`{mode, renderer, kind, anim, lottie}`; `renderer` é `iconify`, `lottie`, `glb` ou `animated_prop`."""
    kind = canonical_prop(name)
    mode = resolve_mode(context, asset_mode)
    if mode == "static":
        return {"mode": mode, "renderer": "iconify", "kind": kind, "anim": "idle", "lottie": ""}
    if context in ("alert", "hook"):
        return {"mode": mode, "renderer": "lottie", "kind": kind, "anim": "pulsing", "lottie": find_lottie(name) or "alert_pulse"}
    anim = prop_anim(kind, prop_id or slug(name), actions, narration)
    # O telefone só ganha as ondas quando está tocando.
    lottie = find_lottie(kind) if kind != "payphone" or anim == "ringing" else ""
    return {"mode": mode, "renderer": "glb" if glb else "animated_prop", "kind": kind, "anim": anim, "lottie": lottie}


def route_stage_props(props: List[Dict[str, Any]], actions: List[Dict[str, Any]], narration: Any = "") -> None:
    """Grava `anim` nos objetos do palco. O que o roteiro escolheu fica; `idle` não precisa ser gravado."""
    for prop in props:
        route = route_asset(prop["kind"], "stage_prop", prop.get("asset_mode"), prop_id=prop["id"], actions=actions, narration=narration)
        if route["mode"] == "static":
            prop.pop("anim", None)
        elif "anim" not in prop and route["anim"] != "idle":
            prop["anim"] = route["anim"]
