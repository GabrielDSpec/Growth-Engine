"""Catálogo semântico offline das animações oficiais `media/anims_X/` e arquétipos de roupas 3D skinned do PZ.

Opera em modo estritamente somente leitura sobre a instalação da Steam.
Salva o índice leve em `I:\\PZ-Assets-Blender\\pz_anims_catalog.json` (fora do Git).
"""

import json
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir

CATALOG_VERSION = "1.4"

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


def classify_pz_native_anim(filename: str, is_zombie_dir: bool = False) -> Optional[str]:
    """Classifica um arquivo `.X` oficial do PZ em uma categoria semântica de ação."""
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
        if cname == "idle":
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
