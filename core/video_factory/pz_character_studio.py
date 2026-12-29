"""Criador de Personagens PZ ("Elenco PZ").

Gerencia:
- Catálogo leve de opções 2D/3D (corpos, roupas, cabelos, barbas, chapéus, mochilas e itens de mão)
  lido em modo ESTRITAMENTE SOMENTE LEITURA da instalação do Project Zomboid na Steam,
  com cache opcional em `I:\\PZ-Assets-Blender\\pz_3d_catalog.json`.
- Persistência atômica dos perfis criados em `media/video_factory/pz_characters.json`.
- Preview 3D real sob demanda via Blender 5.3.1 headless (`blender_studio/render_character_preview.py`),
  com cache por hash em `I:\\PZ-Assets-Blender\\character_previews\\`.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.utils import registrar_log
from core.video_factory import storage as vf_storage
from core.video_factory.pz_anim_catalog import build_or_load_pz_anim_catalog
from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir
from core.video_factory.pz_skin_compositor import (
    build_pz_character_skin,
    detect_pz_rigged_meshes,
    scan_pz_character_textures,
)

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PREVIEW_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "render_character_preview.py")
GLB_EXPORT_SCRIPT_PATH = os.path.join(PROJECT_ROOT, "blender_studio", "export_character_glb.py")
CATALOG_VERSION = "1.0"
PREVIEW_RENDER_VERSION = "1.0"
GLB_EXPORT_VERSION = "1.0"

SIMULATOR_ANIMATION_SLOTS: List[Tuple[str, str]] = [
    ("Idle", "idle"),
    ("Caminhando", "walk"),
    ("Correndo", "run"),
    ("Pânico", "panic"),
    ("Pulando Janela", "climb_window"),
    ("Ataque", "melee_swing"),
    ("Zumbi Andando", "zombie_walk"),
    ("Zumbi Parado", "zombie_idle"),
]

CHARACTER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
PREVIEW_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}\.(?:png|glb)$")
SKIN_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}\.png$")

_CHARS_LOCK = threading.Lock()

HAIR_COLORS: List[Dict[str, Any]] = [
    {"id": "preto", "label": "Preto", "hex": "#1d1b1a", "rgb": [0.06, 0.055, 0.05]},
    {"id": "castanho_escuro", "label": "Castanho Escuro", "hex": "#3b2619", "rgb": [0.18, 0.10, 0.06]},
    {"id": "castanho_claro", "label": "Castanho Claro", "hex": "#6f4a2e", "rgb": [0.40, 0.25, 0.14]},
    {"id": "loiro", "label": "Loiro", "hex": "#c9a45c", "rgb": [0.76, 0.58, 0.26]},
    {"id": "ruivo", "label": "Ruivo", "hex": "#9c4321", "rgb": [0.58, 0.20, 0.08]},
    {"id": "grisalho", "label": "Grisalho", "hex": "#7f8389", "rgb": [0.46, 0.48, 0.51]},
    {"id": "branco", "label": "Branco", "hex": "#d9dce0", "rgb": [0.84, 0.86, 0.88]},
]
_HAIR_COLOR_MAP: Dict[str, Dict[str, Any]] = {c["id"]: c for c in HAIR_COLORS}

_HAT_INCLUDE_TOKENS = (
    "hat",
    "cap",
    "helmet",
    "beanie",
    "beret",
    "cowboy",
    "fedora",
    "bandana",
    "hardhat",
    "bonnie",
    "boonie",
    "ushanka",
    "firemanhat",
    "policehat",
)
_HAT_EXCLUDE_TOKENS = (
    "_alt",
    "spike",
    "chicken",
    "party",
    "newspaper",
    "capotain",
    "chef",
    "jockey",
    "sack",
    "canteen",
    "mask",
)
_BACKPACK_EXCLUDE_TOKENS = (
    "hand",
    "ground",
    "oxyprop",
    "sprayer",
    "basket",
    "golf",
    "radio",
    "riflecase",
    "beltsus",
    "craftedframe_lrg2",
    "craftedframe_lrg3",
    "craftedframepack_lrg2",
    "craftedframepack_lrg3",
    "waterbag",
    "fannypactback",
)
_ICONIC_HAND_ITEMS = (
    ("crowbar", "Pé de cabra", ("crowbar.x", "crowbar_forged_hand.x")),
    ("axe", "Machado", ("axe.x", "woodaxe.x", "handaxe.x", "axe_forged_1handed_hand.x")),
    ("baseball_bat", "Taco de beisebol", ("baseballbat.x", "baseballbatspiked.x", "baseballbat_nailed_hand.x")),
    ("machete", "Facão (Machete)", ("machete.x", "machete_hand.x")),
    ("katana", "Katana", ("katana.x", "katana_hand.x")),
    ("hammer", "Martelo", ("hammer.x", "clubhammer.x", "ballpeenhammer.x")),
    ("frying_pan", "Frigideira", ("fryingpan.x", "fryingpan_hand.x")),
    ("knife", "Faca de cozinha", ("kitchenknife.x", "breadknife.x", "huntingknife.x")),
    ("flashlight", "Lanterna", ("flashlight.x", "flashlight_anglehead.x", "flashlight_improvised_hand.x")),
    ("pistol", "Pistola 1911", ("1911_pistol.x", "pistol.x", "d_e_pistol.x")),
    ("shotgun", "Escopeta", ("shotgun.x", "shotgunsawn.x", "doubleshotgun.x")),
    ("rifle", "Rifle de caça", ("huntingrifle.x", "assaultrifle.x", "varmintrifle.x")),
    ("lead_pipe", "Cano de ferro", ("leadpipe.x", "metalpipe.x", "metalbar.x")),
    ("wrench", "Chave inglesa", ("wrench.x", "pipewrench.x")),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_characters_store_path() -> str:
    return os.path.join(vf_storage.STORAGE_ROOT, "pz_characters.json")


def get_character_previews_dir(cache_dir: Optional[str] = None) -> str:
    base = get_pz_cache_dir(cache_dir)
    out = os.path.join(base, "character_previews")
    os.makedirs(out, exist_ok=True)
    return out


def sanitize_character_id(raw_id: Optional[str], fallback_name: str = "personagem") -> str:
    text = str(raw_id or "").strip().lower()
    if text:
        if ".." in text or "/" in text or "\\" in text:
            raise ValueError("Identificador de personagem inválido.")
        cleaned = re.sub(r"[^a-z0-9_-]+", "_", text).strip("_-")
        cleaned = cleaned[:48]
        if not cleaned or not CHARACTER_ID_RE.match(cleaned):
            raise ValueError("Identificador de personagem inválido. Use letras, números, '_' ou '-'.")
        return cleaned

    ascii_name = unicodedata.normalize("NFKD", str(fallback_name or "personagem"))
    ascii_name = ascii_name.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_name).strip("_")[:36] or "personagem"
    if not slug[0].isalnum():
        slug = f"p_{slug}"
    return slug[:48]


def validate_character_id(char_id: str) -> str:
    clean = str(char_id or "").strip().lower()
    if not clean or ".." in clean or "/" in clean or "\\" in clean or not CHARACTER_ID_RE.match(clean):
        raise ValueError("Identificador de personagem inválido.")
    return clean


def resolve_safe_character_preview_path(filename: str, cache_dir: Optional[str] = None) -> str:
    clean = str(filename or "").strip()
    if not clean or ".." in clean or "/" in clean or "\\" in clean or not PREVIEW_FILENAME_RE.match(clean):
        raise ValueError("Nome de arquivo de preview inválido.")
    previews_dir = Path(get_character_previews_dir(cache_dir=cache_dir)).resolve()
    candidate = (previews_dir / clean).resolve()
    if not candidate.is_relative_to(previews_dir):
        raise ValueError("Caminho de preview fora da pasta autorizada.")
    return str(candidate)


def resolve_safe_character_skin_path(filename: str, cache_dir: Optional[str] = None) -> str:
    clean = str(filename or "").strip()
    if not clean or ".." in clean or "/" in clean or "\\" in clean or not SKIN_FILENAME_RE.match(clean):
        raise ValueError("Nome de arquivo de textura de skin inválido.")
    skins_dir = Path(os.path.join(get_pz_cache_dir(cache_dir), "skins_cache")).resolve()
    candidate = (skins_dir / clean).resolve()
    if not candidate.is_relative_to(skins_dir):
        raise ValueError("Caminho de skin fora da pasta autorizada.")
    return str(candidate)


def resolve_simulator_animations(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> List[Dict[str, str]]:
    """Seleciona os clipes reais `.X` do catálogo PZ para o Simulador de Animações."""
    eff_game = get_pz_game_dir(game_dir)
    if not eff_game or not os.path.isdir(eff_game):
        return []
    try:
        catalog = build_or_load_pz_anim_catalog(game_dir=eff_game, cache_dir=cache_dir)
    except Exception:
        return []
    cats = catalog.get("categories") if isinstance(catalog, dict) else {}
    if not isinstance(cats, dict):
        return []
    out: List[Dict[str, str]] = []
    for label, cat_key in SIMULATOR_ANIMATION_SLOTS:
        entries = cats.get(cat_key) or []
        chosen = None
        # Prefere o clipe mais limpo (sem armas/mochilas/ângulos estranhos no nome)
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            p = str(ent.get("path") or "")
            if not p or not os.path.isfile(p):
                continue
            name_low = str(ent.get("name") or "").lower()
            if name_low in (f"bob_{cat_key}", f"zombie_{cat_key.replace('zombie_', '')}", "bob_climbwindow", "bob_attack1hand01_hit", "bob_hitreact_01"):
                chosen = ent
                break
            if chosen is None:
                chosen = ent
        if chosen and chosen.get("path"):
            out.append({"label": label, "category": cat_key, "path": str(chosen["path"])})
    return out


def _humanize_label(raw_name: str) -> str:
    stem = os.path.splitext(os.path.basename(str(raw_name or "")))[0]
    stem = re.sub(r"^(?:Bob|Kate|M|F)_(?:Hair|Beard)?_?", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^(?:MaleBody|FemaleBody)", "Corpo ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^M_ZedBody", "Zumbi Masc ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^F_ZedBody", "Zumbi Fem ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"_Hand$", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem)
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    if not stem:
        return "Sem nome"
    return stem[:1].upper() + stem[1:]


def _infer_gender_from_name(name: str, default: str = "all") -> str:
    low = os.path.basename(str(name or "")).lower()
    if low.startswith(("female", "f_", "kate_")):
        return "female"
    if low.startswith(("male", "m_", "bob_")):
        return "male"
    return default


def _file_sig_str(path: Optional[str]) -> str:
    if not path or not os.path.isfile(path):
        return ""
    try:
        st = os.stat(path)
        return f"{os.path.basename(path)}:{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return os.path.basename(path)


def _norm_match_key(name: str) -> str:
    base = os.path.splitext(os.path.basename(str(name or "")))[0].lower()
    base = re.sub(r"^(?:bob|kate|m|f)_", "", base)
    base = re.sub(r"(?:_hand|_ground|_new|_alt)$", "", base)
    return re.sub(r"[^a-z0-9]+", "", base)


def _build_png_lookup(folder: str) -> Tuple[List[Tuple[str, str]], Dict[str, str]]:
    pairs: List[Tuple[str, str]] = []
    exact: Dict[str, str] = {}
    if not folder or not os.path.isdir(folder):
        return pairs, exact
    for root, _dirs, files in os.walk(folder):
        for fname in sorted(files):
            if not fname.lower().endswith(".png"):
                continue
            low = fname.lower()
            if "mask" in low or "blood" in low:
                continue
            full = os.path.join(root, fname)
            key = _norm_match_key(fname)
            if key:
                exact.setdefault(key, full)
                pairs.append((key, full))
    return pairs, exact


def _match_texture(stem: str, exact: Dict[str, str], pairs: Sequence[Tuple[str, str]]) -> str:
    key = _norm_match_key(stem)
    if not key:
        return ""
    if key in exact:
        return exact[key]
    best = ""
    best_score = 0
    for cand_key, cand_path in pairs:
        if not cand_key:
            continue
        if key in cand_key or cand_key in key:
            score = min(len(key), len(cand_key))
            if score > best_score:
                best_score = score
                best = cand_path
    return best


def _quick_has_skin_weights(x_path: str) -> bool:
    try:
        with open(x_path, "r", encoding="latin-1", errors="ignore") as fh:
            # SkinWeights costuma ficar na metade final do arquivo; 512 KB cobre roupas/chapéus/mochilas
            return "SkinWeights" in fh.read(1024 * 1024)
    except OSError:
        return False


def _is_ascii_x(x_path: str) -> bool:
    try:
        with open(x_path, "rb") as fh:
            head = fh.read(24).lower()
        return head.startswith(b"xof ") and b"txt" in head
    except OSError:
        return False


def scan_pz_3d_character_assets(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """Varre modelos 3D `.X` (cabelos, barbas, chapéus, mochilas e itens de mão) em modo somente leitura."""
    eff_game = get_pz_game_dir(game_dir)
    mx = os.path.join(eff_game, "media", "models_X") if eff_game else ""
    tx = os.path.join(eff_game, "media", "textures") if eff_game else ""
    eff_cache = get_pz_cache_dir(cache_dir)
    catalog_path = os.path.join(eff_cache, "pz_3d_catalog.json")

    empty = {
        "version": CATALOG_VERSION,
        "game_detected": False,
        "game_dir": eff_game,
        "hairs": [],
        "beards": [],
        "hats": [],
        "backpacks": [],
        "hand_items": [],
    }
    if not mx or not os.path.isdir(mx):
        return empty

    if not force_rebuild and os.path.isfile(catalog_path):
        try:
            with open(catalog_path, "r", encoding="utf-8") as fh:
                cached = json.load(fh)
            if (
                isinstance(cached, dict)
                and cached.get("version") == CATALOG_VERSION
                and str(cached.get("game_dir") or "").lower() == str(eff_game).lower()
            ):
                return cached
        except (OSError, ValueError):
            pass

    hair_white = os.path.join(tx, "Clothes", "Hair_White.png")
    hair_tex_default = hair_white if os.path.isfile(hair_white) else ""
    hat_pairs, hat_exact = _build_png_lookup(os.path.join(tx, "Clothes", "Hat"))
    armor_pairs, armor_exact = _build_png_lookup(os.path.join(tx, "Clothes", "Armor"))
    hat_all_pairs = hat_pairs + armor_pairs
    hat_all_exact = {**armor_exact, **hat_exact}
    bag_pairs, bag_exact = _build_png_lookup(os.path.join(tx, "Clothes", "Bag"))
    weap_pairs, weap_exact = _build_png_lookup(os.path.join(tx, "Weapons"))

    # 1. Cabelos (Skinned/Hair)
    hairs: List[Dict[str, Any]] = []
    hair_dir = os.path.join(mx, "Skinned", "Hair")
    if os.path.isdir(hair_dir):
        for fname in sorted(os.listdir(hair_dir)):
            if not fname.lower().endswith(".x"):
                continue
            low = fname.lower()
            if any(bad in low for bad in ("balaclava", "shemagh", "hat", "hood")):
                continue
            full = os.path.join(hair_dir, fname)
            if not _is_ascii_x(full):
                continue
            stem = os.path.splitext(fname)[0]
            gender = _infer_gender_from_name(fname, default="all")
            hairs.append(
                {
                    "id": stem,
                    "label": _humanize_label(stem),
                    "gender": gender,
                    "path": full,
                    "texture_path": hair_tex_default,
                    "is_skinned": True,
                    "bone_slot": "head",
                }
            )

    # 2. Barbas (Skinned/Beards — somente masculino)
    beards: List[Dict[str, Any]] = []
    beard_dir = os.path.join(mx, "Skinned", "Beards")
    if os.path.isdir(beard_dir):
        for fname in sorted(os.listdir(beard_dir)):
            if not fname.lower().endswith(".x"):
                continue
            full = os.path.join(beard_dir, fname)
            if not _is_ascii_x(full):
                continue
            stem = os.path.splitext(fname)[0]
            beards.append(
                {
                    "id": stem,
                    "label": _humanize_label(stem),
                    "gender": "male",
                    "path": full,
                    "texture_path": hair_tex_default,
                    "is_skinned": True,
                    "bone_slot": "head",
                }
            )

    # 3. Chapéus e capacetes (Static/Clothes + Skinned/Clothes)
    hats: List[Dict[str, Any]] = []
    seen_hat_keys = set()
    for sub, is_skinned_dir in (("Skinned/Clothes", True), ("Static/Clothes", False)):
        hdir = os.path.join(mx, *sub.split("/"))
        if not os.path.isdir(hdir):
            continue
        for fname in sorted(os.listdir(hdir)):
            if not fname.lower().endswith(".x"):
                continue
            low = fname.lower()
            if not any(tok in low for tok in _HAT_INCLUDE_TOKENS):
                continue
            if any(tok in low for tok in _HAT_EXCLUDE_TOKENS):
                continue
            gender = _infer_gender_from_name(fname, default="all")
            stem = os.path.splitext(fname)[0]
            dedup_key = (gender, _norm_match_key(stem))
            if dedup_key in seen_hat_keys:
                continue
            full = os.path.join(hdir, fname)
            if not _is_ascii_x(full):
                continue
            has_sw = _quick_has_skin_weights(full) if is_skinned_dir else False
            tex_path = _match_texture(stem, hat_all_exact, hat_all_pairs)
            hats.append(
                {
                    "id": stem,
                    "label": _humanize_label(stem),
                    "gender": gender,
                    "path": full,
                    "texture_path": tex_path,
                    "is_skinned": has_sw,
                    "bone_slot": "head",
                }
            )
            seen_hat_keys.add(dedup_key)

    # 4. Mochilas (Skinned/BackPacks)
    backpacks: List[Dict[str, Any]] = []
    bp_dir = os.path.join(mx, "Skinned", "BackPacks")
    if os.path.isdir(bp_dir):
        for fname in sorted(os.listdir(bp_dir)):
            if not fname.lower().endswith(".x"):
                continue
            low = fname.lower()
            if any(tok in low for tok in _BACKPACK_EXCLUDE_TOKENS):
                continue
            full = os.path.join(bp_dir, fname)
            if not _is_ascii_x(full):
                continue
            stem = os.path.splitext(fname)[0]
            gender = _infer_gender_from_name(fname, default="all")
            tex_path = _match_texture(stem, bag_exact, bag_pairs)
            backpacks.append(
                {
                    "id": stem,
                    "label": _humanize_label(stem),
                    "gender": gender,
                    "path": full,
                    "texture_path": tex_path,
                    "is_skinned": _quick_has_skin_weights(full),
                    "bone_slot": "backpack",
                }
            )

    # 5. Itens de mão icônicos
    hand_items: List[Dict[str, Any]] = []
    all_x_by_low: Dict[str, str] = {}
    for sub in ("weapons/1handed", "weapons/2handed", "weapons/firearm", "WorldItems", "."):
        sdir = mx if sub == "." else os.path.join(mx, *sub.split("/"))
        if not os.path.isdir(sdir):
            continue
        for fname in sorted(os.listdir(sdir)):
            if fname.lower().endswith(".x"):
                all_x_by_low.setdefault(fname.lower(), os.path.join(sdir, fname))

    for item_id, item_label, candidates in _ICONIC_HAND_ITEMS:
        found_path = ""
        for cand in candidates:
            if cand in all_x_by_low and _is_ascii_x(all_x_by_low[cand]):
                found_path = all_x_by_low[cand]
                break
        if not found_path:
            continue
        stem = os.path.splitext(os.path.basename(found_path))[0]
        tex_path = _match_texture(stem, weap_exact, weap_pairs)
        hand_items.append(
            {
                "id": item_id,
                "label": item_label,
                "gender": "all",
                "path": found_path,
                "texture_path": tex_path,
                "is_skinned": False,
                "bone_slot": "right_hand",
            }
        )

    catalog = {
        "version": CATALOG_VERSION,
        "game_detected": True,
        "game_dir": eff_game,
        "updated_at": _utc_now_iso(),
        "hairs": hairs,
        "beards": beards,
        "hats": hats,
        "backpacks": backpacks,
        "hand_items": hand_items,
    }
    try:
        os.makedirs(eff_cache, exist_ok=True)
        tmp_path = f"{catalog_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(catalog, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_path, catalog_path)
    except OSError:
        pass
    return catalog


def _format_tex_options(paths: Sequence[str], kind: str, tex_root: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in paths:
        rel = os.path.relpath(p, tex_root).replace("\\", "/") if (tex_root and p.startswith(tex_root)) else os.path.basename(p)
        stem = os.path.splitext(os.path.basename(p))[0]
        role = "any"
        gender = "all"
        if kind == "body":
            low = os.path.basename(p).lower()
            role = "zombie" if ("zedbody" in low or "zomb" in low) else "survivor"
            gender = _infer_gender_from_name(p, default="all")
        out.append(
            {
                "id": rel,
                "label": _humanize_label(stem),
                "gender": gender,
                "role": role,
                "path": p,
            }
        )
    return out


def list_character_options(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """Retorna todas as opções disponíveis para o Criador de Personagens PZ (separadas por sexo)."""
    tex_scan = scan_pz_character_textures(game_dir=game_dir)
    cat_3d = scan_pz_3d_character_assets(game_dir=game_dir, cache_dir=cache_dir, force_rebuild=force_rebuild)
    eff_game = tex_scan.get("game_dir") or cat_3d.get("game_dir") or ""
    tex_root = os.path.join(eff_game, "media", "textures") if eff_game else ""

    bodies = _format_tex_options(
        list(tex_scan.get("human_bodies") or []) + list(tex_scan.get("zombie_bodies") or []),
        kind="body",
        tex_root=tex_root,
    )
    shirts = _format_tex_options(tex_scan.get("shirts") or [], kind="shirt", tex_root=tex_root)
    pants = _format_tex_options(tex_scan.get("pants") or [], kind="pants", tex_root=tex_root)
    shoes = _format_tex_options(tex_scan.get("shoes") or [], kind="shoes", tex_root=tex_root)

    hairs = list(cat_3d.get("hairs") or [])
    beards = list(cat_3d.get("beards") or [])
    hats = list(cat_3d.get("hats") or [])
    backpacks = list(cat_3d.get("backpacks") or [])
    hand_items = list(cat_3d.get("hand_items") or [])

    def _for_gender(items: Sequence[Dict[str, Any]], gender: str) -> List[Dict[str, Any]]:
        return [it for it in items if it.get("gender") in ("all", gender)]

    official_presets: List[Dict[str, Any]] = []
    try:
        from core.video_factory.pz_outfit_catalog import list_official_character_presets

        official_presets = list_official_character_presets(
            cache_dir=cache_dir,
            options={
                "shirts": shirts,
                "pants": pants,
                "shoes": shoes,
                "hats": hats,
                "hairs": hairs,
                "beards": beards,
                "backpacks": backpacks,
            },
        )
    except Exception:
        official_presets = []

    return {
        "game_detected": bool(tex_scan.get("game_detected") or cat_3d.get("game_detected")),
        "bodies": bodies,
        "shirts": shirts,
        "pants": pants,
        "shoes": shoes,
        "hairs": hairs,
        "beards": beards,
        "hats": hats,
        "backpacks": backpacks,
        "hand_items": hand_items,
        "hair_colors": HAIR_COLORS,
        "official_presets": official_presets,
        "by_gender": {
            "male": {
                "bodies": _for_gender(bodies, "male"),
                "hairs": _for_gender(hairs, "male"),
                "beards": _for_gender(beards, "male"),
                "hats": _for_gender(hats, "male"),
                "backpacks": _for_gender(backpacks, "male"),
            },
            "female": {
                "bodies": _for_gender(bodies, "female"),
                "hairs": _for_gender(hairs, "female"),
                "beards": [],
                "hats": _for_gender(hats, "female"),
                "backpacks": _for_gender(backpacks, "female"),
            },
        },
        "counts": {
            "bodies": len(bodies),
            "shirts": len(shirts),
            "pants": len(pants),
            "shoes": len(shoes),
            "hairs": len(hairs),
            "beards": len(beards),
            "hats": len(hats),
            "backpacks": len(backpacks),
            "hand_items": len(hand_items),
            "hair_colors": len(HAIR_COLORS),
        },
    }


def _load_characters_raw() -> List[Dict[str, Any]]:
    path = get_characters_store_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("characters"), list):
            return [c for c in data["characters"] if isinstance(c, dict) and c.get("id")]
        if isinstance(data, list):
            return [c for c in data if isinstance(c, dict) and c.get("id")]
    except (OSError, ValueError):
        return []
    return []


def _save_characters_raw(characters: List[Dict[str, Any]]) -> None:
    path = get_characters_store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    payload = {"version": 1, "updated_at": _utc_now_iso(), "characters": characters}
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, path)


def normalize_character_profile(payload: Dict[str, Any], allow_auto_id: bool = True) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Perfil de personagem inválido.")
    name = str(payload.get("name") or "").strip()[:60]
    if not name:
        name = "Sobrevivente"
    raw_id = payload.get("id")
    if raw_id is not None and str(raw_id).strip():
        char_id = validate_character_id(str(raw_id))
    elif allow_auto_id:
        char_id = sanitize_character_id(None, fallback_name=name)
    else:
        raise ValueError("ID de personagem obrigatório.")

    role = "zombie" if str(payload.get("role") or "survivor").strip().lower() == "zombie" else "survivor"
    gender = "female" if str(payload.get("gender") or "male").strip().lower().startswith("f") else "male"
    hair_color = str(payload.get("hair_color") or "castanho_escuro").strip().lower()
    if hair_color not in _HAIR_COLOR_MAP:
        hair_color = "castanho_escuro"
    beard_color = str(payload.get("beard_color") or hair_color).strip().lower()
    if beard_color not in _HAIR_COLOR_MAP:
        beard_color = hair_color

    def _clean_opt(key: str, default: str = "") -> str:
        val = str(payload.get(key) if key in payload else default).strip()
        if val.lower() in {"none", "nenhum", "nenhuma"}:
            return ""
        return val[:200]

    hand_item = str(payload.get("hand_item_id") or "auto").strip()[:120] or "auto"
    beard_id = "" if gender == "female" else _clean_opt("beard_id")

    return {
        "id": char_id,
        "name": name,
        "role": role,
        "gender": gender,
        "body_id": _clean_opt("body_id"),
        "shirt_id": _clean_opt("shirt_id"),
        "pants_id": _clean_opt("pants_id"),
        "shoes_id": _clean_opt("shoes_id"),
        "hair_id": _clean_opt("hair_id"),
        "hair_color": hair_color,
        "beard_id": beard_id,
        "beard_color": beard_color,
        "hat_id": _clean_opt("hat_id"),
        "backpack_id": _clean_opt("backpack_id"),
        "hand_item_id": hand_item,
        "bloody": bool(payload.get("bloody", role == "zombie")),
        "dirty": bool(payload.get("dirty", role == "zombie")),
        "updated_at": str(payload.get("updated_at") or _utc_now_iso()),
    }


def list_characters() -> List[Dict[str, Any]]:
    with _CHARS_LOCK:
        items = _load_characters_raw()
    items.sort(key=lambda c: str(c.get("name") or "").lower())
    return items


def get_character(char_id: str) -> Optional[Dict[str, Any]]:
    clean_id = str(char_id or "").strip().lower()
    if not clean_id:
        return None
    if not CHARACTER_ID_RE.match(clean_id):
        return None
    with _CHARS_LOCK:
        for item in _load_characters_raw():
            if str(item.get("id") or "").lower() == clean_id:
                return dict(item)
    return None


def _normalize_char_lookup(raw: Optional[str]) -> str:
    txt = unicodedata.normalize("NFKD", str(raw or "").strip().lower())
    txt = txt.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", txt)


def resolve_character_tolerant(
    char_id_or_name: Optional[str] = None,
    fallback_to_first: bool = True,
) -> Optional[Dict[str, Any]]:
    """Resolve um personagem do Elenco PZ com match tolerante e fallback opcional ao primeiro salvo.

    Ordem de prioridade:
    1) Match exato por `id` (case-insensitive);
    2) Match exato por `name` normalizado (ex.: "diaz" -> "Diaz");
    3) Match por prefixo de `id` (ex.: "diaz" -> "diaz_copia");
    4) Match por substring normalizada em `id` ou `name`;
    5) Se vazio ou não encontrado e `fallback_to_first=True`, retorna o primeiro sobrevivente salvo
       (ou o primeiro item cadastrado em `pz_characters.json`).
    """
    with _CHARS_LOCK:
        items = [dict(c) for c in _load_characters_raw() if isinstance(c, dict) and c.get("id")]
    if not items:
        return None

    raw = str(char_id_or_name or "").strip().lower()
    norm = _normalize_char_lookup(raw)

    if raw or norm:
        # 1) Exato por id
        for item in items:
            if str(item.get("id") or "").strip().lower() == raw:
                return item
        # 2) Exato por nome normalizado
        if norm:
            for item in items:
                if _normalize_char_lookup(item.get("name")) == norm:
                    return item
        # 3) Prefixo por id ("diaz" -> "diaz_copia")
        for item in items:
            cid = str(item.get("id") or "").strip().lower()
            if raw and (cid.startswith(f"{raw}_") or cid.startswith(f"{raw}-") or cid.startswith(raw)):
                return item
        # 4) Substring normalizada em id ou name
        if norm:
            for item in items:
                if norm in _normalize_char_lookup(item.get("id")) or norm in _normalize_char_lookup(item.get("name")):
                    return item

    if not fallback_to_first:
        return None
    for item in items:
        if str(item.get("role") or "survivor").strip().lower() == "survivor":
            return item
    return items[0]


def save_character(payload: Dict[str, Any]) -> Dict[str, Any]:
    profile = normalize_character_profile(payload, allow_auto_id=True)
    profile["updated_at"] = _utc_now_iso()
    with _CHARS_LOCK:
        items = _load_characters_raw()
        idx = next((i for i, c in enumerate(items) if str(c.get("id") or "").lower() == profile["id"]), -1)
        if idx >= 0:
            items[idx] = profile
        else:
            items.append(profile)
        _save_characters_raw(items)
    return profile


def delete_character(char_id: str) -> bool:
    clean_id = validate_character_id(char_id)
    with _CHARS_LOCK:
        items = _load_characters_raw()
        kept = [c for c in items if str(c.get("id") or "").lower() != clean_id]
        if len(kept) == len(items):
            return False
        _save_characters_raw(kept)
    return True


def _find_catalog_item(items: Sequence[Dict[str, Any]], item_id: str) -> Optional[Dict[str, Any]]:
    clean = str(item_id or "").strip().lower()
    if not clean or clean in {"auto", "none", "nenhum", "nenhuma"}:
        return None
    for it in items:
        if str(it.get("id") or "").lower() == clean:
            return it
    return None


def _color_rgba(color_id: str) -> List[float]:
    info = _HAIR_COLOR_MAP.get(str(color_id or "").strip().lower()) or _HAIR_COLOR_MAP["castanho_escuro"]
    rgb = info["rgb"]
    return [float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0]


def compute_character_profile_hash(profile: Dict[str, Any], gear: Optional[Dict[str, Any]] = None) -> str:
    payload = {
        "v": PREVIEW_RENDER_VERSION,
        "role": profile.get("role"),
        "gender": profile.get("gender"),
        "body_id": profile.get("body_id"),
        "shirt_id": profile.get("shirt_id"),
        "pants_id": profile.get("pants_id"),
        "shoes_id": profile.get("shoes_id"),
        "hair_id": profile.get("hair_id"),
        "hair_color": profile.get("hair_color"),
        "beard_id": profile.get("beard_id"),
        "beard_color": profile.get("beard_color"),
        "hat_id": profile.get("hat_id"),
        "backpack_id": profile.get("backpack_id"),
        "hand_item_id": profile.get("hand_item_id"),
        "bloody": bool(profile.get("bloody")),
        "dirty": bool(profile.get("dirty")),
    }
    if gear:
        payload["gear_sig"] = {
            slot: (
                _file_sig_str(entry.get("model_path")),
                _file_sig_str(entry.get("texture_path")),
                entry.get("tint_color"),
            )
            for slot, entry in sorted(gear.items())
            if isinstance(entry, dict)
        }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def resolve_character_render_spec(
    profile: Dict[str, Any],
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_bloody: bool = False,
) -> Dict[str, Any]:
    """Resolve skin Pillow, acessórios 3D (`gear`), cores e hash determinístico de um perfil."""
    norm = normalize_character_profile(profile, allow_auto_id=True)
    if force_bloody and not norm["bloody"]:
        norm["bloody"] = True

    skin_png = build_pz_character_skin(
        role=norm["role"],
        variant=0,
        bloody=norm["bloody"],
        dirty=norm["dirty"],
        game_dir=game_dir,
        cache_dir=cache_dir,
        profile=norm,
    )
    cat_3d = scan_pz_3d_character_assets(game_dir=game_dir, cache_dir=cache_dir)

    gear: Dict[str, Dict[str, Any]] = {}

    hair_it = _find_catalog_item(cat_3d.get("hairs") or [], norm["hair_id"])
    if hair_it and os.path.isfile(hair_it.get("path") or ""):
        gear["hair"] = {
            "id": hair_it["id"],
            "model_path": hair_it["path"],
            "texture_path": hair_it.get("texture_path") or "",
            "is_skinned": bool(hair_it.get("is_skinned", True)),
            "bone_slot": "head",
            "tint_color": _color_rgba(norm["hair_color"]),
        }

    if norm["gender"] == "male":
        beard_it = _find_catalog_item(cat_3d.get("beards") or [], norm["beard_id"])
        if beard_it and os.path.isfile(beard_it.get("path") or ""):
            gear["beard"] = {
                "id": beard_it["id"],
                "model_path": beard_it["path"],
                "texture_path": beard_it.get("texture_path") or "",
                "is_skinned": bool(beard_it.get("is_skinned", True)),
                "bone_slot": "head",
                "tint_color": _color_rgba(norm["beard_color"]),
            }

    hat_it = _find_catalog_item(cat_3d.get("hats") or [], norm["hat_id"])
    if hat_it and os.path.isfile(hat_it.get("path") or ""):
        gear["hat"] = {
            "id": hat_it["id"],
            "model_path": hat_it["path"],
            "texture_path": hat_it.get("texture_path") or "",
            "is_skinned": bool(hat_it.get("is_skinned", False)),
            "bone_slot": "head",
        }

    bp_it = _find_catalog_item(cat_3d.get("backpacks") or [], norm["backpack_id"])
    if bp_it and os.path.isfile(bp_it.get("path") or ""):
        gear["backpack"] = {
            "id": bp_it["id"],
            "model_path": bp_it["path"],
            "texture_path": bp_it.get("texture_path") or "",
            "is_skinned": bool(bp_it.get("is_skinned", True)),
            "bone_slot": "backpack",
        }

    if norm["hand_item_id"] != "auto":
        hand_it = _find_catalog_item(cat_3d.get("hand_items") or [], norm["hand_item_id"])
        if hand_it and os.path.isfile(hand_it.get("path") or ""):
            gear["hand_item"] = {
                "id": hand_it["id"],
                "model_path": hand_it["path"],
                "texture_path": hand_it.get("texture_path") or "",
                "is_skinned": False,
                "bone_slot": "right_hand",
            }

    rigged_map = detect_pz_rigged_meshes()
    fallback_fbx = rigged_map.get(norm["gender"]) or rigged_map.get("any") or ""
    profile_hash = compute_character_profile_hash(norm, gear=gear)

    return {
        "profile": norm,
        "gender": norm["gender"],
        "role": norm["role"],
        "skin_png_path": skin_png or "",
        "gear": gear,
        "fallback_model_path": fallback_fbx,
        "profile_hash": profile_hash,
    }


def compute_character_skin_hash(profile: Dict[str, Any]) -> str:
    """Hash apenas da aparência 2D composta pelo Pillow (corpo/roupas/botas/sangue/sujeira)."""
    payload = {
        "role": "zombie" if str(profile.get("role") or "survivor").strip().lower() == "zombie" else "survivor",
        "gender": "female" if str(profile.get("gender") or "male").strip().lower().startswith("f") else "male",
        "body_id": str(profile.get("body_id") or "").strip(),
        "shirt_id": str(profile.get("shirt_id") or "").strip(),
        "pants_id": str(profile.get("pants_id") or "").strip(),
        "shoes_id": str(profile.get("shoes_id") or "").strip(),
        "bloody": bool(profile.get("bloody", False)),
        "dirty": bool(profile.get("dirty", False)),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def compute_character_mesh_hash(
    profile: Dict[str, Any],
    gear: Optional[Dict[str, Any]] = None,
    animations: Optional[Sequence[Dict[str, str]]] = None,
) -> str:
    """Hash APENAS da geometria 3D + animações (ignora roupas, pele, sangue, sujeira e cores)."""
    gender = "female" if str(profile.get("gender") or "male").strip().lower().startswith("f") else "male"
    role = "zombie" if str(profile.get("role") or "survivor").strip().lower() == "zombie" else "survivor"
    hand_id = str(profile.get("hand_item_id") or "auto").strip()
    payload: Dict[str, Any] = {
        "v": GLB_EXPORT_VERSION,
        "gender": gender,
        "role": role,
        "hair_id": str(profile.get("hair_id") or "").strip(),
        "beard_id": "" if gender == "female" else str(profile.get("beard_id") or "").strip(),
        "hat_id": str(profile.get("hat_id") or "").strip(),
        "backpack_id": str(profile.get("backpack_id") or "").strip(),
        "hand_item_id": "" if hand_id == "auto" else hand_id,
    }
    if gear:
        payload["gear_geo_sig"] = {
            slot: (
                _file_sig_str(entry.get("model_path")),
                _file_sig_str(entry.get("texture_path")) if slot not in ("hair", "beard") else "",
            )
            for slot, entry in sorted(gear.items())
            if isinstance(entry, dict)
        }
    if animations:
        payload["anims"] = [str(a.get("label") or "") for a in animations if isinstance(a, dict)]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def render_character_skin_texture(
    profile: Dict[str, Any],
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Recompõe apenas a textura PNG da skin via Pillow (~0,1s) sem chamar o Blender."""
    norm = normalize_character_profile(profile, allow_auto_id=True)
    skin_png = build_pz_character_skin(
        role=norm["role"],
        variant=0,
        bloody=norm["bloody"],
        dirty=norm["dirty"],
        game_dir=game_dir,
        cache_dir=cache_dir,
        profile=norm,
    )
    if not skin_png or not os.path.isfile(skin_png):
        raise RuntimeError("Não foi possível compor a textura da skin do personagem.")
    filename = os.path.basename(skin_png)
    return {
        "ok": True,
        "filename": filename,
        "path": skin_png,
        "skin_url": f"/api/video-factory/pz/character-skins/{filename}",
        "skin_hash": compute_character_skin_hash(norm),
    }


