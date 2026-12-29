"""Dossiê Vivo do Project Zomboid (AnimSets + scripts locais + regras canônicas + Wiki opcional).

Combina:
1. Extração somente leitura de `media/AnimSets/player/` e `media/scripts/` da instalação Steam;
2. Base curada e offline de mecânicas invioláveis e direção de arte do PZ (`PZ_CANONICAL_RULES`);
3. Sincronizador opcional da `pzwiki.net` via MediaWiki API (timeout curto + cache local);
4. Injeção contextual enxuta no `script_generator.py` e validador determinístico no `script_guard.py`.
"""

import json
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir

DOSSIER_VERSION = "1.0"
DOSSIER_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pz_dossier_data.json")
PZ_WIKI_API_URL = "https://pzwiki.net/w/api.php"

_DEFAULT_WIKI_TITLES: Tuple[str, ...] = (
    "Microwave",
    "Fire",
    "Generator",
    "Moodles",
    "Window",
    "Agriculture",
)

# Regras canônicas e invioláveis do Project Zomboid em PT-BR (base offline completa)
PZ_CANONICAL_RULES: Dict[str, Dict[str, Any]] = {
    "fire_microwave": {
        "titulo": "Incêndio & Micro-ondas",
        "keywords": ("micro-ondas", "microondas", "metal", "lata", "sopa", "panela", "fogo", "incendio", "faisca", "extintor", "fumaca", "queim"),
        "regras": [
            "Qualquer metal, lata ou panela dentro do micro-ondas solta faíscas e inicia incêndio rapidamente.",
            "Água só apaga foco inicial pequeno e precisa estar no inventário principal (nunca dentro da mochila).",
            "Extintor de incêndio apaga foco ativo; sem extintor nem água imediata, a prioridade é abandonar a base.",
            "O fogo se espalha por paredes e pisos de madeira e o clarão/barulho atrai zumbis da vizinhança.",
        ],
    },
    "generator": {
        "titulo": "Gerador & Monóxido de Carbono",
        "keywords": ("gerador", "energia", "eletric", "combustivel", "gasolina", "jerrycan", "monoxido", "intoxica", "fumaca", "posto"),
        "regras": [
            "Operar gerador dentro de ambiente fechado causa intoxicação silenciosa por monóxido de carbono e fumaça.",
            "O gerador deve ficar sempre no lado externo (quintal, calçada ou rua aberta), nunca em quarto/cozinha/porão fechado.",
            "Geradores produzem ruído contínuo que atrai zumbis e consomem gasolina (galão/jerrycan).",
        ],
    },
    "windows_barricades": {
        "titulo": "Janelas, Vidro & Barricadas",
        "keywords": ("janela", "vidro", "caco", "barricada", "tabua", "prego", "pular", "escapar", "fuga", "porta"),
        "regras": [
            "Pular janela quebrada sem luvas ou sem limpar os cacos corta as mãos e causa sangramento.",
            "Em incêndio, pular janela ocorre sempre de dentro para fora; no exterior, afaste-se da janela em chamas.",
            "Barricadas de tábuas com pregos retardam a horda, mas o barulho da martelada atrai zumbis próximos.",
        ],
    },
    "health_moodles": {
        "titulo": "Saúde, Ferimentos & Moodles",
        "keywords": ("sangr", "bandagem", "ferid", "curativo", "mordid", "infec", "panico", "exaust", "cansac", "fome", "sede", "doenc", "podre", "enjoo"),
        "regras": [
            "Sangramento exige bandagem ou pano limpo aplicado na região ferida (ação bandage + item bandage).",
            "Pânico sobe rapidamente diante de zumbis ou incêndio próximo; comida podre, crua ou queimada gera enjoo.",
            "Sobrecarga drena estamina e exaustão reduz drasticamente o dano corpo a corpo.",
        ],
    },
    "zombies_stealth": {
        "titulo": "Zumbis, Som & Furtividade",
        "keywords": ("zumbi", "horda", "alarme", "tiro", "espingarda", "barulho", "som", "furtiv", "agach", "correr", "chuva", "noite"),
        "regras": [
            "Som alto (tiro, alarme de carro/casa, explosão, fogo e corrida) atrai a horda de grandes distâncias.",
            "Caminhar agachado (furtivo) e evitar luz direta à noite reduzem a detecção.",
            "Noite e chuva reduzem visibilidade de sobreviventes e exigem lanterna em ambientes escuros.",
        ],
    },
    "farming_rural": {
        "titulo": "Horta, Fazenda & Sobrevivência Rural",
        "keywords": ("horta", "plantacao", "colheita", "semente", "regar", "fazenda", "celeiro", "fogueira", "floresta", "mato", "barraca"),
        "regras": [
            "A horta segue o ciclo terra arada -> sementes -> rega -> colheita; sem água as plantas secam.",
            "Fogueira cozinha alimentos e aquece, mas queima gravemente se o personagem pisar sobre as chamas.",
            "Na floresta ou mata fechada, árvores reduzem visibilidade e escondem zumbis próximos.",
        ],
    },
    "art_direction": {
        "titulo": "Diretrizes de Direção de Arte PZ",
        "keywords": (),
        "regras": [
            "Estética Knox Country (anos 90): paleta fosca e dessaturada (Roughness >= 0.84).",
            "Escala adulta fiel às portas e geladeiras do jogo (1.30u), sem bonecos minúsculos ou exageros.",
            "Atuação física sempre subordinada à mecânica real: nunca equipar armas sem citação na narração.",
        ],
    },
}

