"""Catálogo semântico offline das animações oficiais `media/anims_X/` e arquétipos de roupas 3D skinned do PZ.

Opera em modo estritamente somente leitura sobre a instalação da Steam.
Salva o índice leve em `I:\\PZ-Assets-Blender\\pz_anims_catalog.json` (fora do Git).
"""

import hashlib
import json
import os
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir

CATALOG_VERSION = "1.5"

# Tokens de animações sentadas/deitadas/veículo/queda que NUNCA podem entrar em categorias em pé.
_BANNED_STANDING_TOKENS = (
    "sit",
    "sleep",
    "lay",
    "lie",
    "fall",
    "vehicle",
    "driv",
    "crawl",
    "death",
    "lookleft",
    "lookright",
    "lookup",
    "lookdown",
)

SURVIVOR_CATEGORIES = (
    "walk",
    "run",
    "sprint",
    "idle",
    "panic",
    "crouch",
    "climb_window",
    "climb_window_start",
    "climb_window_end",
    "loot_mid",
    "loot_low",
    "pour_water",
    "extinguish",
    "look_around",
    "push",
    "melee_swing",
    "aim_handgun",
    "bandage",
    "hit_react",
    "fall",
    "death",
)

ZOMBIE_CATEGORIES = (
    "zombie_walk",
    "zombie_run",
    "zombie_idle",
    "zombie_attack",
    "zombie_bite",
    "zombie_crawl",
    "zombie_lunge",
)

_CANONICAL_PRIORITY: Dict[str, Tuple[str, ...]] = {
    "climb_window": ("bob_climbwindow", "bob_climbfence"),
    "climb_window_start": ("bob_climbwindowstart", "bob_climbwindowgrab", "bob_climbwindow"),
    "climb_window_end": ("bob_climbwindowend", "bob_vaultover_end", "bob_climbwindow"),
    "loot_mid": ("bob_idlelooting_mid", "bob_idlelooting_high"),
    "loot_low": ("bob_idlelooting_low", "bob_duffelbag_loot"),
    "pour_water": ("bob_idlepour_bottle", "bob_idlepour_bucket", "bob_idlepour_bowl", "bob_water_gardenspray"),
    "extinguish": ("bob_water_gardenspray", "bob_idletoaim2h_heavy", "bob_walkaim2h_heavy", "bob_idlepour_bucket"),
    "look_around": ("bob_idleext01", "bob_idleext02", "bob_idleext03", "bob_idleext04", "bob_idleext05", "bob_idle"),
    "idle": ("bob_idle", "bob_idlea", "bob_idlelow"),
    "walk": ("bob_walk", "bob_walk1"),
    "run": ("bob_run", "bob_run1"),
    "sprint": ("bob_sprint", "bob_idletosprint"),
    "crouch": ("bob_crouchidle", "bob_crouchwalk"),
    "panic": ("bob_panic", "bob_hitreact", "bob_run"),
    "push": ("bob_shove", "bob_aimshove"),
    "melee_swing": ("bob_attack1hand01_hit", "bob_attack2hand", "bob_attackbat"),
    "aim_handgun": ("bob_aimhandgun", "bob_idlehandgun", "bob_aimtoidle_handgun"),
    "bandage": ("bob_bandage", "bob_applybandage", "bob_heal"),
    "hit_react": ("bob_hitreact_01", "bob_staggerback_3m", "bob_hitreactbehind_01"),
    "fall": ("bob_fall", "bob_hitdeath_falling"),
    "death": ("bob_enddeath", "bob_hitdeath_walking", "bob_death"),
    "zombie_walk": ("zombie_walk", "zombie_shambl"),
    "zombie_run": ("zombie_run", "zombie_sprint"),
    "zombie_idle": ("zombie_idle",),
    "zombie_attack": ("zombie_lunge", "zombie_bite", "zombie_attack"),
    "zombie_bite": ("zombie_bite_success", "zombie_bite", "zombie_bite_start"),
    "zombie_crawl": ("zombie_crawl", "zombie_crawllunge"),
    "zombie_lunge": ("zombie_climbwindowlunge", "zombie_lunge"),
}

# Arquétipos de roupas 3D skinned (caminhos relativos a media/models_X/Skinned/Clothes/ e media/textures/Clothes/)
PZ_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "survivor_default": {
        "role": "survivor",
        "label": "Sobrevivente Padrão",
        "clothes_3d": [
            {"model": "Bob_Jacket.x", "texture": "Jacket/CoatArmy.png"},
        ],
    },
    "firefighter": {
        "role": "survivor",
        "label": "Bombeiro",
        "clothes_3d": [
            {"model": "Bob_Jacket.x", "texture": "Jacket/Jacket_Fireman.png"},
        ],
    },
    "police": {
        "role": "survivor",
        "label": "Policial",
        "clothes_3d": [
            {"model": "Bob_BulletVest.x", "texture": "BulletVest/BulletVest_Police.png"},
        ],
    },
    "civilian_zombie": {
        "role": "zombie",
        "label": "Zumbi Civil",
        "clothes_3d": [
            {"model": "Bob_HoodieDOWN.x", "texture": "Hoodie/HoodieDOWN.png"},
        ],
    },
    "worker_zombie": {
        "role": "zombie",
        "label": "Zumbi Operário",
        "clothes_3d": [
            {"model": "Bob_BoilerSuit.X", "texture": "BolierSuit/Boilersuit_Blue.png"},
        ],
    },
}


def _normalize_text(raw: str) -> str:
    txt = unicodedata.normalize("NFD", str(raw or "").lower())
    return "".join(ch for ch in txt if unicodedata.category(ch) != "Mn")


_STRICT_CATEGORIES = frozenset(
    {"walk", "run", "sprint", "climb_window", "climb_window_start", "climb_window_end", "zombie_walk", "zombie_run"}
)
# Variantes que nunca servem de locomoção/travessia padrão: diagonais, de costas, agachadas, esbarrões
# e a subida por corda (`Grab`/`GrabIn`), cuja raiz fica virada 180° em relação às demais.
_VARIANT_RE = re.compile(r"\d+[lr](?:_|$)|diag|strafe|back|bwd|sneak|crouch|grab|bump|turn|trees|low(?:_|$)|obs")