def export_character_glb(
    profile: Dict[str, Any],
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force: bool = False,
    timeout: int = 120,
) -> Dict[str, Any]:
    """Exporta ou reaproveita em cache o `.glb` multi-animação do personagem para o viewer Three.js."""
    from core.video_factory.blender_renderer import (
        _blender_subprocess_kwargs,
        find_blender_executable,
        get_blender_render_lock,
    )

    spec_resolved = resolve_character_render_spec(profile, game_dir=game_dir, cache_dir=cache_dir)
    norm = spec_resolved["profile"]
    eff_game = get_pz_game_dir(game_dir)
    eff_cache = get_pz_cache_dir(cache_dir)
    sim_anims = resolve_simulator_animations(game_dir=eff_game, cache_dir=eff_cache)
    mesh_hash = compute_character_mesh_hash(norm, gear=spec_resolved["gear"], animations=sim_anims)

    filename = f"mesh_{mesh_hash}.glb"
    previews_dir = get_character_previews_dir(cache_dir=eff_cache)
    out_glb = os.path.join(previews_dir, filename)
    meta_path = f"{out_glb}.meta.json"
    glb_url = f"/api/video-factory/pz/character-previews/{filename}"

    skin_info = {
        "filename": os.path.basename(spec_resolved["skin_png_path"]) if spec_resolved["skin_png_path"] else "",
        "skin_url": (
            f"/api/video-factory/pz/character-skins/{os.path.basename(spec_resolved['skin_png_path'])}"
            if spec_resolved["skin_png_path"]
            else ""
        ),
        "skin_hash": compute_character_skin_hash(norm),
    }

    if not force and os.path.isfile(out_glb) and os.path.getsize(out_glb) > 1024:
        cached_anims: List[str] = [a["label"] for a in sim_anims]
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as fh:
                    meta = json.load(fh)
                if isinstance(meta, dict) and isinstance(meta.get("animations"), list):
                    cached_anims = [str(x) for x in meta["animations"]]
            except (OSError, ValueError):
                pass
        return {
            "ok": True,
            "cached": True,
            "mesh_hash": mesh_hash,
            "skin_hash": skin_info["skin_hash"],
            "filename": filename,
            "path": out_glb,
            "glb_url": glb_url,
            "skin_url": skin_info["skin_url"],
            "animations": cached_anims,
            "export_sec": 0.0,
        }

    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador para exportar o modelo 3D (.glb).")
    if not os.path.isfile(GLB_EXPORT_SCRIPT_PATH):
        raise RuntimeError(f"Script de exportação GLB não encontrado: {GLB_EXPORT_SCRIPT_PATH}")

    spec_payload = {
        "gender": spec_resolved["gender"],
        "role": spec_resolved["role"],
        "game_dir": eff_game,
        "cache_dir": eff_cache,
        "skin_png_path": spec_resolved["skin_png_path"],
        "gear": spec_resolved["gear"],
        "animations": sim_anims,
        "output_glb": out_glb,
    }
    spec_path = os.path.join(previews_dir, f".glb_spec_{mesh_hash}.json")
    t0 = time.monotonic()
    try:
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(spec_payload, fh, ensure_ascii=False, indent=2)
        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python",
            GLB_EXPORT_SCRIPT_PATH,
            "--",
            spec_path,
        ]
        with get_blender_render_lock():
            res = subprocess.run(
                cmd,
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(30, int(timeout)),
                check=False,
                **_blender_subprocess_kwargs(),
            )
        if res.returncode != 0 or not os.path.isfile(out_glb) or os.path.getsize(out_glb) <= 1024:
            detail = (res.stderr or res.stdout or "sem detalhes").strip()[-500:]
            raise RuntimeError(f"Blender falhou ao exportar GLB do personagem: {detail}")
    finally:
        if os.path.exists(spec_path):
            try:
                os.remove(spec_path)
            except OSError:
                pass

    exported_anims = [a["label"] for a in sim_anims]
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            if isinstance(meta, dict) and isinstance(meta.get("animations"), list):
                exported_anims = [str(x) for x in meta["animations"]]
        except (OSError, ValueError):
            pass

    elapsed = round(time.monotonic() - t0, 2)
    registrar_log(f"[ElencoPZ] GLB multi-animação exportado ({filename}, {len(exported_anims)} anims) em {elapsed}s.")
    return {
        "ok": True,
        "cached": False,
        "mesh_hash": mesh_hash,
        "skin_hash": skin_info["skin_hash"],
        "filename": filename,
        "path": out_glb,
        "glb_url": glb_url,
        "skin_url": skin_info["skin_url"],
        "animations": exported_anims,
        "export_sec": elapsed,
    }