_TRACKED_ITEM_MAP: Dict[str, str] = {
    "extinguisher": "extinguisher",
    "fireextinguisher": "extinguisher",
    "waterbottle": "water_bottle",
    "waterbottlefull": "water_bottle",
    "bottle": "water_bottle",
    "crowbar": "crowbar",
    "fireaxe": "axe",
    "axe": "axe",
    "handaxe": "axe",
    "woodaxe": "axe",
    "flashlight": "flashlight",
    "torch": "flashlight",
    "handtorch": "flashlight",
    "bandage": "bandage",
    "alcoholbandage": "bandage",
    "rippedsheets": "bandage",
    "pan": "pan",
    "fryingpan": "pan",
    "saucepan": "pan",
    "tinnedsoup": "canned_soup",
    "tinnedsoupopen": "canned_soup",
    "cannedsoup": "canned_soup",
    "tinbeans": "canned_soup",
    "generator": "none",
    "petrolcan": "none",
    "gascan": "none",
    "hammer": "none",
    "saw": "none",
    "tinopener": "none",
}

_CURATED_ACTION_KEYWORDS: Tuple[str, ...] = (
    "bandage",
    "loot",
    "window",
    "door",
    "eat",
    "drink",
    "extinguish",
    "barricade",
    "craft",
    "dump",
    "read",
    "repair",
    "fill",
    "equip",
    "attach",
    "shove",
    "walk",
    "run",
    "idle",
    "generator",
)

_ITEM_BLOCK_RE = re.compile(r"\bitem\s+([A-Za-z0-9_]+)\s*\{([^}]*)\}", re.DOTALL)
_KV_RE = re.compile(r"^\s*(DisplayCategory|ItemType|Type|StaticModel|WorldStaticModel|AttachmentType|Tags)\s*=\s*([^,\r\n]+)", re.MULTILINE)


def _strip_accents(raw: str) -> str:
    txt = unicodedata.normalize("NFD", str(raw or "").lower())
    return "".join(ch for ch in txt if unicodedata.category(ch) != "Mn")


def _atomic_write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.replace(tmp_path, path)