def is_locomotion_variant(name: str) -> bool:
    """`True` para clipes que não podem representar `walk`, `run`, `sprint` ou `climb_window` comuns."""
    return bool(_VARIANT_RE.search(os.path.splitext(os.path.basename(str(name or "")))[0].lower()))


def classify_pz_native_anim(filename: str, is_zombie_dir: bool = False) -> Optional[str]:
    """Classifica um arquivo `.X` oficial do PZ em uma categoria semântica de ação."""
    cat = _classify_by_name(filename, is_zombie_dir)
    if cat in _STRICT_CATEGORIES and is_locomotion_variant(filename):
        return None
    return cat


def _classify_by_name(filename: str, is_zombie_dir: bool = False) -> Optional[str]:
    stem = os.path.splitext(os.path.basename(str(filename or "")))[0].lower()
    if not stem:
        return None

    if is_zombie_dir or stem.startswith("zombie"):
        if "bite" in stem and "fail" not in stem and "react" not in stem and "low" not in stem:
            return "zombie_bite"
        if "lunge" in stem and "climb" not in stem and "react" not in stem and "idle" not in stem and "low" not in stem:
            return "zombie_attack"
        if "crawl" in stem:
            return "zombie_crawl"
        if ("attack" in stem or "scratch" in stem or "grab" in stem) and "fail" not in stem and "crawl" not in stem:
            return "zombie_attack"
        if "sprint" in stem or "run" in stem:
            return "zombie_run"
        if "walk" in stem or "shambl" in stem:
            if "stumble" in stem or "crawl" in stem or "death" in stem:
                return None
            return "zombie_walk"
        if "idle" in stem or "stand" in stem:
            if any(b in stem for b in ("eat", "sit", "ground", "crawl", "sleep", "lay", "lie", "death", "fall", "againstwall", "floor", "onknees", "to_")):
                return None
            return "zombie_idle"
        return None

    # Bloqueia animações sentadas/veículo/deitadas fora de fall/death/crawl
    if any(b in stem for b in ("sit", "sleep", "vehicle", "driv", "lookleft", "lookright", "lookup", "lookdown")):
        return None

    if stem.startswith("bob_climbwindowstart") or stem == "bob_climbwindowgrab":
        return "climb_window_start"
    if stem == "bob_climbwindowend" or stem == "bob_vaultover_end":
        return "climb_window_end"
    if "climbwindow" in stem and "back" not in stem and "fall" not in stem and "end" not in stem:
        return "climb_window"
    if "climbfence" in stem and "fall" not in stem:
        return "climb_window"
    if "idlepour" in stem:
        return "pour_water"
    if stem == "bob_water_gardenspray" or stem == "bob_idletoaim2h_heavy":
        return "extinguish"
    if stem.startswith("bob_idleext") and "1hand" not in stem:
        return "look_around"
    if "looting_mid" in stem or "looting_high" in stem:
        return "loot_mid"
    if "looting_low" in stem or "duffelbag_loot" in stem:
        return "loot_low"
    if "bandage" in stem:
        return "bandage"
    if "shove" in stem:
        return "push"
    if "handgun" in stem and ("aim" in stem or "shoot" in stem or "fire" in stem):
        return "aim_handgun"
    if "attack" in stem and ("1hand" in stem or "2hand" in stem or "bat" in stem):
        return "melee_swing"
    if ("hitreact" in stem or "staggerback" in stem) and not any(b in stem for b in ("aim", "bat", "rifle", "gun", "bag", "2h", "1h")):
        return "hit_react"
    if "death" in stem and "walk" not in stem and "run" not in stem:
        return "death"
    if "fall" in stem and "climb" not in stem and "getup" not in stem:
        return "fall"
    if "panic" in stem or "terrified" in stem or "hitreact_01" in stem:
        return "panic"
    if "crouch" in stem and ("idle" in stem or "walk" in stem or "sneak" in stem):
        return "crouch"
    if "sprint" in stem and "to" not in stem:
        return "sprint"
    if ("run" in stem or "running" in stem) and "hitdeath" not in stem and "hitreact" not in stem and "bwd" not in stem and "180" not in stem:
        return "run"
    if ("walk" in stem or "walking" in stem) and "hitdeath" not in stem and "hitreact" not in stem and "bwd" not in stem and "aim" not in stem:
        return "walk"
    if stem == "bob_idle" or (stem.startswith("bob_idle") and "to" not in stem and "loot" not in stem and "sit" not in stem and "aim" not in stem):
        return "idle"
    return None


def _rank_anim_entry(item: Dict[str, Any], category: str) -> Tuple[Any, ...]:
    stem = os.path.splitext(str(item.get("name") or ""))[0].lower()
    prefs = _CANONICAL_PRIORITY.get(category, ())
    pref_idx = len(prefs)
    for i, p in enumerate(prefs):
        if stem == p:
            pref_idx = i
            break
        if stem.startswith(p):
            pref_idx = min(pref_idx, i + 0.5)
    penalty = 0
    for bad in ("back", "bwd", "react", "death", "end", "start", "to", "180", "fall", "alt", "test"):
        if bad in stem and bad not in (prefs[0] if prefs else ""):
            penalty += 1
    return (pref_idx, penalty, len(stem), stem)


def _catalog_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_cache_dir(cache_dir), "pz_anims_catalog.json")


