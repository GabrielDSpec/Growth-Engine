"""Extrator oficial de Outfits, Zonas de Zumbis, Cabelos/Barbas e Profissões do Project Zomboid.

Lê (estritamente somente leitura) os arquivos XML/Lua reais da instalação Steam:
- `media/clothing/clothingItems/*.xml` (mapeamento GUID -> modelo `.X`/`.fbx` + texturas);
- `media/clothing/clothing.xml` (outfits masculinos e femininos);
- `media/hairStyles/hairStyles.xml` e `beardStyles.xml`;
- `media/lua/shared/NPCs/ZombiesZoneDefinition.lua` (fallback `Definitions/`);
- `media/lua/shared/Definitions/ClothingSelectionDefinitions.lua`.

Grava o catálogo leve curado em `I:\\PZ-Assets-Blender\\pz_outfits_cache.json` com cache
em memória invalidado por `mtime`, alimentando:
1. Zumbis contextuais por ambiente em `blender_renderer.py` (sem jamais alterar o protagonista);
2. Presets oficiais de profissão/outfit no modal **Elenco PZ** (`pz_character_studio.py`).
"""

import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir
from core.video_factory.pz_skin_compositor import build_pz_character_skin

OUTFITS_CACHE_VERSION = "1.0"
OUTFITS_CACHE_FILENAME = "pz_outfits_cache.json"

_OUTFITS_MEM_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

# Pools oficiais preferidos por ambiente (cruzados com clothing.xml e ZombiesZoneDefinition.lua)
ENV_OUTFIT_POOLS: Dict[str, Tuple[str, ...]] = {
    "hospital_clinic": ("Doctor", "Nurse", "HospitalPatient", "AmbulanceDriver", "Generic01", "Generic02"),
    "farm_barn": ("Farmer", "Redneck", "Generic03", "Generic04", "Generic01"),
    "vegetable_garden": ("Farmer", "Redneck", "Ranger", "Generic02", "Generic05"),
    "bunker_basement": ("ArmyCamoGreen", "ArmyCamoDesert", "Survivalist", "Survivalist02", "HazardSuit", "Veteran"),
    "military_outpost": ("ArmyCamoGreen", "ArmyCamoDesert", "Police", "Survivalist", "Veteran", "HazardSuit"),
    "gas_station": ("GasStationAttendant", "MallSecurity", "ShopClerk", "Biker", "Generic01", "Generic03"),
    "store_supermarket": ("ShopClerk", "MallSecurity", "Waiter_Diner", "Generic01", "Generic02", "Generic04"),
    "city_street": ("Generic01", "Generic02", "Generic03", "Police", "Biker", "OfficeWorkerSkirt", "Student", "ConstructionWorker", "Thug", "Classy"),
    "alley_urban": ("Thug", "Biker", "Bandit", "Generic04", "Generic05", "ConstructionWorker", "Police"),
    "house_exterior": ("Generic01", "Generic02", "Generic03", "Generic04", "Student", "ConstructionWorker", "Police"),
    "forest_woods": ("Ranger", "Camper", "Survivalist", "Hunter", "Fisherman", "Survivalist02"),
    "safehouse_kitchen": ("Generic01", "Generic02", "Bedroom", "Pajamas", "Chef", "Student"),
    "safehouse_living": ("Generic01", "Generic03", "Bedroom", "FitnessInstructor", "Pajamas", "OfficeWorker"),
    "safehouse_bedroom": ("Bedroom", "Pajamas", "Generic02", "Generic04", "Student"),
    "corridor_interior": ("Generic01", "Generic02", "OfficeWorker", "Student", "Bedroom"),
    "apartment_building": ("OfficeWorker", "Generic01", "Generic03", "Student", "FitnessInstructor", "Classy"),
}

_HAIR_TINTS: Tuple[Tuple[float, float, float, float], ...] = (
    (0.07, 0.06, 0.06, 1.0),  # preto
    (0.14, 0.09, 0.06, 1.0),  # castanho escuro
    (0.28, 0.18, 0.10, 1.0),  # castanho claro
    (0.46, 0.34, 0.16, 1.0),  # loiro
    (0.36, 0.15, 0.07, 1.0),  # ruivo
    (0.40, 0.38, 0.35, 1.0),  # grisalho
)