def _parse_animset_xml(xml_path: str, folder_name: str) -> Optional[Dict[str, Any]]:
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except (ET.ParseError, OSError):
        return None
    name = (root.findtext("m_Name") or os.path.splitext(os.path.basename(xml_path))[0]).strip()
    anim_name = (root.findtext("m_AnimName") or "").strip()
    blend_raw = (root.findtext("m_BlendTime") or "").strip()
    try:
        blend_time = round(float(blend_raw), 2) if blend_raw else 0.0
    except ValueError:
        blend_time = 0.0

    conds: List[str] = []
    for cond in root.findall("m_Conditions"):
        c_name = (cond.findtext("m_Name") or "").strip()
        c_val = (cond.findtext("m_Value") or "").strip()
        if c_name:
            conds.append(f"{c_name}={c_val}" if c_val else c_name)

    events: List[str] = []
    for ev in root.findall("m_Events"):
        ev_name = (ev.findtext("m_EventName") or "").strip()
        ev_val = (ev.findtext("m_ParameterValue") or "").strip()
        if ev_name:
            events.append(f"{ev_name}:{ev_val}" if ev_val else ev_name)

    return {
        "group": folder_name,
        "name": name,
        "anim_name": anim_name,
        "blend_time": blend_time,
        "conditions": conds[:5],
        "events": events[:4],
    }