def build_or_load_pz_anim_catalog(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """Indexa `media/anims_X/Bob/` e `Zombie/` (somente leitura) com cache em `pz_anims_catalog.json`."""
    eff_game = get_pz_game_dir(game_dir)
    cat_file = _catalog_path(cache_dir)

    if not force_rebuild and os.path.isfile(cat_file) and os.path.getsize(cat_file) > 10:
        try:
            with open(cat_file, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict) and loaded.get("version") == CATALOG_VERSION:
                return loaded
        except (OSError, ValueError):
            pass

    categories: Dict[str, List[Dict[str, Any]]] = {
        c: [] for c in (*SURVIVOR_CATEGORIES, *ZOMBIE_CATEGORIES)
    }
    total_files = 0
    indexed_count = 0

    for sub, is_zom in (("Bob", False), ("Zombie", True)):
        sub_dir = os.path.join(eff_game, "media", "anims_X", sub) if eff_game else ""
        if not sub_dir or not os.path.isdir(sub_dir):
            continue
        for fname in sorted(os.listdir(sub_dir)):
            if not fname.lower().endswith(".x"):
                continue
            full = os.path.join(sub_dir, fname)
            if not os.path.isfile(full):
                continue
            total_files += 1
            cat = classify_pz_native_anim(fname, is_zombie_dir=is_zom)
            if not cat:
                continue
            entry = {
                "name": os.path.splitext(fname)[0],
                "filename": fname,
                "path": full,
                "category": cat,
                "source": sub,
            }
            categories[cat].append(entry)
            indexed_count += 1

    for cat_key, items in categories.items():
        items.sort(key=lambda it: _rank_anim_entry(it, cat_key))
        # Mantém até os 8 melhores por categoria para deixar o JSON enxuto e rápido
        categories[cat_key] = items[:8]

    result = {
        "version": CATALOG_VERSION,
        "game_dir": eff_game,
        "total_scanned_files": total_files,
        "indexed_count": indexed_count,
        "categories": categories,
    }

    try:
        os.makedirs(os.path.dirname(cat_file), exist_ok=True)
        tmp = f"{cat_file}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, cat_file)
    except OSError:
        pass
    return result


_NEGATION_PREFIX_RE = re.compile(r"\b(?:nunca|nao|sem|jamais|evite|evitar|nem)\b[^.,;!?]*$")


def _has_positive_word(text: str, *patterns: str) -> bool:
    """Retorna True se algum padrão ocorrer sem negação imediata na mesma oração."""
    for pat in patterns:
        for m in re.finditer(pat, text):
            prefix = text[max(0, m.start() - 28):m.start()]
            if _NEGATION_PREFIX_RE.search(prefix):
                continue
            return True
    return False


def pick_pz_native_animation(
    role: str,
    scene_spec: Optional[Dict[str, Any]] = None,
    catalog: Optional[Dict[str, Any]] = None,
    scene_index: int = 0,
    theme: str = "",
    has_window: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """Escolhe a animação oficial `Bip01` mais fiel à ação descrita na cena (com suporte a negação)."""
    cat_obj = catalog if catalog is not None else build_or_load_pz_anim_catalog()
    cats: Dict[str, List[Dict[str, Any]]] = (cat_obj or {}).get("categories") or {}
    if not cats:
        return None

    sc = scene_spec or {}
    role_low = str(role or "survivor").strip().lower()
    mood = str(sc.get("scene_mood") or "").strip().lower()
    env = str(sc.get("environment") or "").strip().lower()
    theme_low = str(theme or "").strip().lower()
    is_interior = (
        theme_low in ("safehouse_kitchen", "safehouse_living", "safehouse_bedroom", "corridor_interior", "corridor_panic")
        or (not theme_low and env.startswith(("safehouse", "corridor")))
    )
    text = _normalize_text(
        " ".join(str(sc.get(k) or "") for k in ("headline", "subheadline", "narration", "broll_tag"))
    )

    def _has_word(*patterns: str) -> bool:
        return any(re.search(pat, text) for pat in patterns)

    if role_low == "zombie":
        # Para o zumbi, a narração costuma dizer "evite a mordida" (o zumbi tenta morder!)
        if _has_word(r"\bmord\w*", r"\bbite\b"):
            prefs = ("zombie_bite", "zombie_attack", "zombie_walk")
        elif _has_word(r"\bataq\w*", r"\barranh\w*", r"\bagarr\w*"):
            prefs = ("zombie_attack", "zombie_bite", "zombie_walk")
        elif _has_word(r"\blunge\b", r"\bsalt\w*", r"\bpul\w*", r"\bjanela\b"):
            prefs = ("zombie_lunge", "zombie_attack", "zombie_walk")
        elif _has_word(r"\brastej\w*", r"\bcrawl\w*"):
            prefs = ("zombie_crawl", "zombie_walk")
        elif mood == "urgent" and _has_word(r"\bhordas?\b", r"\bcorredor\b", r"\bcorre\w*"):
            prefs = ("zombie_run", "zombie_walk", "zombie_idle")
        else:
            prefs = ("zombie_walk", "zombie_idle", "zombie_run")
    else:
        window_allowed = bool(has_window) if has_window is not None else (not theme_low)
        wants_window_climb = _has_positive_word(
            text, r"\bpula\b", r"\bpular\b", r"\bpule\b", r"\bjanela\b", r"\bescal\w*", r"\bcerca\b"
        )
        if window_allowed and wants_window_climb:
            prefs = ("climb_window", "walk", "idle")
        elif _has_positive_word(text, r"\bcurativo\w*", r"\bbandage\w*", r"\bferimento\w*", r"\bsangramento\b"):
            prefs = ("bandage", "idle")
        elif _has_positive_word(text, r"\bempurr\w*", r"\bshove\b"):
            prefs = ("push", "melee_swing", "idle")
        elif _has_positive_word(text, r"\bpistola\w*", r"\barmas?\b", r"\batiro\w*", r"\batir\w*", r"\bmira\b", r"\bmirar\b", r"\btiros?\b"):
            prefs = ("aim_handgun", "idle")
        elif _has_positive_word(text, r"\bgolpe\w*", r"\btaco\b", r"\bmachado\b", r"\bbate\b", r"\bbater\b"):
            prefs = ("melee_swing", "push", "idle")
        elif _has_positive_word(text, r"\bchao\b", r"\bcaixas?\b", r"\babaix\w*", r"\bmochila\b"):
            prefs = ("loot_low", "loot_mid", "crouch", "idle")
        elif _has_positive_word(text, r"\bapague\b", r"\bapagar\b", r"\bpegar\b", r"\bpegue\b"):
            prefs = ("loot_mid", "idle", "walk")
        elif _has_positive_word(text, r"\bagach\w*", r"\bfurtiv\w*", r"\bsilenc\w*"):
            prefs = ("crouch", "idle", "walk")
        elif (not is_interior) and _has_positive_word(text, r"\bsprint\b", r"\bdispar\w*", r"\bcorrer\b", r"\bcorrendo\b", r"\bfugir\b", r"\bfuga\b", r"\bfoge\b"):
            prefs = ("sprint", "run", "panic", "walk")
        elif is_interior:
            prefs = ("idle", "walk")
        else:
            prefs = ("idle", "walk")

    for cname in prefs:
        items = cats.get(cname) or []
        valid = [it for it in items if it.get("path") and os.path.isfile(str(it["path"]))]
        if not valid:
            continue
        if cname == "idle" or (cname in _STRICT_CATEGORIES and not cname.startswith("zombie_")):
            return dict(valid[0])
        return dict(valid[abs(int(scene_index)) % min(len(valid), 2)])
    return None


def resolve_pz_archetype(
    scenes_or_scene: Any,
    role: str = "survivor",
    game_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Escolhe um arquétipo temático coerente e resolve caminhos reais de roupas 3D skinned."""
    role_low = "zombie" if str(role or "").strip().lower() == "zombie" else "survivor"
    items = scenes_or_scene if isinstance(scenes_or_scene, (list, tuple)) else [scenes_or_scene or {}]
    blob = _normalize_text(
        " ".join(
            f"{sc.get('headline') or ''} {sc.get('narration') or ''} {sc.get('broll_tag') or ''}"
            for sc in items
            if isinstance(sc, dict)
        )
    )

    if role_low == "zombie":
        arch_id = "worker_zombie" if any(k in blob for k in ("obra", "oficina", "garagem", "fabrica", "extintor")) else "civilian_zombie"
    else:
        if any(k in blob for k in ("bombeir", "incendio", "fogo", "extintor", "queim")):
            arch_id = "firefighter"
        elif any(k in blob for k in ("polic", "delegac", "arma", "pistola", "tiro")):
            arch_id = "police"
        else:
            arch_id = "survivor_default"

    arch = PZ_ARCHETYPES[arch_id]
    eff_game = get_pz_game_dir(game_dir)
    clothes_models_dir = os.path.join(eff_game, "media", "models_X", "Skinned", "Clothes") if eff_game else ""
    clothes_tex_dir = os.path.join(eff_game, "media", "textures", "Clothes") if eff_game else ""

    resolved_clothes: List[Dict[str, str]] = []
    for cl in arch["clothes_3d"]:
        model_p = os.path.join(clothes_models_dir, cl["model"]) if clothes_models_dir else ""
        tex_p = os.path.join(clothes_tex_dir, cl["texture"]) if clothes_tex_dir else ""
        if model_p and os.path.isfile(model_p):
            resolved_clothes.append(
                {
                    "model_path": model_p,
                    "texture_path": tex_p if (tex_p and os.path.isfile(tex_p)) else "",
                }
            )
    # Fallback seguro para jaqueta básica se o arquétipo específico não existir na build
    if not resolved_clothes and role_low == "survivor" and clothes_models_dir:
        fb_m = os.path.join(clothes_models_dir, "Bob_Jacket.x")
        fb_t = os.path.join(clothes_tex_dir, "Jacket", "CoatArmy.png")
        if os.path.isfile(fb_m):
            resolved_clothes.append(
                {
                    "model_path": fb_m,
                    "texture_path": fb_t if os.path.isfile(fb_t) else "",
                }
            )

    return {
        "id": arch_id,
        "role": role_low,
        "label": arch["label"],
        "clothes_3d": resolved_clothes,
    }


def count_skinned_clothes(game_dir: Optional[str] = None) -> int:
    eff_game = get_pz_game_dir(game_dir)
    cl_dir = os.path.join(eff_game, "media", "models_X", "Skinned", "Clothes") if eff_game else ""
    if not cl_dir or not os.path.isdir(cl_dir):
        return 0
    return sum(1 for fname in os.listdir(cl_dir) if fname.lower().endswith(".x"))


# ---------------------------------------------------------------------------
# Catálogo completo (todas as animações humanas e de zumbi do jogo)
# ---------------------------------------------------------------------------

FULL_CATALOG_VERSION = "2.0"
FULL_CATALOG_FILENAME = "pz_anims_full_catalog.json"
FULL_CATALOG_FPS = 24
_FULL_ANIM_DIRS = (("Bob", "survivor"), ("Kate", "survivor"), ("Zombie", "zombie"))
_FULL_ANIMSET_DIRS = ("player", "player-vehicle", "player-avatar", "zombie", "zombie-crawler")

ANIM_TAGS: Tuple[str, ...] = (
    "idle", "walk", "run", "sneak", "loot", "cook", "pour", "extinguish", "climb_window", "open_door",
    "melee_swing", "firearm_aim", "firearm_shoot", "reload", "bandage_heal", "carpentry_build", "farm_dig",
    "chop_tree", "eat_drink", "panic", "hit_react", "death", "zombie_idle", "zombie_walk", "zombie_attack",
    "zombie_bite",
)

# Alturas do osso raiz `Bip01` em metros do rig (medidas nas próprias animações oficiais).
_HEIGHT_PRONE_MAX = 0.16
_HEIGHT_STANDING_MIN = 0.44

_BIP01_BLOCK_RE = re.compile(rb"\{\s*Bip01\s*\}")
_NEXT_ANIM_RE = re.compile(rb"\n\s*Animation\b[^{]*\{")
_ANIM_KEY_RE = re.compile(rb"AnimationKey[^{]*\{\s*(\d+)\s*;\s*(\d+)\s*;")
_KEY_ENTRY_RE = re.compile(rb"(\d+)\s*;\s*\d+\s*;\s*([^;]+);")
_TICKS_RE = re.compile(rb"AnimTicksPerSecond\s*\{\s*(\d+)")

_SEATED_NAME_RE = re.compile(
    r"(?:sit|_sat(?:_|$)|sat(?:chair|idle|to|_)|seated|sleep|asleep|awake|(?:^|_)bed|onbed|onback|onfront|"
    r"prone|pushup|burpee|driv(?!er)|vehicle|passenger|deadbody|deadidle|onground|knockeddown|getup|"
    r"layin|laydown|(?:^|_)lay|lying)"
)
# Termos ambíguos: só indicam chão/assento quando a altura medida também não é de alguém em pé.
_SEATED_HINT_RE = re.compile(r"(?:floor|crawl|look(?:left|right|up|down))")
_SEATED_ANIMSET_DIRS = {
    "sitext", "sitonground", "sitonground-sitting", "sitonground-sitting-warmhands", "sitonfurniture",
    "onbed", "onground", "deadbody", "player-vehicle", "zombie-crawler",
}
_CROUCH_NAME_RE = re.compile(r"(?:sneak|crouch|looting_low|low(?:idle|walk|run)|(?:idle|walk|run)low|kneel|dig_trowel|dig_hand)")
_ONE_SHOT_NAME_RE = re.compile(
    r"(?:death|hitreact|stagger|climb|vault|shove|attack|stomp|swing|lunge|bite|getup|fall|trip|"
    r"open|close|smash|reload|rack|throw|pickup|equip|holster|jump|land|bump|180|turn|start|end(?:_|$)|"
    r"shoot|fire(?:_|$)|recoil|success|fail)"
)
_TRANSITION_NAME_RE = re.compile(r"(?:[a-z0-9]To[A-Z])")

# (tag, padrão no nome, padrão que desqualifica)
_SURVIVOR_TAG_RULES: Tuple[Tuple[str, str, str], ...] = (
    ("climb_window", r"climbwindow|climbthroughwindow", r""),
    ("open_door", r"door|openwindow|window_open|garage", r"climb"),
    ("chop_tree", r"choptree|chopdowntree|cuttree|sawlog|felltree", r""),
    ("farm_dig", r"(?:^|_)(?:idle)?dig|shovel|_hoe|scythe|rake|pickaxe|plough|gardenspray", r""),
    ("carpentry_build", r"hammer|build|(?<!chain)(?<!ch)saw(?!n)|screwdriver|weld|blowtorch|sledge.*(?:build|remove)|paint(?!orso)|plaster|disassembl", r"hitreact|death"),
    ("cook", r"chopfood|cook|stir|knead|grill|makingfood|slicefood", r""),
    ("extinguish", r"extinguish|gardenspray|spray", r"paint"),
    ("pour", r"pour|refuel|wateringcan|gardenspray|fillbucket", r""),
    ("eat_drink", r"(?<![brwhd])eat|drink|smok|pill", r"creature"),
    ("bandage_heal", r"bandage|(?:^|_)heal|stitch|firstaid|disinfect|splint|medical", r""),
    ("reload", r"reload|rack|unload|insertmag|ejectmag|loadmag|insertbullet|bulletsinmag", r"track|cracked|offrack"),
    ("firearm_shoot", r"shoot|(?:handgun|rifle|shotgun|firearm).*(?:fire|recoil)|(?:attack|fire).*(?:handgun|rifle|shotgun)", r"hitreact|death|campfire|shove"),
    ("firearm_aim", r"aim.*(?:handgun|rifle|shotgun|firearm|gun)|(?:handgun|rifle|shotgun|firearm|gun).*aim|idlehandgun", r"hitreact|death|begun|shove"),
    ("melee_swing", r"attack|(?:^|_)swing|stab|smash|overhead", r"hitreact|death|handgun|rifle|shotgun|floor.*react|window|shove|cough"),
    ("shove", r"shove(?!l)", r"hitreact|death"),
    ("loot", r"loot|rummag|search|forag|pickup(?!body)|trapcheck", r"body|corpse"),
    ("hit_react", r"hitreact|stagger|flinch|bumped|gethit|bitten|beingbit", r"death"),
    ("death", r"death|(?:^|_)die|killed|suicide", r""),
    ("panic", r"panic|terrif|scared|cower|surrender|fear", r""),
    ("sneak", r"sneak|crouch", r""),
    ("sprint", r"sprint", r"to[a-z]*idle"),
    ("run", r"run(?!e)|sprint", r"hitreact|death|bwd|180|turn|trip|bump|fall|drunk"),
    ("walk", r"walk|strafe", r"hitreact|death|bwd|180|turn|trip|bump|fall|walkie|drunk"),
    ("idle", r"idle", r"loot|pour|chop|hammer|saw|eat|drink|dig|bandage|reload|aim|hitreact|death|180|turn|paint|smok|read|fish|weld|build|bored"),
)
_ZOMBIE_TAG_RULES: Tuple[Tuple[str, str, str], ...] = (
    ("zombie_bite", r"bite|biting", r"react|fail"),
    ("zombie_attack", r"lunge|attack|scratch|grab|bite|thump|bash|claw|door", r"react|fail|death"),
    ("zombie_walk", r"walk|shambl|(?:^|_)run|sprint", r"react|death|stumble|bump|180|turn|trip|fall"),
    ("zombie_idle", r"idle|stand", r"react|death|eat|againstwall|180|turn|knees|fall"),
    ("zombie_eat", r"eat|feed", r"react|death"),
    ("hit_react", r"hitreact|stagger|react|knock", r"death"),
    ("death", r"death|(?:^|_)die|killed", r""),
    ("climb_window", r"climbwindow", r""),
    ("open_door", r"door", r""),
)

# Preferência canônica por tag: primeiro nome existente vence.
_FULL_CANONICAL: Dict[str, Tuple[str, ...]] = {
    "idle": ("bob_idle",),
    "walk": ("bob_walk",),
    "run": ("bob_run",),
    "sprint": ("bob_sprint", "bob_run"),
    "sneak": ("bob_walksneak", "bob_idlesneak"),
    "loot": ("bob_idlelooting_mid", "bob_idlelooting_high", "bob_idlelooting_low"),
    "cook": ("bob_idlechopfood", "bob_idlemakingfood"),
    "pour": ("bob_idlepour_bottle", "bob_idlepour_bucket", "bob_water_gardenspray"),
    "extinguish": ("bob_water_gardenspray",),
    "climb_window": ("bob_climbwindow", "bob_climbwindowstart"),
    "open_door": ("bob_opendoor", "bob_crowbar_door", "bob_openwindow"),
    "melee_swing": ("bob_attack1hand01_hit", "bob_attack2hand01_hit", "bob_attackbat01_hit"),
    "firearm_aim": ("bob_idleaimhandgun", "bob_idleaimrifle"),
    "firearm_shoot": ("bob_shoothandgun", "bob_attackhandgun", "bob_attackrifle"),
    "reload": ("bob_reload_handgun", "bob_reload_rifle"),
    "bandage_heal": ("bob_bandageupperbody", "bob_bandageleftarm", "bob_bandage"),
    "carpentry_build": ("bob_idlehammering", "bob_idlehammer"),
    "farm_dig": ("bob_dig_shovel", "bob_dig_hoe", "bob_dig_trowel"),
    "chop_tree": ("bob_idlechopdowntree",),
    "eat_drink": ("bob_idleeating_hand", "bob_idleeating", "bob_idledrink"),
    "panic": ("bob_panic", "bob_hitreact_01"),
    "hit_react": ("bob_hitreact_01", "bob_staggerback_3m", "zombie_hitreact"),
    "death": ("bob_enddeath", "bob_death", "zombie_death"),
    "shove": ("bob_shove",),
    "zombie_idle": ("zombie_idle",),
    "zombie_walk": ("zombie_walk1", "zombie_walk"),
    "zombie_attack": ("zombie_lunge", "zombie_attack"),
    "zombie_bite": ("zombie_bite_success", "zombie_bite"),
}

# Sinônimos aceitos (ações do roteiro, inglês e português) -> tag do catálogo.
_TAG_ALIASES: Dict[str, str] = {
    "idle_alert": "idle", "look_around": "idle", "parado": "idle", "observar": "idle",
    "andar": "walk", "caminhar": "walk", "correr": "run", "fugir": "run", "flee": "run", "flee_door": "run",
    "agachar": "sneak", "furtivo": "sneak", "crouch": "sneak",
    "loot_mid": "loot", "loot_low": "loot", "saquear": "loot", "vasculhar": "loot",
    "cozinhar": "cook", "pour_water": "pour", "despejar": "pour", "apagar_fogo": "extinguish",
    "climb_window_out": "climb_window", "climb_window_start": "climb_window", "climb_window_end": "climb_window",
    "pular_janela": "climb_window", "door": "open_door", "abrir_porta": "open_door",
    "melee": "melee_swing", "attack": "melee_swing", "golpear": "melee_swing",
    "aim": "firearm_aim", "aim_handgun": "firearm_aim", "mirar": "firearm_aim",
    "shoot": "firearm_shoot", "atirar": "firearm_shoot", "recarregar": "reload",
    "bandage": "bandage_heal", "heal": "bandage_heal", "curar": "bandage_heal", "curativo": "bandage_heal",
    "build": "carpentry_build", "carpentry": "carpentry_build", "construir": "carpentry_build",
    "dig": "farm_dig", "farm": "farm_dig", "cavar": "farm_dig", "plantar": "farm_dig",
    "cortar_arvore": "chop_tree", "eat": "eat_drink", "drink": "eat_drink", "comer": "eat_drink", "beber": "eat_drink",
    "push": "shove", "empurrar": "shove", "morrer": "death", "zombie_run": "zombie_walk", "zombie_lunge": "zombie_attack",
}

_PROP_RULES: Tuple[Tuple[str, str], ...] = (
    ("handgun", r"handgun|pistol|revolver"),
    ("rifle", r"rifle|shotgun|firearm|2hgun"),
    ("spear", r"spear"),
    ("chainsaw", r"chainsaw"),
    ("bat", r"bat(?:_|\d|$)|(?:run|walk|idle|aim|sprint)bat"),
    ("two_hand", r"2h|2hand|heavy"),
    ("one_hand", r"1h|1hand"),
    ("bag", r"duffel|bag(?:_|$)"),
    ("body", r"dragg|corpse|grapple|pickupbody|throwbody"),
)

_FULL_CATALOG_MEMORY: Dict[str, Dict[str, Any]] = {}


def required_prop(stem_low: str) -> str:
    """Objeto que o clipe pressupõe nas mãos (`""` quando pode ser usado de mãos livres)."""
    for prop, pat in _PROP_RULES:
        if re.search(pat, stem_low):
            return prop
    return ""


def _read_root_track(path: str) -> Dict[str, Any]:
    """Lê só a trilha de posição do `Bip01` de um `.X` ASCII: altura por quadro e duração real."""
    out: Dict[str, Any] = {"heights": [], "seconds": 0.0}
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return out
    ticks_found = _TICKS_RE.findall(data)
    ticks = float(ticks_found[-1]) if ticks_found else 4800.0
    block = _BIP01_BLOCK_RE.search(data)
    if block is None or ticks <= 0:
        return out
    nxt = _NEXT_ANIM_RE.search(data, block.end())
    limit = nxt.start() if nxt else len(data)
    last_tick = 0
    for key in _ANIM_KEY_RE.finditer(data, block.end(), limit):
        end = data.find(b"}", key.end())
        entries = _KEY_ENTRY_RE.findall(data, key.end(), end if end > 0 else limit)
        if not entries:
            continue
        last_tick = max(last_tick, int(entries[-1][0]))
        if int(key.group(1)) != 2:
            continue
        for _tick, raw in entries:
            parts = raw.split(b",")
            if len(parts) >= 3:
                try:
                    out["heights"].append(float(parts[2]))
                except ValueError:
                    continue
    out["seconds"] = last_tick / ticks
    return out


def _scan_animsets(game_dir: str) -> Dict[str, Dict[str, Any]]:
    """Indexa os XMLs de `AnimSets`: em quais estados e com qual repetição cada animação é usada."""
    root = os.path.join(game_dir, "media", "AnimSets") if game_dir else ""
    refs: Dict[str, Dict[str, Any]] = {}
    for top in _FULL_ANIMSET_DIRS:
        base = os.path.join(root, top)
        if not root or not os.path.isdir(base):
            continue
        for cur, _dirs, files in os.walk(base):
            state = os.path.relpath(cur, base).replace("\\", "/").split("/")[0].lower()
            for fname in files:
                if not fname.lower().endswith(".xml"):
                    continue
                try:
                    with open(os.path.join(cur, fname), "r", encoding="utf-8", errors="replace") as fh:
                        xml = fh.read()
                except OSError:
                    continue
                looped = not re.search(r"<m_Looped>\s*false\s*</m_Looped>", xml, re.IGNORECASE)
                actions = re.findall(
                    r"<m_Name>\s*PerformingAction\s*</m_Name>.*?<m_(?:String)?Value>\s*([^<]+?)\s*</m_(?:String)?Value>",
                    xml,
                    re.DOTALL,
                )
                for anim in re.findall(r"<m_AnimName>\s*([^<]+?)\s*</m_AnimName>", xml):
                    rec = refs.setdefault(anim.lower(), {"states": set(), "actions": set(), "loop": 0, "once": 0})
                    rec["states"].add(top if state == "." or top != "player" else state)
                    rec["actions"].update(actions)
                    rec["loop" if looped else "once"] += 1
    return refs


def _classify_posture(stem_low: str, heights: Sequence[float], states: Sequence[str]) -> Dict[str, str]:
    """Postura pela altura real do `Bip01`, corrigida pelo nome e pelo estado do AnimSet."""

    def _band(value: float) -> str:
        if value < _HEIGHT_PRONE_MAX:
            return "sitting_or_prone"
        return "standing" if value >= _HEIGHT_STANDING_MIN else "crouching"

    seated = bool(_SEATED_NAME_RE.search(stem_low)) or (bool(states) and set(states) <= _SEATED_ANIMSET_DIRS)
    ordered = sorted(heights)
    if not seated and _SEATED_HINT_RE.search(stem_low):
        seated = not ordered or _band(ordered[len(ordered) // 2]) != "standing"
    if not heights:
        base = "sitting_or_prone" if seated else ("crouching" if _CROUCH_NAME_RE.search(stem_low) else "standing")
        return {"posture": base, "start_posture": base, "end_posture": base}
    median = _band(ordered[len(ordered) // 2])
    start, end = _band(heights[0]), _band(heights[-1])
    crouch_name = bool(_CROUCH_NAME_RE.search(stem_low))
    if seated:
        posture = "sitting_or_prone"
    elif median == "sitting_or_prone":
        posture = median
    elif crouch_name:
        posture = "crouching"
    elif ordered[0] < _HEIGHT_PRONE_MAX and end == "sitting_or_prone":
        # Termina no chão (queda/morte): não serve como ação em pé
        posture = "sitting_or_prone"
    else:
        posture = median
    return {"posture": posture, "start_posture": "sitting_or_prone" if seated and start != "standing" else start, "end_posture": end}


def _classify_playback(stem: str, heights: Sequence[float], ref: Optional[Dict[str, Any]]) -> str:
    if ref and ref["once"] and ref["once"] >= ref["loop"]:
        return "one_shot"
    low = stem.lower()
    if _TRANSITION_NAME_RE.search(stem) or _ONE_SHOT_NAME_RE.search(low):
        return "one_shot"
    if len(heights) >= 2 and abs(heights[-1] - heights[0]) > 0.05:
        return "one_shot"
    return "loop"


def _tags_for_anim(stem_low: str, actor_type: str, ref: Optional[Dict[str, Any]]) -> List[str]:
    rules = _ZOMBIE_TAG_RULES if actor_type == "zombie" else _SURVIVOR_TAG_RULES
    tags = [tag for tag, pat, ban in rules if re.search(pat, stem_low) and not (ban and re.search(ban, stem_low))]
    if ref and actor_type != "zombie":
        # O estado/ação do AnimSet completa a semântica quando o nome é genérico
        ctx = " ".join(sorted(ref["actions"])).lower()
        for tag, pat, ban in rules:
            if tag in ("idle", "walk", "run", "sprint", "sneak", "death", "hit_react", "melee_swing"):
                continue
            if tag not in tags and ctx and re.search(pat, ctx) and not (ban and re.search(ban, ctx)):
                tags.append(tag)
        if "climbwindow" in ref["states"] and "climb_window" not in tags:
            tags.append("climb_window")
    return tags


def _list_anim_sources(game_dir: str) -> List[Tuple[str, str, str, int, int]]:
    """Lista `(caminho, relativo, tipo_ator, mtime_ns, tamanho)` de todos os `.X`, inclusive subpastas."""
    root = os.path.join(game_dir, "media", "anims_X") if game_dir else ""
    found: List[Tuple[str, str, str, int, int]] = []

    def _walk(folder: str, actor: str) -> None:
        with os.scandir(folder) as entries:
            for entry in sorted(entries, key=lambda e: e.name.lower()):
                if entry.is_dir():
                    _walk(entry.path, actor)
                elif entry.name.lower().endswith(".x"):
                    st = entry.stat()
                    kind = "zombie" if entry.name.lower().startswith("zombie") else actor
                    rel = os.path.relpath(entry.path, root).replace("\\", "/")
                    found.append((entry.path, rel, kind, int(st.st_mtime_ns), int(st.st_size)))

    for sub, actor in _FULL_ANIM_DIRS:
        folder = os.path.join(root, sub)
        if root and os.path.isdir(folder):
            _walk(folder, actor)
    return found


def _full_catalog_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_cache_dir(cache_dir), FULL_CATALOG_FILENAME)


def _animsets_signature(game_dir: str) -> str:
    root = os.path.join(game_dir, "media", "AnimSets") if game_dir else ""
    newest, count = 0, 0
    for top in _FULL_ANIMSET_DIRS:
        base = os.path.join(root, top)
        if not root or not os.path.isdir(base):
            continue
        for cur, _dirs, files in os.walk(base):
            count += len(files)
            newest = max(newest, int(os.stat(cur).st_mtime_ns))
    return f"{count}:{newest}"


def build_full_anim_catalog(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """Cataloga todas as animações de sobrevivente e zumbi (somente leitura no jogo).

    O cache é incremental: só relê os `.X` cujo `mtime` ou tamanho mudou.
    """
    eff_game = get_pz_game_dir(game_dir) or ""
    cat_file = _full_catalog_path(cache_dir)
    sources = _list_anim_sources(eff_game)
    signature = hashlib.sha1(
        json.dumps([FULL_CATALOG_VERSION, _animsets_signature(eff_game), [(s[1], s[3], s[4]) for s in sources]]).encode("utf-8")
    ).hexdigest()

    previous: Dict[str, Any] = {}
    if os.path.isfile(cat_file):
        try:
            with open(cat_file, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                previous = loaded
        except (OSError, ValueError):
            previous = {}
    if not force_rebuild and previous.get("signature") == signature and previous.get("game_dir") == eff_game:
        return previous
    if not sources:
        # Jogo ausente: não sobrescreve um catálogo bom já gravado
        return {
            "version": FULL_CATALOG_VERSION, "game_dir": eff_game, "signature": signature, "fps": FULL_CATALOG_FPS,
            "total_animations": 0, "totals": {}, "animations": [],
        }

    known: Dict[str, Dict[str, Any]] = {}
    if not force_rebuild:
        known = {
            str(a.get("rel_path")): a
            for a in (previous.get("animations") or [])
            if isinstance(a, dict) and isinstance(a.get("heights"), list)
        }

    def _track(src: Tuple[str, str, str, int, int]) -> Dict[str, Any]:
        old = known.get(src[1])
        if old and old.get("mtime_ns") == src[3] and old.get("size") == src[4]:
            return {"heights": old["heights"], "seconds": float(old.get("duration_sec") or 0.0)}
        track = _read_root_track(src[0])
        hs = track["heights"]
        # Guarda no máximo 9 amostras: basta para reclassificar sem reler o arquivo
        if len(hs) > 9:
            hs = [hs[round(i * (len(hs) - 1) / 8)] for i in range(9)]
        return {"heights": [round(h, 4) for h in hs], "seconds": track["seconds"]}

    with ThreadPoolExecutor(max_workers=8) as pool:
        tracks = list(pool.map(_track, sources))
    refs = _scan_animsets(eff_game)

    animations: List[Dict[str, Any]] = []
    totals: Dict[str, Dict[str, int]] = {"posture": {}, "playback": {}, "actor_type": {}, "tags": {}}
    for (path, rel, actor, mtime_ns, size), track in zip(sources, tracks):
        stem = os.path.splitext(os.path.basename(path))[0]
        low = stem.lower()
        ref = refs.get(low)
        states = sorted(ref["states"]) if ref else []
        heights = track["heights"]
        tags = _tags_for_anim(low, actor, ref)
        entry = {
            "name": stem,
            "filename": os.path.basename(path),
            "path": path,
            "rel_path": rel,
            "actor_type": actor,
            **_classify_posture(low, heights, states),
            "playback": _classify_playback(stem, heights, ref),
            "duration_sec": round(track["seconds"], 4),
            "duration_frames": max(1, int(round(track["seconds"] * FULL_CATALOG_FPS))),
            "root_height_mean": round(sum(heights) / len(heights), 4) if heights else None,
            "root_height_min": min(heights) if heights else None,
            "heights": heights,
            "tags": tags,
            "requires_prop": required_prop(low),
            "animset_states": states,
            "mtime_ns": mtime_ns,
            "size": size,
        }
        animations.append(entry)
        for field in ("posture", "playback", "actor_type"):
            totals[field][entry[field]] = totals[field].get(entry[field], 0) + 1
        for tag in tags:
            totals["tags"][tag] = totals["tags"].get(tag, 0) + 1

    result = {
        "version": FULL_CATALOG_VERSION,
        "game_dir": eff_game,
        "signature": signature,
        "fps": FULL_CATALOG_FPS,
        "total_animations": len(animations),
        "totals": totals,
        "animations": animations,
    }
    try:
        os.makedirs(os.path.dirname(cat_file), exist_ok=True)
        tmp = f"{cat_file}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, cat_file)
    except OSError:
        pass
    return result


def _load_full_catalog_cached() -> Dict[str, Any]:
    """Catálogo completo em memória: a varredura de disco ocorre uma vez por processo e por jogo."""
    key = f"{get_pz_game_dir() or ''}|{get_pz_cache_dir()}"
    if key not in _FULL_CATALOG_MEMORY:
        _FULL_CATALOG_MEMORY[key] = build_full_anim_catalog()
    return _FULL_CATALOG_MEMORY[key]


def _normalize_action_tags(action_or_tags: Any, actor_type: str) -> List[str]:
    raw = [action_or_tags] if isinstance(action_or_tags, str) else list(action_or_tags or ())
    tags: List[str] = []
    for item in raw:
        for piece in re.split(r"[,;|+]", _normalize_text(str(item or ""))):
            key = re.sub(r"[\s\-]+", "_", piece.strip())
            if not key:
                continue
            tag = _TAG_ALIASES.get(key, key)
            if actor_type == "zombie":
                tag = {
                    "idle": "zombie_idle", "walk": "zombie_walk", "run": "zombie_walk",
                    "melee_swing": "zombie_attack", "bite": "zombie_bite",
                }.get(tag, tag)
            if tag not in tags:
                tags.append(tag)
    return tags


def resolve_best_animation(
    action_or_tags: Any,
    actor_type: str = "survivor",
    require_standing: bool = True,
    catalog: Optional[Dict[str, Any]] = None,
    held_prop: str = "",
) -> Optional[Dict[str, Any]]:
    """Resolve a melhor animação oficial para uma ação ou combinação de tags.

    Com `require_standing=True` nunca devolve clipe sentado/deitado. A única exceção é a morte que
    começa em pé, pois a queda ao chão é a própria ação. Devolve `None` se nada for compatível.
    """
    actor = "zombie" if str(actor_type or "").strip().lower() == "zombie" else "survivor"
    wanted = _normalize_action_tags(action_or_tags, actor)
    if not wanted:
        return None
    cat = catalog if catalog is not None else _load_full_catalog_cached()
    prop = str(held_prop or "").strip().lower()
    prop_implied = {
        "firearm_aim": ("handgun", "rifle"), "firearm_shoot": ("handgun", "rifle"), "reload": ("handgun", "rifle"),
        "melee_swing": ("one_hand", "two_hand", "bat"), "chop_tree": ("two_hand", "chainsaw"),
    }
    implied = {p for t in wanted for p in prop_implied.get(t, ())}

    best: Optional[Dict[str, Any]] = None
    best_key: Optional[Tuple[Any, ...]] = None
    for item in cat.get("animations") or ():
        if item.get("actor_type") != actor:
            continue
        tags = item.get("tags") or []
        hits = [t for t in wanted if t in tags]
        if not hits:
            continue
        if require_standing and item.get("posture") == "sitting_or_prone":
            if not ("death" in hits and item.get("start_posture") == "standing"):
                continue
        stem = str(item.get("name") or "").lower()
        if hits[0] in ("walk", "run", "sprint", "climb_window", "zombie_walk") and is_locomotion_variant(stem):
            continue
        pref = 99.0
        for tag in hits:
            names = _FULL_CANONICAL.get(tag, ())
            for i, cand in enumerate(names):
                if stem == cand:
                    pref = min(pref, float(i))
                elif stem.startswith(cand):
                    pref = min(pref, i + 0.5)
        need = str(item.get("requires_prop") or "")
        prop_penalty = 0 if (not need or need == prop or need in implied) else 1
        key = (
            -len(hits),
            wanted.index(hits[0]),
            prop_penalty,
            pref,
            0 if item.get("animset_states") else 1,
            1 if _TRANSITION_NAME_RE.search(str(item.get("name") or "")) else 0,
            0 if item.get("posture") == "standing" else 1,
            len(stem),
            stem,
        )
        if best_key is None or key < best_key:
            best, best_key = item, key
    if best is None:
        return None
    chosen = {k: v for k, v in best.items() if k not in ("heights", "mtime_ns", "size")}
    chosen["matched_tags"] = [t for t in wanted if t in (best.get("tags") or [])]
    return chosen