def render_character_preview(
    profile: Dict[str, Any],
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force: bool = False,
    timeout: int = 120,
) -> Dict[str, Any]:
    """Renderiza retrato corpo-inteiro 3D (`512×768`) em cache usando Blender 5.3.1 headless."""
    from core.video_factory.blender_renderer import (
        _blender_subprocess_kwargs,
        find_blender_executable,
        get_blender_render_lock,
    )

    spec_resolved = resolve_character_render_spec(profile, game_dir=game_dir, cache_dir=cache_dir)
    prof_hash = spec_resolved["profile_hash"]
    filename = f"char_{prof_hash}.png"
    previews_dir = get_character_previews_dir(cache_dir=cache_dir)
    out_png = os.path.join(previews_dir, filename)
    preview_url = f"/api/video-factory/pz/character-previews/{filename}"

    if not force and os.path.isfile(out_png) and os.path.getsize(out_png) > 0:
        return {
            "ok": True,
            "cached": True,
            "hash": prof_hash,
            "filename": filename,
            "path": out_png,
            "url": preview_url,
            "preview_url": preview_url,
            "render_sec": 0.0,
        }

    blender_exe = find_blender_executable()
    if not blender_exe:
        raise RuntimeError("Blender não encontrado neste computador para gerar o preview 3D.")
    if not os.path.isfile(PREVIEW_SCRIPT_PATH):
        raise RuntimeError(f"Script de preview 3D não encontrado: {PREVIEW_SCRIPT_PATH}")

    eff_game = get_pz_game_dir(game_dir)
    eff_cache = get_pz_cache_dir(cache_dir)
    idle_anim = ""
    if eff_game:
        anim_dir = "Zombie" if spec_resolved["role"] == "zombie" else "Bob"
        cand_idle = os.path.join(eff_game, "media", "anims_X", anim_dir, "Bob_Idle.X" if anim_dir == "Bob" else "Zombie_Idle.X")
        if not os.path.isfile(cand_idle):
            cand_idle = os.path.join(eff_game, "media", "anims_X", "Bob", "Bob_Idle.X")
        if os.path.isfile(cand_idle):
            idle_anim = cand_idle

    spec_payload = {
        "gender": spec_resolved["gender"],
        "role": spec_resolved["role"],
        "game_dir": eff_game,
        "cache_dir": eff_cache,
        "skin_png_path": spec_resolved["skin_png_path"],
        "gear": spec_resolved["gear"],
        "fallback_model_path": spec_resolved["fallback_model_path"],
        "idle_anim_path": idle_anim,
        "output_png": out_png,
        "width": 512,
        "height": 768,
        "samples": 12,
    }
    spec_path = os.path.join(previews_dir, f".spec_{prof_hash}.json")
    t0 = time.monotonic()
    try:
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(spec_payload, fh, ensure_ascii=False, indent=2)
        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python",
            PREVIEW_SCRIPT_PATH,
            "--",
            spec_path,
        ]
        with get_blender_render_lock():
            res = subprocess.run(
                cmd,
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(30, int(timeout)),
                check=False,
                **_blender_subprocess_kwargs(),
            )
        if res.returncode != 0 or not os.path.isfile(out_png) or os.path.getsize(out_png) <= 0:
            detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
            raise RuntimeError(f"Blender falhou ao renderizar preview do personagem: {detail}")
    finally:
        if os.path.exists(spec_path):
            try:
                os.remove(spec_path)
            except OSError:
                pass

    elapsed = round(time.monotonic() - t0, 2)
    registrar_log(f"[ElencoPZ] Preview 3D renderizado ({filename}) em {elapsed}s.")
    return {
        "ok": True,
        "cached": False,
        "hash": prof_hash,
        "filename": filename,
        "path": out_png,
        "url": preview_url,
        "preview_url": preview_url,
        "render_sec": elapsed,
    }