def extract_local_pz_rules(game_dir: Optional[str] = None) -> Dict[str, Any]:
    """Extrai resumo compacto de `media/AnimSets/player/` e `media/scripts/` (somente leitura)."""
    eff_game = str(game_dir or get_pz_game_dir() or "").strip()
    result: Dict[str, Any] = {
        "game_detected": False,
        "game_dir": eff_game,
        "animsets_scanned": 0,
        "actions_curated": [],
        "idle_states": [],
        "condition_vars": [],
        "survival_items": {},
    }
    if not eff_game or not os.path.isdir(eff_game):
        return result

    result["game_detected"] = True
    anim_root = os.path.join(eff_game, "media", "AnimSets", "player")
    curated_actions: List[Dict[str, Any]] = []
    idle_states: List[Dict[str, Any]] = []
    cond_vars = set()
    scanned = 0

    for sub in ("actions", "idle", "climbwindow"):
        sub_dir = os.path.join(anim_root, sub)
        if not os.path.isdir(sub_dir):
            continue
        for fname in sorted(os.listdir(sub_dir)):
            if not fname.lower().endswith(".xml"):
                continue
            scanned += 1
            parsed = _parse_animset_xml(os.path.join(sub_dir, fname), sub)
            if not parsed:
                continue
            for c in parsed["conditions"]:
                var = c.split("=", 1)[0].strip()
                if var:
                    cond_vars.add(var)
            low_n = f"{parsed['name']} {parsed['anim_name']}".lower()
            if sub == "idle":
                if len(idle_states) < 16:
                    idle_states.append(parsed)
            elif sub == "climbwindow" or any(kw in low_n for kw in _CURATED_ACTION_KEYWORDS):
                if len(curated_actions) < 42:
                    curated_actions.append(parsed)

    result["animsets_scanned"] = scanned
    result["actions_curated"] = curated_actions
    result["idle_states"] = idle_states
    result["condition_vars"] = sorted(cond_vars)[:24]

    # Escaneamento rápido de itens em media/scripts/**/*.txt (apenas itens rastreados)
    scripts_root = os.path.join(eff_game, "media", "scripts")
    items_found: Dict[str, Dict[str, Any]] = {}
    if os.path.isdir(scripts_root):
        for dirpath, _dirs, files in os.walk(scripts_root):
            for fname in sorted(files):
                if not fname.lower().endswith(".txt"):
                    continue
                if fname.lower().endswith("_xuisKin.txt".lower()):
                    continue
                fpath = os.path.join(dirpath, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as fh:
                        raw = fh.read()
                except OSError:
                    continue
                if "item " not in raw:
                    continue
                for m in _ITEM_BLOCK_RE.finditer(raw):
                    item_id = m.group(1).strip()
                    key_norm = item_id.lower()
                    if key_norm not in _TRACKED_ITEM_MAP or item_id in items_found:
                        continue
                    body = m.group(2)
                    meta: Dict[str, Any] = {
                        "item_id": item_id,
                        "hand_item": _TRACKED_ITEM_MAP[key_norm],
                    }
                    for km in _KV_RE.finditer(body):
                        meta[km.group(1)] = km.group(2).strip()
                    items_found[item_id] = meta
    result["survival_items"] = dict(sorted(items_found.items()))
    return result


def _validate_wiki_url(url: str) -> str:
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in {"pzwiki.net", "www.pzwiki.net"}:
        raise ValueError(f"Endpoint da PZ Wiki não permitido: '{clean}'.")
    return clean


def sync_pz_wiki_summaries(
    topics: Optional[Sequence[str]] = None,
    cache_dir: Optional[str] = None,
    timeout_sec: int = 6,
) -> Dict[str, str]:
    """Sincroniza resumos curtos da `pzwiki.net` (opcional, cache local, tolerante a offline)."""
    eff_cache = str(cache_dir or get_pz_cache_dir()).strip()
    wiki_cache_path = os.path.join(eff_cache, "pz_wiki_cache.json")
    existing: Dict[str, str] = {}
    if os.path.isfile(wiki_cache_path):
        try:
            loaded = json.loads(open(wiki_cache_path, "r", encoding="utf-8").read())
            if isinstance(loaded, dict):
                existing = {str(k): str(v) for k, v in (loaded.get("summaries") or loaded).items() if isinstance(v, str)}
        except (OSError, ValueError):
            existing = {}

    titles = [str(t).strip() for t in (topics or _DEFAULT_WIKI_TITLES) if str(t).strip()]
    if not titles:
        return existing

    try:
        base_url = _validate_wiki_url(PZ_WIKI_API_URL)
        params = urllib.parse.urlencode(
            {
                "action": "query",
                "prop": "extracts",
                "exintro": "1",
                "explaintext": "1",
                "redirects": "1",
                "format": "json",
                "titles": "|".join(titles[:12]),
            }
        )
        req = urllib.request.Request(
            f"{base_url}?{params}",
            headers={"User-Agent": "GrowthEngineVideoFactory/1.0 (local research cache)"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=max(2, int(timeout_sec))) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        pages = ((payload or {}).get("query") or {}).get("pages") or {}
        for page in pages.values():
            if not isinstance(page, dict):
                continue
            title = str(page.get("title") or "").strip()
            extract = re.sub(r"\s+", " ", str(page.get("extract") or "")).strip()
            if title and extract:
                existing[title] = extract[:420]
        _atomic_write_text(
            wiki_cache_path,
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "source": PZ_WIKI_API_URL,
                    "summaries": existing,
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        # Fallback silencioso para operação 100% offline
        return existing
    return existing


def _render_dossier_markdown(dossier: Dict[str, Any]) -> str:
    local = dossier.get("local") or {}
    canonical = dossier.get("canonical_rules") or PZ_CANONICAL_RULES
    wiki = dossier.get("wiki_summaries") or {}
    lines = [
        "# Dossiê Vivo do Project Zomboid — Fábrica de Vídeos",
        "",
        f"- **Versão:** `{dossier.get('version', DOSSIER_VERSION)}`",
        f"- **Atualizado em:** `{dossier.get('updated_at', '')}`",
        f"- **Instalação local detectada:** `{'Sim' if local.get('game_detected') else 'Não'}`",
        f"- **AnimSets escaneados:** `{local.get('animsets_scanned', 0)}` (`{len(local.get('actions_curated') or [])}` ações curadas, `{len(local.get('idle_states') or [])}` estados idle)",
        f"- **Itens de sobrevivência mapeados:** `{len(local.get('survival_items') or {})}`",
        "",
        "## 1. Regras Canônicas & Direção de Arte",
        "",
    ]
    for sec in canonical.values():
        lines.append(f"### {sec.get('titulo', '')}")
        for r in sec.get("regras") or []:
            lines.append(f"- {r}")
        lines.append("")

    if local.get("condition_vars"):
        lines.append("## 2. Variáveis de Estado dos AnimSets Locais")
        lines.append("")
        lines.append(", ".join(f"`{v}`" for v in local["condition_vars"]))
        lines.append("")

    items = local.get("survival_items") or {}
    if items:
        lines.append("## 3. Itens Reais de Sobrevivência (media/scripts)")
        lines.append("")
        lines.append("| Item | Categoria | StaticModel/World | hand_item |")
        lines.append("|---|---|---|---|")
        for item_id, meta in list(items.items())[:32]:
            model = meta.get("StaticModel") or meta.get("WorldStaticModel") or "-"
            cat = meta.get("DisplayCategory") or meta.get("ItemType") or meta.get("Type") or "-"
            lines.append(f"| `{item_id}` | {cat} | `{model}` | `{meta.get('hand_item', 'none')}` |")
        lines.append("")

    if wiki:
        lines.append("## 4. Resumos em Cache (pzwiki.net)")
        lines.append("")
        for title, txt in sorted(wiki.items()):
            lines.append(f"### {title}")
            lines.append(txt)
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def build_or_load_pz_dossier(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    refresh: bool = False,
    fetch_wiki: bool = False,
) -> Dict[str, Any]:
    """Carrega `pz_dossier_data.json` ou reconstrói com dados locais + regras canônicas + Wiki opcional."""
    eff_cache = str(cache_dir or get_pz_cache_dir()).strip()
    md_path = os.path.join(eff_cache, "PZ_DOSSIER.md")

    if not refresh and os.path.isfile(DOSSIER_DATA_PATH):
        try:
            loaded = json.loads(open(DOSSIER_DATA_PATH, "r", encoding="utf-8").read())
            if isinstance(loaded, dict) and loaded.get("canonical_rules"):
                if not os.path.isfile(md_path):
                    try:
                        _atomic_write_text(md_path, _render_dossier_markdown(loaded))
                    except OSError:
                        pass
                return loaded
        except (OSError, ValueError):
            pass

    local_rules = extract_local_pz_rules(game_dir=game_dir)
    wiki_summaries: Dict[str, str] = {}
    if fetch_wiki:
        wiki_summaries = sync_pz_wiki_summaries(cache_dir=eff_cache)
    else:
        wiki_cache_path = os.path.join(eff_cache, "pz_wiki_cache.json")
        if os.path.isfile(wiki_cache_path):
            try:
                wc = json.loads(open(wiki_cache_path, "r", encoding="utf-8").read())
                if isinstance(wc, dict):
                    wiki_summaries = {str(k): str(v) for k, v in (wc.get("summaries") or {}).items()}
            except (OSError, ValueError):
                wiki_summaries = {}

    dossier: Dict[str, Any] = {
        "version": DOSSIER_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "canonical_rules": PZ_CANONICAL_RULES,
        "local": local_rules,
        "wiki_summaries": wiki_summaries,
    }
    _atomic_write_text(DOSSIER_DATA_PATH, json.dumps(dossier, ensure_ascii=False, indent=2))
    try:
        _atomic_write_text(md_path, _render_dossier_markdown(dossier))
    except OSError:
        pass
    return dossier


def get_contextual_dossier_prompt(
    topic: str,
    max_chars: int = 900,
    dossier: Optional[Dict[str, Any]] = None,
) -> str:
    """Retorna resumo enxuto apenas com os domínios do Dossiê relevantes ao tema do vídeo."""
    data = dossier if isinstance(dossier, dict) else build_or_load_pz_dossier(refresh=False, fetch_wiki=False)
    canonical = data.get("canonical_rules") or PZ_CANONICAL_RULES
    norm_topic = _strip_accents(topic)

    scored: List[Tuple[int, str]] = []
    for key, sec in canonical.items():
        if key == "art_direction":
            continue
        kws = sec.get("keywords") or ()
        hits = sum(1 for kw in kws if kw in norm_topic)
        if hits > 0:
            scored.append((hits, key))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))

    selected_keys = [k for _, k in scored[:2]]
    if not selected_keys:
        selected_keys = ["zombies_stealth", "health_moodles"]
    if "art_direction" in canonical:
        selected_keys.append("art_direction")

    lines = ["DOSSIÊ PZ (regras canônicas para o roteiro — respeite estritamente):"]
    for key in selected_keys:
        sec = canonical.get(key) or {}
        titulo = sec.get("titulo") or key
        regras = sec.get("regras") or []
        lines.append(f"- {titulo}: " + " ".join(regras[:3]))

    text = "\n".join(lines)
    return text[:max_chars].rstrip()


def validate_pz_lore_and_logic(
    scene_obj: Dict[str, Any],
    director: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[str]]:
    """Valida e autocorrige contradições clássicas de lore/mecânica do Project Zomboid."""
    fixed = dict(director or {})
    warnings: List[str] = []

    text_norm = _strip_accents(
        f"{scene_obj.get('headline') or ''} {scene_obj.get('subheadline') or ''} {scene_obj.get('narration') or ''}"
    ).lower()
    env = str(fixed.get("environment") or "").strip().lower()
    action = str(fixed.get("character_action") or "idle_alert").strip().lower()
    hand_item = str(fixed.get("hand_item") or "none").strip().lower()
    focal = str(fixed.get("focal_object") or "none").strip().lower()
    hazard = str(fixed.get("hazard_state") or "none").strip().lower()
    props_tags = [str(t).strip().lower() for t in (fixed.get("props_tags") or [])]

    interior_envs = {
        "safehouse_kitchen",
        "safehouse_living",
        "safehouse_bedroom",
        "corridor_interior",
        "apartment_building",
        "store_supermarket",
        "hospital_clinic",
        "bunker_basement",
        "military_outpost",
    }
    wallless_envs = {"forest_woods", "vegetable_garden"}

    # 1. Gerador em ambiente fechado -> intoxicação por monóxido de carbono / fumaça
    has_generator = ("gerador" in text_norm) or ("generator" in props_tags)
    gen_on = any(k in text_norm for k in ("ligar", "ligado", "ligue", "funcionando", "ligou"))
    gen_warns = any(k in text_norm for k in ("monoxido", "intoxica", "toxico", "fumaca", "sufoc", "nunca", "nao ligue", "lado de fora", "exterior"))
    if has_generator and env in interior_envs and gen_on:
        if gen_warns and hazard == "none":
            fixed["hazard_state"] = "smoke_only"
            hazard = "smoke_only"
        elif not gen_warns:
            warnings.append("Dossiê PZ: gerador ligado em interior fechado gera intoxicação por monóxido de carbono.")

    # 2. Bandagem / sangramento coerentes
    mentions_bleed = any(k in text_norm for k in ("sangr", "bandagem", "curativo", "ferid", "corte", "machuc"))
    if action == "bandage" and mentions_bleed:
        fixed["hand_item"] = "bandage"
        hand_item = "bandage"
    elif hand_item == "bandage" and not mentions_bleed:
        fixed["hand_item"] = "none"
        hand_item = "none"

    # 3. Micro-ondas + metal/lata/fogo -> foco obrigatório no micro-ondas
    if env == "safehouse_kitchen" and ("micro-ondas" in text_norm or "microondas" in text_norm):
        if focal == "none":
            fixed["focal_object"] = "microwave"
            focal = "microwave"

    # 4. Não pular janela segurando extintor pesado
    if action == "climb_window" and hand_item == "extinguisher":
        fixed["hand_item"] = "none"
        hand_item = "none"

    # 5. Ambientes sem paredes não podem ter foco em janela/porta/eletrodoméstico
    if env in wallless_envs and focal in {"window", "door", "microwave", "fridge", "stove"}:
        fixed["focal_object"] = "campfire" if env == "forest_woods" else "crops"

    return fixed, warnings