_OFFICIAL_PRESET_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "policeofficer",
        "label": "Policial (Knox County)",
        "profession": "policeofficer",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("police", "tshirt_police", "shirt_police", "formal"),
            "pants": ("police", "trousers_police", "trousers_denim"),
            "shoes": ("boot", "black", "army"),
            "hat": ("police", "deputy"),
            "hair": ("crewcut", "short", "messy"),
            "beard": ("stubble", "moustache"),
            "backpack": ("duffel", "alice"),
        },
        "hair_color": "dark_brown",
    },
    {
        "id": "fireofficer",
        "label": "Bombeiro",
        "profession": "fireofficer",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("fireman", "fire", "tshirt"),
            "pants": ("fireman", "fire", "trousers"),
            "shoes": ("boot", "black"),
            "hat": ("fireman", "helmet"),
            "hair": ("short", "crewcut"),
            "beard": ("full", "chops", "stubble"),
            "backpack": ("big", "hiking"),
        },
        "hair_color": "black",
    },
    {
        "id": "doctor",
        "label": "Médico / Enfermeiro",
        "profession": "doctor",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("scrub", "doctor", "white", "formal"),
            "pants": ("scrub", "white", "suit", "trousers"),
            "shoes": ("shoe", "white", "sneaker"),
            "hat": ("surgical", "medical"),
            "hair": ("parted", "neat", "short"),
            "beard": ("",),
            "backpack": ("satchel", "school"),
        },
        "hair_color": "brown",
    },
    {
        "id": "farmer",
        "label": "Fazendeiro",
        "profession": "farmer",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("lumberjack", "plaid", "denim", "work"),
            "pants": ("overall", "denim", "jean"),
            "shoes": ("boot", "brown", "work"),
            "hat": ("cowboy", "straw", "baseball"),
            "hair": ("messy", "mullet", "long"),
            "beard": ("full", "long", "goatee"),
            "backpack": ("hiking", "school"),
        },
        "hair_color": "brown",
    },
    {
        "id": "carpenter",
        "label": "Carpinteiro",
        "profession": "carpenter",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("lumberjack", "plaid", "flannel", "tshirt"),
            "pants": ("jean", "denim", "work", "cargo"),
            "shoes": ("boot", "brown"),
            "hat": ("beanie", "baseball"),
            "hair": ("messy", "short"),
            "beard": ("full", "goatee", "stubble"),
            "backpack": ("duffel", "hiking"),
        },
        "hair_color": "dark_brown",
    },
    {
        "id": "parkranger",
        "label": "Guarda Florestal",
        "profession": "parkranger",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("ranger", "green", "camo", "work"),
            "pants": ("ranger", "cargo", "olive", "green"),
            "shoes": ("boot", "brown", "army"),
            "hat": ("ranger", "cowboy", "boonie"),
            "hair": ("short", "crewcut"),
            "beard": ("moustache", "stubble"),
            "backpack": ("hiking", "alice"),
        },
        "hair_color": "brown",
    },
    {
        "id": "chef",
        "label": "Chef de Cozinha",
        "profession": "chef",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("chef", "white", "formal"),
            "pants": ("chef", "black", "trousers"),
            "shoes": ("black", "shoe"),
            "hat": ("chef", "toque"),
            "hair": ("short", "slick"),
            "beard": ("moustache", "goatee"),
            "backpack": ("school", "satchel"),
        },
        "hair_color": "black",
    },
    {
        "id": "veteran",
        "label": "Veterano Militar",
        "profession": "veteran",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("camo", "army", "olive", "tshirt"),
            "pants": ("camo", "army", "cargo"),
            "shoes": ("army", "boot", "black"),
            "hat": ("army", "helmet", "beret", "boonie"),
            "hair": ("crewcut", "buzz", "short"),
            "beard": ("stubble", "chops"),
            "backpack": ("alice", "military", "big"),
        },
        "hair_color": "grey",
    },
    {
        "id": "survivalist",
        "label": "Sobrevivencialista",
        "profession": "survivalist",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("camo", "hunter", "olive", "hoodie"),
            "pants": ("cargo", "camo", "denim"),
            "shoes": ("boot", "army"),
            "hat": ("beanie", "boonie", "baseball"),
            "hair": ("messy", "long", "short"),
            "beard": ("full", "long", "scruffy"),
            "backpack": ("alice", "big", "hiking"),
        },
        "hair_color": "dark_brown",
    },
    {
        "id": "constructionworker",
        "label": "Operário / Construção",
        "profession": "constructionworker",
        "role": "survivor",
        "gender": "male",
        "keywords": {
            "shirt": ("work", "hivis", "vest", "tshirt"),
            "pants": ("denim", "jean", "work"),
            "shoes": ("boot", "brown", "work"),
            "hat": ("hardhat", "helmet", "baseball"),
            "hair": ("short", "messy"),
            "beard": ("stubble", "goatee"),
            "backpack": ("duffel", "school"),
        },
        "hair_color": "brown",
    },
)


def get_outfits_cache_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_cache_dir(cache_dir), OUTFITS_CACHE_FILENAME)


def _strip_bom_xml(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raw_bytes = raw_bytes[3:]
    return raw_bytes.decode("utf-8", errors="ignore")


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _build_asset_maps(game_dir: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Indexa modelos `.x`/`.fbx` e texturas `.png` em lowercase para resolução rápida."""
    models_map: Dict[str, str] = {}
    tex_map: Dict[str, str] = {}
    if not game_dir or not os.path.isdir(game_dir):
        return models_map, tex_map

    models_root = os.path.join(game_dir, "media", "models_X")
    if os.path.isdir(models_root):
        for root, _dirs, files in os.walk(models_root):
            for fname in files:
                low_ext = os.path.splitext(fname)[1].lower()
                if low_ext not in (".x", ".fbx"):
                    continue
                full = os.path.join(root, fname)
                rel_no_ext = os.path.splitext(os.path.relpath(full, models_root))[0].replace("\\", "/").lower()
                models_map.setdefault(rel_no_ext, full)

    tex_root = os.path.join(game_dir, "media", "textures")
    if os.path.isdir(tex_root):
        for root, _dirs, files in os.walk(tex_root):
            for fname in files:
                if not fname.lower().endswith(".png"):
                    continue
                full = os.path.join(root, fname)
                rel_no_ext = os.path.splitext(os.path.relpath(full, tex_root))[0].replace("\\", "/").lower()
                tex_map.setdefault(rel_no_ext, full)
                base_no_ext = os.path.splitext(fname)[0].lower()
                tex_map.setdefault(base_no_ext, full)

    return models_map, tex_map


def _resolve_model_ref(ref: str, models_map: Dict[str, str]) -> str:
    clean = str(ref or "").strip().replace("\\", "/").strip("/").lower()
    if not clean or clean == "null":
        return ""
    if clean.endswith((".x", ".fbx")):
        clean = os.path.splitext(clean)[0]
    if clean in models_map:
        return models_map[clean]
    if clean.startswith("media/models_x/"):
        sub = clean[len("media/models_x/") :]
        return models_map.get(sub, "")
    return ""


def _resolve_tex_ref(ref: str, tex_map: Dict[str, str]) -> str:
    clean = str(ref or "").strip().replace("\\", "/").strip("/").lower()
    if not clean or clean == "null":
        return ""
    if clean.endswith(".png"):
        clean = os.path.splitext(clean)[0]
    if clean in tex_map:
        return tex_map[clean]
    if clean.startswith("media/textures/"):
        sub = clean[len("media/textures/") :]
        if sub in tex_map:
            return tex_map[sub]
    base = os.path.basename(clean)
    return tex_map.get(base, "")


def _classify_clothing_category(name: str, model_ref: str, attach_bone: str) -> str:
    blob = f"{name} {model_ref} {attach_bone}".lower()
    if any(k in blob for k in ("hat", "cap", "helmet", "beret", "beanie", "hood", "visor", "head")):
        return "hat"
    if any(k in blob for k in ("bag", "backpack", "satchel", "duffel", "alice", "pack")):
        return "backpack"
    if any(k in blob for k in ("jacket", "coat", "poncho", "parka", "hoodie", "vest", "suitjacket", "blazer")):
        return "jacket"
    if any(k in blob for k in ("shirt", "tshirt", "sweater", "jumper", "blouse", "apron", "top")):
        return "shirt"
    if any(k in blob for k in ("trouser", "pant", "jean", "short", "skirt", "overall", "boilersuit")):
        return "pants"
    if any(k in blob for k in ("shoe", "boot", "sneaker", "sandal")):
        return "shoes"
    if any(k in blob for k in ("glass", "tie", "scarf", "belt", "watch", "glove", "mask")):
        return "accessory"
    return "other"


def parse_clothing_items(
    game_dir: str,
    models_map: Optional[Dict[str, str]] = None,
    tex_map: Optional[Dict[str, str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Parse de `media/clothing/clothingItems/*.xml` indexado por GUID."""
    ci_dir = os.path.join(game_dir, "media", "clothing", "clothingItems")
    if not os.path.isdir(ci_dir):
        return {}
    if models_map is None or tex_map is None:
        models_map, tex_map = _build_asset_maps(game_dir)

    out: Dict[str, Dict[str, Any]] = {}
    for fname in sorted(os.listdir(ci_dir)):
        if not fname.lower().endswith(".xml"):
            continue
        full = os.path.join(ci_dir, fname)
        try:
            xml_txt = _strip_bom_xml(open(full, "rb").read())
            root = ET.fromstring(xml_txt)
        except (ET.ParseError, OSError):
            continue
        guid = (root.findtext("m_GUID") or "").strip().lower()
        if not guid:
            continue
        stem = os.path.splitext(fname)[0]
        male_ref = (root.findtext("m_MaleModel") or "").strip()
        female_ref = (root.findtext("m_FemaleModel") or "").strip()
        is_static = (root.findtext("m_Static") or "").strip().lower() == "true"
        attach_bone = (root.findtext("m_AttachBone") or "").strip()

        raw_tex = [
            (el.text or "").strip()
            for el in list(root.findall("textureChoices")) + list(root.findall("m_BaseTextures"))
            if (el.text or "").strip()
        ]
        resolved_tex: List[str] = []
        seen_t: Set[str] = set()
        for rt in raw_tex:
            rp = _resolve_tex_ref(rt, tex_map)
            if rp and rp not in seen_t:
                resolved_tex.append(rp)
                seen_t.add(rp)

        out[guid] = {
            "guid": guid,
            "name": stem,
            "category": _classify_clothing_category(stem, f"{male_ref} {female_ref}", attach_bone),
            "male_model": _resolve_model_ref(male_ref, models_map),
            "female_model": _resolve_model_ref(female_ref, models_map),
            "textures": resolved_tex[:6],
            "is_static": is_static,
            "attach_bone": attach_bone,
        }
    return out


def parse_clothing_outfits(
    game_dir: str,
    items_by_guid: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Parse de `media/clothing/clothing.xml` (outfits masculinos e femininos)."""
    c_path = os.path.join(game_dir, "media", "clothing", "clothing.xml")
    result: Dict[str, Dict[str, Dict[str, Any]]] = {"male": {}, "female": {}}
    if not os.path.isfile(c_path):
        return result
    try:
        xml_txt = _strip_bom_xml(open(c_path, "rb").read())
        root = ET.fromstring(xml_txt)
    except (ET.ParseError, OSError):
        return result

    for tag, gender in (("m_MaleOutfits", "male"), ("m_FemaleOutfits", "female")):
        for outfit_el in root.findall(tag):
            name = (outfit_el.findtext("m_Name") or "").strip()
            if not name:
                continue
            guid = (outfit_el.findtext("m_Guid") or "").strip().lower()
            items_resolved: List[Dict[str, Any]] = []
            for it_el in outfit_el.findall("m_items"):
                iguid = (it_el.findtext("itemGUID") or "").strip().lower()
                if not iguid or iguid not in items_by_guid:
                    continue
                meta = items_by_guid[iguid]
                prob_raw = (it_el.findtext("probability") or "1.0").strip()
                try:
                    prob = float(prob_raw)
                except ValueError:
                    prob = 1.0
                model_key = "male_model" if gender == "male" else "female_model"
                tex_list = meta.get("textures") or []
                items_resolved.append(
                    {
                        "name": meta["name"],
                        "category": meta["category"],
                        "probability": round(prob, 2),
                        "model_path": meta.get(model_key) or "",
                        "texture_path": tex_list[0] if tex_list else "",
                        "is_static": bool(meta.get("is_static")),
                        "attach_bone": str(meta.get("attach_bone") or ""),
                    }
                )
            if items_resolved:
                result[gender][name] = {
                    "name": name,
                    "guid": guid,
                    "gender": gender,
                    "items": items_resolved,
                }
    return result


def parse_hair_and_beard_styles(
    game_dir: str,
    models_map: Optional[Dict[str, str]] = None,
    tex_map: Optional[Dict[str, str]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Parse de `hairStyles.xml` e `beardStyles.xml` com resolução de modelos `.X`."""
    if models_map is None or tex_map is None:
        models_map, tex_map = _build_asset_maps(game_dir)

    out: Dict[str, List[Dict[str, Any]]] = {"hair_male": [], "hair_female": [], "beards": []}
    h_path = os.path.join(game_dir, "media", "hairStyles", "hairStyles.xml")
    if os.path.isfile(h_path):
        try:
            root = ET.fromstring(_strip_bom_xml(open(h_path, "rb").read()))
            for tag, out_key in (("male", "hair_male"), ("female", "hair_female")):
                for el in root.findall(tag):
                    name = (el.findtext("name") or "").strip()
                    model_ref = (el.findtext("model") or "").strip()
                    tex_ref = (el.findtext("texture") or "").strip()
                    if not name or name.lower() == "bald":
                        continue
                    m_path = _resolve_model_ref(model_ref, models_map)
                    if not m_path:
                        continue
                    no_choose = (el.findtext("noChoose") or "").strip().lower() == "true"
                    out[out_key].append(
                        {
                            "name": name,
                            "model_path": m_path,
                            "texture_path": _resolve_tex_ref(tex_ref, tex_map),
                            "zombie_allowed": not no_choose,
                        }
                    )
        except (ET.ParseError, OSError):
            pass

    b_path = os.path.join(game_dir, "media", "hairStyles", "beardStyles.xml")
    if os.path.isfile(b_path):
        try:
            root = ET.fromstring(_strip_bom_xml(open(b_path, "rb").read()))
            for el in root.findall("style"):
                name = (el.findtext("name") or "").strip()
                model_ref = (el.findtext("model") or "").strip()
                tex_ref = (el.findtext("texture") or "").strip()
                if not name:
                    continue
                m_path = _resolve_model_ref(model_ref, models_map)
                if not m_path:
                    continue
                out["beards"].append(
                    {
                        "name": name,
                        "model_path": m_path,
                        "texture_path": _resolve_tex_ref(tex_ref, tex_map),
                    }
                )
        except (ET.ParseError, OSError):
            pass
    return out


def _strip_lua_comments(text: str) -> str:
    return re.sub(r"--[^\r\n]*", "", text)


def parse_zombies_zone_definition(game_dir: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse de `ZombiesZoneDefinition.lua` (`NPCs/` ou `Definitions/`)."""
    candidates = (
        os.path.join(game_dir, "media", "lua", "shared", "NPCs", "ZombiesZoneDefinition.lua"),
        os.path.join(game_dir, "media", "lua", "shared", "Definitions", "ZombiesZoneDefinition.lua"),
    )
    lua_path = next((p for p in candidates if os.path.isfile(p)), "")
    if not lua_path:
        return {}
    try:
        raw = _strip_lua_comments(open(lua_path, "r", encoding="utf-8", errors="ignore").read())
    except OSError:
        return {}

    zones: Dict[str, List[Dict[str, Any]]] = {}
    zone_re = re.compile(r"ZombiesZoneDefinition\.([A-Za-z0-9_]+)\s*=\s*\{")
    for m in zone_re.finditer(raw):
        zname = m.group(1)
        start = m.end() - 1
        depth = 0
        end = start
        for idx in range(start, len(raw)):
            if raw[idx] == "{":
                depth += 1
            elif raw[idx] == "}":
                depth -= 1
                if depth == 0:
                    end = idx
                    break
        body = raw[start + 1 : end]
        entries: List[Dict[str, Any]] = []
        for em in re.finditer(r"\{([^{}]+)\}", body):
            block = em.group(1)
            nm = re.search(r'name\s*=\s*"([^"]+)"', block)
            if not nm:
                continue
            ch_m = re.search(r"chance\s*=\s*([0-9.]+)", block)
            gd_m = re.search(r'gender\s*=\s*"([^"]+)"', block)
            entries.append(
                {
                    "name": nm.group(1).strip(),
                    "chance": float(ch_m.group(1)) if ch_m else 10.0,
                    "gender": gd_m.group(1).strip().lower() if gd_m else "any",
                }
            )
        if entries:
            zones[zname] = entries
    return zones


def parse_clothing_selection_definitions(game_dir: str) -> Dict[str, Dict[str, List[str]]]:
    """Parse de `ClothingSelectionDefinitions.lua` (profissões -> slots -> itens)."""
    lua_path = os.path.join(game_dir, "media", "lua", "shared", "Definitions", "ClothingSelectionDefinitions.lua")
    if not os.path.isfile(lua_path):
        return {}
    try:
        raw = _strip_lua_comments(open(lua_path, "r", encoding="utf-8", errors="ignore").read())
    except OSError:
        return {}

    profs: Dict[str, Dict[str, List[str]]] = {}
    prof_re = re.compile(r"ClothingSelectionDefinitions\.([A-Za-z0-9_]+)\s*=\s*\{")
    for m in prof_re.finditer(raw):
        pname = m.group(1).lower()
        start = m.end() - 1
        depth = 0
        end = start
        for idx in range(start, len(raw)):
            if raw[idx] == "{":
                depth += 1
            elif raw[idx] == "}":
                depth -= 1
                if depth == 0:
                    end = idx
                    break
        body = raw[start + 1 : end]
        slots: Dict[str, List[str]] = {}
        for sm in re.finditer(r"([A-Za-z0-9_]+)\s*=\s*\{[^{}]*?items\s*=\s*\{([^{}]+)\}", body, re.DOTALL):
            slot_name = sm.group(1)
            item_ids = re.findall(r'"([^"]+)"', sm.group(2))
            if item_ids:
                existing = slots.setdefault(slot_name, [])
                for iid in item_ids:
                    if iid not in existing:
                        existing.append(iid)
        if slots:
            profs[pname] = slots
    return profs


def build_pz_outfit_catalog(
    game_dir: Optional[str] = None,
    cache_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Extrai o catálogo oficial leve do PZ para `I:\\PZ-Assets-Blender\\pz_outfits_cache.json`."""
    eff_game = get_pz_game_dir(game_dir)
    eff_cache_path = cache_path or get_outfits_cache_path()
    models_map, tex_map = _build_asset_maps(eff_game)

    items_by_guid = parse_clothing_items(eff_game, models_map=models_map, tex_map=tex_map)
    outfits_all = parse_clothing_outfits(eff_game, items_by_guid)
    hair_beard = parse_hair_and_beard_styles(eff_game, models_map=models_map, tex_map=tex_map)
    zones = parse_zombies_zone_definition(eff_game)
    professions = parse_clothing_selection_definitions(eff_game)

    male_names = set(outfits_all["male"].keys())
    female_names = set(outfits_all["female"].keys())
    generic_fallback = sorted(n for n in male_names if n.lower().startswith("generic"))

    # Constrói mapeamento dos 16 ambientes usando outfits reais existentes + zonas do Lua
    zone_mappings: Dict[str, List[str]] = {}
    used_outfit_names: Set[str] = set()
    for env_key, preferred in ENV_OUTFIT_POOLS.items():
        pool: List[str] = []
        for pref in preferred:
            if pref in male_names or pref in female_names:
                if pref not in pool:
                    pool.append(pref)
        if not pool:
            pool = list(generic_fallback[:6])
        if not pool:
            pool = sorted(male_names)[:6]
        zone_mappings[env_key] = pool
        used_outfit_names.update(pool)

    # Salva apenas os outfits utilizados pelas zonas + amostra extra leve (JSON enxuto)
    compact_male: Dict[str, Dict[str, Any]] = {}
    compact_female: Dict[str, Dict[str, Any]] = {}
    for nm in sorted(used_outfit_names):
        if nm in outfits_all["male"]:
            compact_male[nm] = outfits_all["male"][nm]
        if nm in outfits_all["female"]:
            compact_female[nm] = outfits_all["female"][nm]

    catalog: Dict[str, Any] = {
        "version": OUTFITS_CACHE_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "clothing_items": len(items_by_guid),
            "male_outfits": len(outfits_all["male"]),
            "female_outfits": len(outfits_all["female"]),
            "curated_outfits": len(compact_male) + len(compact_female),
            "hair_styles": len(hair_beard["hair_male"]) + len(hair_beard["hair_female"]),
            "beard_styles": len(hair_beard["beards"]),
            "zones_parsed": len(zones),
            "professions_parsed": len(professions),
            "zone_mappings": len(zone_mappings),
        },
        "zone_mappings": zone_mappings,
        "outfits": {"male": compact_male, "female": compact_female},
        "hair_styles": {"male": hair_beard["hair_male"][:40], "female": hair_beard["hair_female"][:40]},
        "beard_styles": hair_beard["beards"][:20],
        "zones_lua_names": sorted(zones.keys()),
        "professions_raw": professions,
    }
    _atomic_write_json(eff_cache_path, catalog)
    return catalog


def load_pz_outfit_catalog(cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """Lê `pz_outfits_cache.json` com cache em memória por `mtime`."""
    path = get_outfits_cache_path(cache_dir)
    if not path or not os.path.isfile(path):
        return {}
    try:
        mtime = float(os.path.getmtime(path))
        cached = _OUTFITS_MEM_CACHE.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        data = json.loads(open(path, "r", encoding="utf-8").read())
        if not isinstance(data, dict):
            return {}
        _OUTFITS_MEM_CACHE[path] = (mtime, data)
        return data
    except (OSError, ValueError):
        return {}


def count_cached_outfits(cache_dir: Optional[str] = None) -> int:
    data = load_pz_outfit_catalog(cache_dir=cache_dir)
    if not data:
        return 0
    counts = data.get("counts") or {}
    return int(counts.get("male_outfits") or 0) + int(counts.get("female_outfits") or 0)


_FEMALE_OUTFIT_KEYWORDS = (
    "nurse",
    "waitress",
    "cheerleader",
    "dress",
    "skirt",
    "bride",
    "ballerina",
    "female",
    "woman",
    "lady",
    "maid",
)


def pick_zombie_outfit_for_environment(
    environment: str,
    seed_idx: int = 0,
    gender: str = "male",
    cache_dir: Optional[str] = None,
    game_dir: Optional[str] = None,
    scene_idx: int = 0,
) -> Optional[Dict[str, Any]]:
    """Retorna um loadout completo e variado de zumbi contextual (sem barba em outfits femininos)."""
    import hashlib

    data = load_pz_outfit_catalog(cache_dir=cache_dir)
    if not data:
        return None
    env_key = str(environment or "city_street").strip().lower()
    g = "female" if str(gender or "").lower().startswith("f") else "male"
    zone_map = data.get("zone_mappings") or {}
    pool = list(zone_map.get(env_key) or zone_map.get("city_street") or [])
    male_outfits = (data.get("outfits") or {}).get("male") or {}
    female_outfits = (data.get("outfits") or {}).get("female") or {}
    outfits_g = female_outfits if g == "female" else (male_outfits or female_outfits)
    valid_pool = [nm for nm in pool if nm in outfits_g]
    if not valid_pool:
        valid_pool = sorted(outfits_g.keys())
    if not valid_pool:
        return None

    idx = abs(int(seed_idx))
    s_idx = abs(int(scene_idx))
    digest = hashlib.sha256(f"{env_key}:{s_idx}:{idx}".encode("utf-8")).digest()
    h_outfit = int.from_bytes(digest[0:4], "big")
    h_hair = int.from_bytes(digest[4:8], "big")
    h_tint = int.from_bytes(digest[8:12], "big")
    h_beard = int.from_bytes(digest[12:16], "big")

    chosen_name = valid_pool[idx % len(valid_pool)] if s_idx == 0 else valid_pool[(h_outfit + idx) % len(valid_pool)]
    outfit = outfits_g[chosen_name]
    chosen_low = chosen_name.lower()
    is_hazmat = "hazard" in chosen_low
    is_female_outfit = (
        g == "female"
        or any(kw in chosen_low for kw in _FEMALE_OUTFIT_KEYWORDS)
        or (chosen_name in female_outfits and chosen_name not in male_outfits)
    )

    skinned_clothes: List[Dict[str, Any]] = []
    gear: Dict[str, Any] = {}
    used_cats: Set[str] = set()
    for it in outfit.get("items") or []:
        m_path = str(it.get("model_path") or "")
        t_path = str(it.get("texture_path") or "")
        cat = str(it.get("category") or "other")
        if not m_path or not os.path.isfile(m_path):
            continue
        m_low = os.path.basename(m_path).lower()
        # Evita macacão azul/jaqueta acolchoada exceto quando o outfit oficial for HazardSuit
        if not is_hazmat and ("boilersuit" in m_low or "jacketpadded" in m_low):
            continue
        if cat == "hat" and bool(it.get("is_static")) and "hat" not in gear:
            gear["hat"] = {
                "id": str(it.get("name") or "hat"),
                "model_path": m_path,
                "texture_path": t_path,
                "is_skinned": False,
                "bone_slot": "head",
            }
        elif cat in ("jacket", "shirt", "pants") and not bool(it.get("is_static")) and cat not in used_cats:
            if t_path and os.path.isfile(t_path):
                skinned_clothes.append({"model_path": m_path, "texture_path": t_path, "name": it.get("name") or ""})
                used_cats.add(cat)

    # Cabelo 3D oficial variado por ambiente + cena + seed
    hair_gender = "female" if is_female_outfit else g
    hairs = ((data.get("hair_styles") or {}).get(hair_gender) or (data.get("hair_styles") or {}).get(g) or [])
    valid_hairs = [h for h in hairs if h.get("model_path") and os.path.isfile(h["model_path"]) and h.get("zombie_allowed", True)]
    hair_tint = list(_HAIR_TINTS[h_tint % len(_HAIR_TINTS)])
    if valid_hairs:
        h_pick = valid_hairs[h_hair % len(valid_hairs)]
        gear["hair"] = {
            "id": str(h_pick.get("name") or "hair"),
            "model_path": str(h_pick["model_path"]),
            "texture_path": str(h_pick.get("texture_path") or ""),
            "tint_color": hair_tint,
            "is_skinned": True,
            "bone_slot": "head",
        }

    # NUNCA anexar barba em personagens ou outfits femininos (ex.: Nurse)
    beards = data.get("beard_styles") or []
    if not is_female_outfit and g == "male" and beards and (h_beard % 2 == 1):
        valid_beards = [b for b in beards if b.get("model_path") and os.path.isfile(b["model_path"])]
        if valid_beards:
            b_pick = valid_beards[(h_beard >> 1) % len(valid_beards)]
            gear["beard"] = {
                "id": str(b_pick.get("name") or "beard"),
                "model_path": str(b_pick["model_path"]),
                "texture_path": str(b_pick.get("texture_path") or ""),
                "tint_color": hair_tint,
                "is_skinned": True,
                "bone_slot": "head",
            }

    skin_png = build_pz_character_skin(
        role="zombie",
        variant=(h_outfit + len(env_key)) % 8,
        bloody=True,
        dirty=True,
        game_dir=game_dir,
    ) or ""

    return {
        "outfit_name": chosen_name,
        "environment": env_key,
        "gender": "female" if is_female_outfit else g,
        "skin_png_path": skin_png,
        "skinned_clothes": skinned_clothes,
        "gear": gear,
        "frame_offset": (h_hair + idx * 7) % 24,
    }


def _find_best_option_id(items: Sequence[Dict[str, Any]], keywords: Sequence[str]) -> str:
    if not items or not keywords:
        return ""
    for kw in keywords:
        kw_l = str(kw or "").strip().lower()
        if not kw_l:
            return ""
        for it in items:
            blob = f"{it.get('id', '')} {it.get('label', '')}".lower()
            if kw_l in blob:
                return str(it.get("id") or "")
    return ""


def list_official_character_presets(
    cache_dir: Optional[str] = None,
    options: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Retorna presets curados de profissões oficiais do PZ mapeados para os IDs do Elenco PZ."""
    opts = options if isinstance(options, dict) else {}
    shirts = opts.get("shirts") or []
    pants = opts.get("pants") or []
    shoes = opts.get("shoes") or []
    hats = opts.get("hats") or []
    hairs = opts.get("hairs") or []
    beards = opts.get("beards") or []
    backpacks = opts.get("backpacks") or []

    presets: List[Dict[str, Any]] = []
    for spec in _OFFICIAL_PRESET_SPECS:
        kws = spec["keywords"]
        presets.append(
            {
                "id": spec["id"],
                "label": spec["label"],
                "profession": spec["profession"],
                "role": spec["role"],
                "gender": spec["gender"],
                "shirt_id": _find_best_option_id(shirts, kws.get("shirt") or ()),
                "pants_id": _find_best_option_id(pants, kws.get("pants") or ()),
                "shoes_id": _find_best_option_id(shoes, kws.get("shoes") or ()),
                "hat_id": _find_best_option_id(hats, kws.get("hat") or ()),
                "hair_id": _find_best_option_id(hairs, kws.get("hair") or ()),
                "beard_id": _find_best_option_id(beards, kws.get("beard") or ()),
                "backpack_id": _find_best_option_id(backpacks, kws.get("backpack") or ()),
                "hair_color": spec.get("hair_color") or "dark_brown",
                "beard_color": spec.get("hair_color") or "dark_brown",
            }
        )
    return presets
