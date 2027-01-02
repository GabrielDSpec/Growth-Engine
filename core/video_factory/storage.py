import hashlib
import json
import os
import re
import shutil
import sqlite3
import unicodedata
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.database import PROJECT_ROOT, get_connection, init_db
from core.video_factory.style_registry import UNIVERSAL_TEMPLATE_ID, normalize_style_id

if not PROJECT_ROOT:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STORAGE_ROOT = os.path.join(PROJECT_ROOT, "media", "video_factory")
DEFAULT_RENDER_DIR = r"C:\VideoFactoryRender" if os.name == "nt" else os.path.join(PROJECT_ROOT, "media", "video_factory_render")

VALID_REF_SLOTS = ("ref1", "ref2", "ref3")
VALID_FORMATS = {"16:9", "9:16"}
VALID_VIDEO_FORMATS = {"long_16_9", "short_9_16"}
VALID_SCENE_MODES = ("realistic", "diorama_pz", "pz_cutscene")
VALID_PRIVACY_STATUSES = {"private", "unlisted", "public"}


def normalize_scene_mode(scene_mode: Optional[str]) -> str:
    clean = str(scene_mode or "realistic").strip().lower()
    if clean in VALID_SCENE_MODES:
        return clean
    return "realistic"


_PROTAGONIST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def normalize_protagonist_character_id(char_id: Optional[str]) -> str:
    clean = str(char_id or "").strip().lower()
    if not clean or clean in {"auto", "none", "padrao", "padrão"}:
        return ""
    if ".." in clean or "/" in clean or "\\" in clean or not _PROTAGONIST_ID_RE.match(clean):
        return ""
    return clean
VALID_TEMPLATES = {
    "dna_2d",
    "pz_3d_isometric",
    "kinetic_shorts",
    "doc_map_timeline",
    "data_ui_explainer",
    "collage_storytelling",
    UNIVERSAL_TEMPLATE_ID,
}


def render_root_path() -> str:
    """Pasta dos renders: `VF_RENDER_DIR` ou o padrão do sistema operacional."""
    return (os.environ.get("VF_RENDER_DIR") or "").strip().strip('"') or DEFAULT_RENDER_DIR


def pixar_root_path() -> str:
    """Raiz própria dos renders `pixar_3d`, no HD externo: nada desse estilo é gravado no C:."""
    return (os.environ.get("VF_PIXAR_RENDER_DIR") or "").strip().strip('"') or r"I:\VideoFactoryRender\fabrica-pixar"


def pixar_marker() -> str:
    """Arquivo que prova que o HD externo certo está montado."""
    return (os.environ.get("VF_PIXAR_MARKER") or "").strip().strip('"') or r"I:\AI\.estudio_hd"


def pixar_drive_ready() -> bool:
    return os.path.isfile(pixar_marker())


def render_roots() -> List[str]:
    """Todas as pastas de render cujos arquivos a Central pode servir, apagar ou regenerar."""
    return [render_root_path(), pixar_root_path()]


def normalize_video_format(video_format: Optional[str] = None, aspect_ratio: Optional[str] = None) -> str:
    raw = str(video_format or "").strip().lower()
    if raw in VALID_VIDEO_FORMATS:
        return raw
    if raw in {"9:16", "short", "shorts", "reels", "vertical"}:
        return "short_9_16"
    if raw in {"16:9", "long", "longo", "horizontal"}:
        return "long_16_9"
    ar = str(aspect_ratio or "").strip()
    if ar == "9:16":
        return "short_9_16"
    return "long_16_9"


def aspect_ratio_for_video_format(video_format: Optional[str]) -> str:
    return "9:16" if normalize_video_format(video_format) == "short_9_16" else "16:9"

ASSET_KIND_DIRS = {
    "broll": "brolls",
    "bgm": "bgm",
}

ASSET_ALLOWED_EXTENSIONS = {
    "broll": {".mp4", ".mov", ".webm", ".mkv"},
    "bgm": {".mp3", ".wav", ".ogg", ".m4a"},
}

CHANNEL_BOOL_FIELDS = {
    "ativo",
    "usar_publish_at",
    "aprovacao_manual",
    "declarar_conteudo_sintetico",
    "youtube_connected",
}

CHANNEL_INT_FIELDS = {
    "duracao_alvo_seg",
    "videos_por_dia",
}

CHANNEL_ALLOWED_FIELDS = {
    "slug",
    "nome",
    "ativo",
    "nicho",
    "publico_alvo",
    "tom_de_voz",
    "formato",
    "duracao_alvo_seg",
    "videos_por_dia",
    "horarios_postagem_json",
    "fuso_horario",
    "voz_tts",
    "velocidade_voz",
    "privacy_status",
    "usar_publish_at",
    "aprovacao_manual",
    "declarar_conteudo_sintetico",
    "dna_markdown",
    "dna_config_json",
    "oauth_client_secret_path",
    "oauth_token_path",
    "youtube_connected",
}

JOB_ALLOWED_FIELDS = {
    "tipo",
    "status",
    "progresso",
    "etapa",
    "mensagem",
    "erro",
    "caminho_mp4",
    "caminho_thumb",
    "caminho_qa",
    "roteiro_json",
    "youtube_video_id",
    "youtube_url",
    "tema",
    "titulo",
    "descricao",
    "tags",
    "publish_at",
    "checkpoint_json",
    "iniciado_em",
    "concluido_em",
}

_TABLES_ENSURED = False


def ensure_vf_tables() -> None:
    global _TABLES_ENSURED
    if not _TABLES_ENSURED:
        init_db()
        _TABLES_ENSURED = True


def get_daily_quota_limit() -> int:
    raw = os.environ.get("VF_YT_DAILY_QUOTA_LIMIT", "10000").strip()
    try:
        val = int(raw)
        return max(100, val)
    except ValueError:
        return 10000


def slugify(text: str, fallback: str = "canal") -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:64].strip("-") or fallback


def _validate_slug(slug: str) -> str:
    clean = slugify(slug, fallback="")
    if not clean or "/" in slug or "\\" in slug or ".." in slug:
        raise ValueError("Slug de canal inválido.")
    return clean


def generate_unique_slug(nome: str, requested_slug: Optional[str] = None, exclude_id: Optional[int] = None) -> str:
    ensure_vf_tables()
    base = slugify(requested_slug or nome)
    conn = get_connection()
    try:
        candidate = base
        counter = 2
        while True:
            if exclude_id is not None:
                row = conn.execute(
                    "SELECT id FROM vf_channels WHERE slug = ? AND id <> ?",
                    (candidate, exclude_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT id FROM vf_channels WHERE slug = ?",
                    (candidate,),
                ).fetchone()
            if not row:
                return candidate
            candidate = f"{base[:56]}-{counter}"
            counter += 1
    finally:
        conn.close()


def ensure_channel_dir(slug: str) -> str:
    safe_slug = _validate_slug(slug)
    root_real = os.path.realpath(STORAGE_ROOT)
    os.makedirs(root_real, exist_ok=True)
    path = os.path.realpath(os.path.join(root_real, safe_slug))
    if os.path.commonpath([path, root_real]) != root_real:
        raise ValueError("Caminho de canal fora do diretório permitido.")
    os.makedirs(path, exist_ok=True)
    return path


def ensure_channel_asset_dirs(slug: str) -> Dict[str, str]:
    base_dir = ensure_channel_dir(slug)
    brolls_dir = os.path.join(base_dir, "brolls")
    bgm_dir = os.path.join(base_dir, "bgm")
    os.makedirs(brolls_dir, exist_ok=True)
    os.makedirs(bgm_dir, exist_ok=True)
    return {"broll": brolls_dir, "bgm": bgm_dir}


def get_channel_files(slug: str) -> Dict[str, str]:
    path = ensure_channel_dir(slug)
    asset_dirs = ensure_channel_asset_dirs(slug)
    voice_dir = os.path.join(path, "voice")
    os.makedirs(voice_dir, exist_ok=True)
    return {
        "dir": path,
        "brolls_dir": asset_dirs["broll"],
        "bgm_dir": asset_dirs["bgm"],
        "voice_dir": voice_dir,
        "voice_profile": os.path.join(voice_dir, "voice_profile.json"),
        "voice_ref": os.path.join(voice_dir, "voice_ref.wav"),
        "voice_preview": os.path.join(voice_dir, "voice_preview.wav"),
        "social_accounts": os.path.join(path, "social_accounts.json"),
        "ref1": os.path.join(path, "ref1.mp4"),
        "ref2": os.path.join(path, "ref2.mp4"),
        "ref3": os.path.join(path, "ref3.mp4"),
        "dna_md": os.path.join(path, "DNA_ANIMACAO.md"),
        "dna_json": os.path.join(path, "dna_config.json"),
        "client_secret": os.path.join(path, "client_secret.json"),
        "youtube_token": os.path.join(path, "youtube_token.json"),
    }


def sanitize_asset_filename(filename: str, kind: str) -> str:
    kind_key = str(kind or "").strip().lower()
    if kind_key not in ASSET_KIND_DIRS:
        raise ValueError("Tipo de asset inválido. Use 'broll' ou 'bgm'.")
    raw = str(filename or "").strip()
    if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
        raise ValueError("Nome de arquivo inválido ou inseguro.")
    base_name = os.path.basename(raw)
    if base_name != raw:
        raise ValueError("Nome de arquivo não pode conter separadores de diretório.")
    stem, ext = os.path.splitext(base_name)
    ext_lower = ext.lower()
    allowed = ASSET_ALLOWED_EXTENSIONS[kind_key]
    if ext_lower not in allowed:
        raise ValueError(
            f"Extensão '{ext_lower or '(sem extensão)'}' não suportada para {kind_key}. "
            f"Permitidas: {', '.join(sorted(allowed))}."
        )
    safe_stem = slugify(stem, fallback=kind_key)
    return f"{safe_stem}{ext_lower}"


def resolve_safe_asset_path(slug: str, kind: str, filename: str, allow_raw_existing: bool = False) -> str:
    kind_key = str(kind or "").strip().lower()
    if kind_key not in ASSET_KIND_DIRS:
        raise ValueError("Tipo de asset inválido. Use 'broll' ou 'bgm'.")
    raw = str(filename or "").strip()
    if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw or os.path.basename(raw) != raw:
        raise ValueError("Caminho de arquivo inválido (path traversal bloqueado).")

    asset_dirs = ensure_channel_asset_dirs(slug)
    base_real = os.path.realpath(asset_dirs[kind_key])
    target_name = raw if allow_raw_existing else sanitize_asset_filename(raw, kind_key)
    target_real = os.path.realpath(os.path.join(base_real, target_name))
    if os.path.commonpath([target_real, base_real]) != base_real or target_real == base_real:
        raise ValueError("Acesso fora da pasta de assets do canal bloqueado.")
    return target_real


def list_channel_assets(slug: str) -> Dict[str, List[Dict[str, Any]]]:
    asset_dirs = ensure_channel_asset_dirs(slug)
    result: Dict[str, List[Dict[str, Any]]] = {"brolls": [], "bgm": []}
    for kind, out_key in (("broll", "brolls"), ("bgm", "bgm")):
        folder = asset_dirs[kind]
        allowed = ASSET_ALLOWED_EXTENSIONS[kind]
        items: List[Dict[str, Any]] = []
        if os.path.isdir(folder):
            for entry in sorted(os.listdir(folder)):
                full_path = os.path.join(folder, entry)
                if not os.path.isfile(full_path):
                    continue
                ext = os.path.splitext(entry)[1].lower()
                if ext not in allowed:
                    continue
                size = os.path.getsize(full_path)
                if size <= 0:
                    continue
                stem = os.path.splitext(entry)[0]
                items.append(
                    {
                        "filename": entry,
                        "tag": slugify(stem, fallback=kind),
                        "kind": kind,
                        "size_bytes": size,
                        "path": full_path,
                    }
                )
        result[out_key] = items
    return result


def delete_channel_asset(slug: str, kind: str, filename: str) -> bool:
    target = resolve_safe_asset_path(slug, kind, filename, allow_raw_existing=True)
    if not os.path.isfile(target):
        return False
    os.remove(target)
    return True


def get_channel_refs_status(slug: str) -> Dict[str, Dict[str, Any]]:
    files = get_channel_files(slug)
    status: Dict[str, Dict[str, Any]] = {}
    for slot in VALID_REF_SLOTS:
        path = files[slot]
        exists = os.path.isfile(path) and os.path.getsize(path) > 0
        status[slot] = {
            "exists": exists,
            "path": path if exists else "",
            "size_bytes": os.path.getsize(path) if exists else 0,
            "filename": f"{slot}.mp4",
        }
    return status


def write_channel_dna_files(
    slug: str,
    dna_markdown: Optional[str] = None,
    dna_config: Any = None,
) -> Dict[str, str]:
    files = get_channel_files(slug)
    written: Dict[str, str] = {}
    if dna_markdown is not None:
        with open(files["dna_md"], "w", encoding="utf-8") as handle:
            handle.write(str(dna_markdown))
        written["dna_md"] = files["dna_md"]
    if dna_config is not None:
        if isinstance(dna_config, str):
            raw = dna_config.strip() or "{}"
            parsed = json.loads(raw)
        else:
            parsed = dna_config
        with open(files["dna_json"], "w", encoding="utf-8") as handle:
            json.dump(parsed, handle, ensure_ascii=False, indent=2)
        written["dna_json"] = files["dna_json"]
    return written


def _normalize_horarios_json(value: Any) -> str:
    if value is None:
        return '["11:00", "18:00"]'
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return "[]"
        if text.startswith("["):
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                raise ValueError("horarios_postagem_json deve ser uma lista JSON.")
            items = [str(item).strip() for item in parsed if str(item).strip()]
            return json.dumps(items, ensure_ascii=False)
        items = [part.strip() for part in text.split(",") if part.strip()]
        return json.dumps(items, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        items = [str(item).strip() for item in value if str(item).strip()]
        return json.dumps(items, ensure_ascii=False)
    raise ValueError("Formato inválido para horários de postagem.")


def _normalize_json_text(value: Any, default: str = "{}") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        text = value.strip() or default
        parsed = json.loads(text)
        return json.dumps(parsed, ensure_ascii=False, indent=2)
    return json.dumps(value, ensure_ascii=False, indent=2)


def _normalize_bool_int(value: Any) -> int:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return 1 if int(value) != 0 else 0
    text = str(value or "").strip().lower()
    return 1 if text in {"1", "true", "sim", "yes", "on"} else 0


def _merge_dna_config_keys(existing_json: str, updates: Dict[str, Any]) -> str:
    try:
        parsed = json.loads(existing_json or "{}")
        if not isinstance(parsed, dict):
            parsed = {}
    except (TypeError, ValueError):
        parsed = {}
    for k, v in updates.items():
        if v is None:
            continue
        parsed[k] = v
    return json.dumps(parsed, ensure_ascii=False, indent=2)


def _merge_default_template_into_dna_config(existing_json: str, default_template: str) -> str:
    tpl = str(default_template or "dna_2d").strip().lower()
    if tpl not in VALID_TEMPLATES:
        raise ValueError(
            f"Template padrão inválido: '{tpl}'. Opções: {', '.join(sorted(VALID_TEMPLATES))}."
        )
    return _merge_dna_config_keys(existing_json, {"default_template": tpl})


def _sanitize_channel_payload(data: Dict[str, Any], is_create: bool = False) -> Dict[str, Any]:
    raw = dict(data)
    if "horarios_postagem" in raw and "horarios_postagem_json" not in raw:
        raw["horarios_postagem_json"] = raw.pop("horarios_postagem")
    if "dna_config" in raw and "dna_config_json" not in raw:
        raw["dna_config_json"] = raw.pop("dna_config")

    cleaned: Dict[str, Any] = {}
    for key, value in raw.items():
        if key not in CHANNEL_ALLOWED_FIELDS:
            continue
        if key == "nome":
            nome = str(value or "").strip()
            if not nome:
                raise ValueError("O nome do canal é obrigatório.")
            cleaned[key] = nome
        elif key == "slug":
            if value is not None and str(value).strip():
                cleaned[key] = _validate_slug(str(value).strip())
        elif key in CHANNEL_BOOL_FIELDS:
            cleaned[key] = _normalize_bool_int(value)
        elif key in CHANNEL_INT_FIELDS:
            try:
                number = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Campo '{key}' deve ser um número inteiro.") from exc
            if key == "duracao_alvo_seg" and number < 5:
                raise ValueError("A duração alvo deve ser de pelo menos 5 segundos.")
            if key == "videos_por_dia" and number < 1:
                raise ValueError("Vídeos por dia deve ser pelo menos 1.")
            cleaned[key] = number
        elif key == "formato":
            fmt = str(value or "16:9").strip()
            if fmt not in VALID_FORMATS:
                raise ValueError("Formato inválido. Use '16:9' ou '9:16'.")
            cleaned[key] = fmt
        elif key == "privacy_status":
            privacy = str(value or "private").strip().lower()
            if privacy not in VALID_PRIVACY_STATUSES:
                raise ValueError("Privacidade inválida. Use 'private', 'unlisted' ou 'public'.")
            cleaned[key] = privacy
        elif key == "horarios_postagem_json":
            cleaned[key] = _normalize_horarios_json(value)
        elif key == "dna_config_json":
            cleaned[key] = _normalize_json_text(value, default="{}")
        else:
            cleaned[key] = "" if value is None else str(value)

    if is_create:
        defaults = {
            "ativo": 1,
            "nicho": "",
            "publico_alvo": "",
            "tom_de_voz": "",
            "formato": "16:9",
            "duracao_alvo_seg": 30,
            "videos_por_dia": 1,
            "horarios_postagem_json": '["11:00", "18:00"]',
            "fuso_horario": "America/Sao_Paulo",
            "voz_tts": "pt-BR-AntonioNeural",
            "velocidade_voz": "+8%",
            "privacy_status": "private",
            "usar_publish_at": 0,
            "aprovacao_manual": 1,
            "declarar_conteudo_sintetico": 0,
            "dna_markdown": "",
            "dna_config_json": "{}",
            "oauth_client_secret_path": "",
            "oauth_token_path": "",
            "youtube_connected": 0,
        }
        for key, default_val in defaults.items():
            cleaned.setdefault(key, default_val)

    return cleaned


def enrich_channel(row: Dict[str, Any]) -> Dict[str, Any]:
    channel = dict(row)
    try:
        horarios = json.loads(channel.get("horarios_postagem_json") or "[]")
        if not isinstance(horarios, list):
            horarios = []
    except (TypeError, ValueError):
        horarios = []
    try:
        dna_config = json.loads(channel.get("dna_config_json") or "{}")
        if not isinstance(dna_config, dict):
            dna_config = {}
    except (TypeError, ValueError):
        dna_config = {}

    slug = channel.get("slug") or ""
    files = get_channel_files(slug) if slug else {}
    refs = get_channel_refs_status(slug) if slug else {}
    assets = list_channel_assets(slug) if slug else {"brolls": [], "bgm": []}

    secret_path = channel.get("oauth_client_secret_path") or files.get("client_secret", "")
    token_path = channel.get("oauth_token_path") or files.get("youtube_token", "")
    has_client_secret = bool(secret_path and os.path.isfile(secret_path) and os.path.getsize(secret_path) > 0)
    has_youtube_token = bool(token_path and os.path.isfile(token_path) and os.path.getsize(token_path) > 0)

    default_tpl = str(dna_config.get("default_template") or "dna_2d").strip().lower()
    if default_tpl not in VALID_TEMPLATES:
        default_tpl = "dna_2d"

    quota_today = get_quota_usage(int(channel["id"])) if channel.get("id") is not None else {
        "data": datetime.now().strftime("%Y-%m-%d"),
        "unidades_usadas": 0,
        "unidades_limite": get_daily_quota_limit(),
    }

    social_raw: Dict[str, Any] = {}
    social_path = files.get("social_accounts", "")
    if social_path and os.path.isfile(social_path):
        try:
            with open(social_path, "r", encoding="utf-8", errors="replace") as handle:
                loaded = json.load(handle)
                if isinstance(loaded, dict):
                    social_raw = loaded
        except (OSError, ValueError):
            social_raw = {}

    ig_cfg = social_raw.get("instagram") if isinstance(social_raw.get("instagram"), dict) else {}
    fb_cfg = social_raw.get("facebook") if isinstance(social_raw.get("facebook"), dict) else {}
    tt_cfg = social_raw.get("tiktok") if isinstance(social_raw.get("tiktok"), dict) else {}
    kw_cfg = social_raw.get("kwai") if isinstance(social_raw.get("kwai"), dict) else {}

    social_summary = {
        "youtube": bool(has_youtube_token or channel.get("youtube_connected")),
        "instagram": bool(ig_cfg.get("enabled") and ig_cfg.get("ig_user_id") and ig_cfg.get("access_token")),
        "facebook": bool(fb_cfg.get("enabled") and fb_cfg.get("page_id") and fb_cfg.get("access_token")),
        "tiktok": bool(tt_cfg.get("enabled") and tt_cfg.get("access_token")),
        "kwai": bool(kw_cfg.get("enabled")),
    }

    voice_raw: Dict[str, Any] = {}
    voice_profile_path = files.get("voice_profile", "")
    if voice_profile_path and os.path.isfile(voice_profile_path):
        try:
            with open(voice_profile_path, "r", encoding="utf-8", errors="replace") as handle:
                loaded_v = json.load(handle)
                if isinstance(loaded_v, dict):
                    voice_raw = loaded_v
        except (OSError, ValueError):
            voice_raw = {}

    voice_ref_path = files.get("voice_ref", "")
    has_voice_ref = bool(voice_ref_path and os.path.isfile(voice_ref_path) and os.path.getsize(voice_ref_path) > 0)
    saved_voice_id = str(voice_raw.get("voice_id") or "").strip()
    if saved_voice_id and not has_voice_ref:
        lib_ref = os.path.join(STORAGE_ROOT, "voices", saved_voice_id, "ref.wav")
        has_voice_ref = bool(os.path.isfile(lib_ref) and os.path.getsize(lib_ref) > 0)
    voice_summary = {
        "voice_id": saved_voice_id,
        "provider": str(voice_raw.get("provider") or "edge_tts").strip().lower(),
        "has_voice_ref": has_voice_ref,
        "fallback_to_edge": bool(voice_raw.get("fallback_to_edge", True)),
    }

    channel["horarios_postagem"] = horarios
    channel["dna_config"] = dna_config
    channel["default_template"] = default_tpl
    channel["visual_preset"] = str(dna_config.get("visual_preset") or "").strip().lower()
    channel["style_id"] = str(dna_config.get("style_id") or "").strip().lower()
    channel["scene_mode"] = normalize_scene_mode(dna_config.get("scene_mode"))
    channel["protagonist_character_id"] = normalize_protagonist_character_id(dna_config.get("protagonist_character_id"))
    channel["refs"] = refs
    channel["refs_count"] = sum(1 for item in refs.values() if item.get("exists"))
    channel["assets"] = assets
    channel["brolls_count"] = len(assets["brolls"])
    channel["bgm_count"] = len(assets["bgm"])
    channel["has_client_secret"] = has_client_secret
    channel["has_youtube_token"] = has_youtube_token
    channel["channel_dir"] = files.get("dir", "")
    channel["quota_today"] = quota_today
    channel["social_summary"] = social_summary
    channel["voice_summary"] = voice_summary
    return channel


# --- CRUD vf_channels ---


def create_channel(nome: str, slug: Optional[str] = None, **kwargs: Any) -> int:
    ensure_vf_tables()
    default_template = kwargs.pop("default_template", None)
    visual_preset = kwargs.pop("visual_preset", None)
    style_id = normalize_style_id(kwargs.pop("style_id", None))
    scene_mode = kwargs.pop("scene_mode", None)
    protagonist_character_id = kwargs.pop("protagonist_character_id", None)
    payload = _sanitize_channel_payload({"nome": nome, **kwargs}, is_create=True)
    if default_template:
        payload["dna_config_json"] = _merge_default_template_into_dna_config(
            payload.get("dna_config_json", "{}"), str(default_template)
        )
    if visual_preset is not None and str(visual_preset).strip():
        payload["dna_config_json"] = _merge_dna_config_keys(
            payload.get("dna_config_json", "{}"), {"visual_preset": str(visual_preset).strip().lower()}
        )
    if style_id:
        payload["dna_config_json"] = _merge_dna_config_keys(payload.get("dna_config_json", "{}"), {"style_id": style_id})
    if scene_mode is not None and str(scene_mode).strip():
        payload["dna_config_json"] = _merge_dna_config_keys(
            payload.get("dna_config_json", "{}"),
            {"scene_mode": normalize_scene_mode(scene_mode)},
        )
    if protagonist_character_id is not None:
        payload["dna_config_json"] = _merge_dna_config_keys(
            payload.get("dna_config_json", "{}"),
            {"protagonist_character_id": normalize_protagonist_character_id(protagonist_character_id)},
        )
    final_slug = generate_unique_slug(payload["nome"], requested_slug=slug or kwargs.get("slug"))
    payload["slug"] = final_slug

    columns = list(payload.keys())
    placeholders = ", ".join(["?"] * len(columns))
    sql = f"INSERT INTO vf_channels ({', '.join(columns)}) VALUES ({placeholders})"

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql, tuple(payload[col] for col in columns))
        channel_id = int(cursor.lastrowid)
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Não foi possível criar o canal (slug duplicado ou dados inválidos): {exc}") from exc
    finally:
        conn.close()

    ensure_channel_asset_dirs(final_slug)
    if payload.get("dna_markdown") or (payload.get("dna_config_json") and payload["dna_config_json"] != "{}"):
        write_channel_dna_files(
            final_slug,
            dna_markdown=payload.get("dna_markdown") if payload.get("dna_markdown") else None,
            dna_config=payload.get("dna_config_json") if payload.get("dna_config_json") != "{}" else None,
        )
    return channel_id


def list_channels(enriched: bool = False) -> List[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM vf_channels ORDER BY criado_em DESC, id DESC").fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()
    return [enrich_channel(item) for item in items] if enriched else items


def get_channel(channel_id: int, enriched: bool = False) -> Optional[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM vf_channels WHERE id = ?", (int(channel_id),)).fetchone()
        item = dict(row) if row else None
    finally:
        conn.close()
    if item is None:
        return None
    return enrich_channel(item) if enriched else item


def get_channel_by_slug(slug: str, enriched: bool = False) -> Optional[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM vf_channels WHERE slug = ?", (slug,)).fetchone()
        item = dict(row) if row else None
    finally:
        conn.close()
    if item is None:
        return None
    return enrich_channel(item) if enriched else item


def update_channel(channel_id: int, **data: Any) -> Optional[Dict[str, Any]]:
    ensure_vf_tables()
    existing = get_channel(channel_id)
    if not existing:
        raise LookupError("Canal não encontrado.")

    default_template = data.pop("default_template", None)
    visual_preset = data.pop("visual_preset", None)
    style_id = data.pop("style_id", None)
    scene_mode = data.pop("scene_mode", None)
    protagonist_character_id = data.pop("protagonist_character_id", None)
    cleaned = _sanitize_channel_payload(data, is_create=False)
    if default_template is not None:
        base_cfg = cleaned.get("dna_config_json", existing.get("dna_config_json") or "{}")
        cleaned["dna_config_json"] = _merge_default_template_into_dna_config(base_cfg, str(default_template))
    if visual_preset is not None:
        base_cfg = cleaned.get("dna_config_json", existing.get("dna_config_json") or "{}")
        cleaned["dna_config_json"] = _merge_dna_config_keys(
            base_cfg, {"visual_preset": str(visual_preset).strip().lower()}
        )
    if style_id is not None:
        base_cfg = cleaned.get("dna_config_json", existing.get("dna_config_json") or "{}")
        cleaned["dna_config_json"] = _merge_dna_config_keys(base_cfg, {"style_id": normalize_style_id(style_id)})
    if scene_mode is not None:
        base_cfg = cleaned.get("dna_config_json", existing.get("dna_config_json") or "{}")
        cleaned["dna_config_json"] = _merge_dna_config_keys(
            base_cfg, {"scene_mode": normalize_scene_mode(scene_mode)}
        )
    if protagonist_character_id is not None:
        base_cfg = cleaned.get("dna_config_json", existing.get("dna_config_json") or "{}")
        cleaned["dna_config_json"] = _merge_dna_config_keys(
            base_cfg, {"protagonist_character_id": normalize_protagonist_character_id(protagonist_character_id)}
        )

    if "slug" in cleaned and cleaned["slug"] != existing["slug"]:
        cleaned["slug"] = generate_unique_slug(
            cleaned.get("nome") or existing["nome"],
            requested_slug=cleaned["slug"],
            exclude_id=channel_id,
        )

    if cleaned:
        fields = ", ".join(f"{col} = ?" for col in cleaned.keys())
        query = f"UPDATE vf_channels SET {fields}, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?"
        conn = get_connection()
        try:
            conn.execute(query, (*cleaned.values(), int(channel_id)))
            conn.commit()
        finally:
            conn.close()

    updated = get_channel(channel_id)
    if updated:
        slug = updated["slug"]
        ensure_channel_asset_dirs(slug)
        if "dna_markdown" in cleaned or "dna_config_json" in cleaned:
            write_channel_dna_files(
                slug,
                dna_markdown=cleaned.get("dna_markdown") if "dna_markdown" in cleaned else None,
                dna_config=cleaned.get("dna_config_json") if "dna_config_json" in cleaned else None,
            )
    return updated


def delete_channel(channel_id: int, remove_files: bool = False) -> bool:
    ensure_vf_tables()
    existing = get_channel(channel_id)
    if not existing:
        return False

    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM vf_channels WHERE id = ?", (int(channel_id),))
        conn.commit()
        deleted = cursor.rowcount > 0
    finally:
        conn.close()

    if deleted and remove_files and existing.get("slug"):
        root_real = os.path.realpath(STORAGE_ROOT)
        target = os.path.realpath(os.path.join(root_real, existing["slug"]))
        if os.path.isdir(target) and os.path.commonpath([target, root_real]) == root_real and target != root_real:
            shutil.rmtree(target, ignore_errors=True)
    return deleted


# --- CRUD vf_topics_history ---


def hash_topic(tema: str) -> str:
    normalized = re.sub(r"\s+", " ", str(tema or "").strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def add_topic_history(channel_id: int, tema: str, hash_tema: Optional[str] = None) -> int:
    ensure_vf_tables()
    tema_clean = str(tema or "").strip()
    if not tema_clean:
        raise ValueError("Tema não pode ser vazio.")
    digest = hash_tema or hash_topic(tema_clean)
    conn = get_connection()
    try:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO vf_topics_history (channel_id, tema, hash_tema) VALUES (?, ?, ?)",
            (int(channel_id), tema_clean, digest),
        )
        conn.commit()
        return int(cursor.lastrowid or 0)
    finally:
        conn.close()


def list_topic_history(channel_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM vf_topics_history WHERE channel_id = ? ORDER BY usado_em DESC, id DESC LIMIT ?",
            (int(channel_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def has_topic_been_used(channel_id: int, tema: str) -> bool:
    ensure_vf_tables()
    digest = hash_topic(tema)
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT 1 FROM vf_topics_history WHERE channel_id = ? AND hash_tema = ? LIMIT 1",
            (int(channel_id), digest),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


# --- CRUD vf_video_jobs ---


def _sanitize_job_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    cleaned: Dict[str, Any] = {}
    for key, value in data.items():
        if key not in JOB_ALLOWED_FIELDS:
            continue
        if key == "progresso" and value is not None:
            cleaned[key] = max(0.0, min(100.0, float(value)))
        elif key in {"tags", "roteiro_json", "checkpoint_json"} and value is not None:
            if isinstance(value, str):
                cleaned[key] = value
            else:
                cleaned[key] = json.dumps(value, ensure_ascii=False)
        else:
            cleaned[key] = value
    return cleaned


def create_video_job(job_id: str, channel_id: int, tipo: str = "dna", **kwargs: Any) -> str:
    ensure_vf_tables()
    payload = _sanitize_job_payload(kwargs)
    payload["job_id"] = str(job_id)
    payload["channel_id"] = int(channel_id)
    payload["tipo"] = str(tipo or "dna")
    payload.setdefault("status", "queued")
    payload.setdefault("progresso", 0.0)
    payload.setdefault("etapa", "na_fila")
    payload.setdefault("mensagem", "")
    payload.setdefault("tema", "")
    payload.setdefault("tags", "[]")
    payload.setdefault("checkpoint_json", "{}")

    columns = list(payload.keys())
    placeholders = ", ".join(["?"] * len(columns))
    conn = get_connection()
    try:
        conn.execute(
            f"INSERT INTO vf_video_jobs ({', '.join(columns)}) VALUES ({placeholders})",
            tuple(payload[col] for col in columns),
        )
        conn.commit()
    finally:
        conn.close()
    return str(job_id)


def get_video_job(job_id: str) -> Optional[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT j.*, c.nome AS channel_nome, c.slug AS channel_slug
            FROM vf_video_jobs j
            LEFT JOIN vf_channels c ON c.id = j.channel_id
            WHERE j.job_id = ?
            """,
            (str(job_id),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_video_jobs(channel_id: Optional[int] = None, limit: int = 100) -> List[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        if channel_id is not None:
            rows = conn.execute(
                """
                SELECT j.*, c.nome AS channel_nome, c.slug AS channel_slug
                FROM vf_video_jobs j
                LEFT JOIN vf_channels c ON c.id = j.channel_id
                WHERE j.channel_id = ?
                ORDER BY j.criado_em DESC, j.atualizado_em DESC
                LIMIT ?
                """,
                (int(channel_id), int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT j.*, c.nome AS channel_nome, c.slug AS channel_slug
                FROM vf_video_jobs j
                LEFT JOIN vf_channels c ON c.id = j.channel_id
                ORDER BY j.criado_em DESC, j.atualizado_em DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_video_job(job_id: str, **data: Any) -> None:
    ensure_vf_tables()
    cleaned = _sanitize_job_payload(data)
    if not cleaned:
        return
    fields = ", ".join(f"{col} = ?" for col in cleaned.keys())
    query = f"UPDATE vf_video_jobs SET {fields}, atualizado_em = CURRENT_TIMESTAMP WHERE job_id = ?"
    conn = get_connection()
    try:
        conn.execute(query, (*cleaned.values(), str(job_id)))
        conn.commit()
    finally:
        conn.close()


def read_job_meta(job: Dict[str, Any]) -> Dict[str, Any]:
    try:
        checkpoint = json.loads(job.get("checkpoint_json") or "{}")
        if not isinstance(checkpoint, dict):
            checkpoint = {}
    except (TypeError, ValueError):
        checkpoint = {}

    meta_path = checkpoint.get("job_meta_path")
    if not meta_path and job.get("caminho_mp4"):
        candidate = os.path.join(os.path.dirname(job["caminho_mp4"]), "job_meta.json")
        if os.path.isfile(candidate):
            meta_path = candidate
    if meta_path and os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8", errors="replace") as handle:
                loaded = json.load(handle)
                if isinstance(loaded, dict):
                    return loaded
        except (OSError, ValueError):
            pass
    return {}


def write_job_meta(job: Dict[str, Any], updates: Dict[str, Any]) -> Optional[str]:
    try:
        checkpoint = json.loads(job.get("checkpoint_json") or "{}")
        if not isinstance(checkpoint, dict):
            checkpoint = {}
    except (TypeError, ValueError):
        checkpoint = {}

    meta_path = checkpoint.get("job_meta_path")
    if not meta_path:
        job_dir = checkpoint.get("job_dir") or (
            os.path.dirname(job["caminho_mp4"]) if job.get("caminho_mp4") else ""
        )
        if job_dir and os.path.isdir(job_dir):
            meta_path = os.path.join(job_dir, "job_meta.json")
    if not meta_path:
        return None

    current = read_job_meta(job)
    current.update(updates)
    os.makedirs(os.path.dirname(meta_path), exist_ok=True)
    with open(meta_path, "w", encoding="utf-8") as handle:
        json.dump(current, handle, ensure_ascii=False, indent=2)
    return meta_path


def enrich_video_job(job: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(job)
    try:
        checkpoint = json.loads(item.get("checkpoint_json") or "{}")
        if not isinstance(checkpoint, dict):
            checkpoint = {}
    except (TypeError, ValueError):
        checkpoint = {}

    try:
        roteiro = json.loads(item.get("roteiro_json") or "null") if item.get("roteiro_json") else None
    except (TypeError, ValueError):
        roteiro = None

    try:
        tags = json.loads(item.get("tags") or "[]")
        if not isinstance(tags, list):
            tags = []
    except (TypeError, ValueError):
        tags = []

    job_meta = read_job_meta(item)

    mp4_path = item.get("caminho_mp4") or job_meta.get("output_path") or ""
    has_video = bool(mp4_path and os.path.isfile(mp4_path) and os.path.getsize(mp4_path) > 0)

    thumb_path = job_meta.get("thumbnail_path") or item.get("caminho_thumb") or ""
    if (not thumb_path or not os.path.isfile(thumb_path)) and mp4_path:
        candidate_thumb = os.path.join(os.path.dirname(mp4_path), "thumbnail.jpg")
        if os.path.isfile(candidate_thumb) and os.path.getsize(candidate_thumb) > 0:
            thumb_path = candidate_thumb
    has_thumbnail = bool(thumb_path and os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0)

    raw_previews = job_meta.get("previews") or checkpoint.get("previews") or []
    valid_previews = [
        p for p in raw_previews if isinstance(p, str) and os.path.isfile(p) and os.path.getsize(p) > 0
    ]
    job_id = item.get("job_id") or ""

    yt_title = str(job_meta.get("yt_title") or item.get("titulo") or item.get("tema") or "").strip()
    yt_description = str(job_meta.get("yt_description") or item.get("descricao") or "").strip()
    yt_tags = job_meta.get("yt_tags") if isinstance(job_meta.get("yt_tags"), list) else tags
    publish_at = job_meta.get("publish_at") or item.get("publish_at") or ""

    aspect_ratio = str(job_meta.get("aspect_ratio") or checkpoint.get("aspect_ratio") or "").strip()
    video_format = normalize_video_format(
        job_meta.get("video_format") or checkpoint.get("video_format"),
        aspect_ratio=aspect_ratio,
    )
    if not aspect_ratio:
        aspect_ratio = aspect_ratio_for_video_format(video_format)

    cover_vertical_path = str(job_meta.get("cover_vertical_path") or checkpoint.get("cover_vertical_path") or "")
    if (not cover_vertical_path or not os.path.isfile(cover_vertical_path)) and mp4_path:
        candidate_cover = os.path.join(os.path.dirname(mp4_path), "cover_vertical.jpg")
        if os.path.isfile(candidate_cover) and os.path.getsize(candidate_cover) > 0:
            cover_vertical_path = candidate_cover
    has_cover_vertical = bool(
        cover_vertical_path and os.path.isfile(cover_vertical_path) and os.path.getsize(cover_vertical_path) > 0
    )

    raw_targets = job_meta.get("publish_targets") or checkpoint.get("publish_targets")
    if isinstance(raw_targets, list) and raw_targets:
        publish_targets = [str(t).strip().lower() for t in raw_targets if str(t).strip()]
    else:
        publish_targets = ["youtube"]

    publish_results = job_meta.get("publish_results") if isinstance(job_meta.get("publish_results"), dict) else {}

    item["checkpoint"] = checkpoint
    item["job_meta"] = job_meta
    item["roteiro"] = roteiro
    item["tags_list"] = yt_tags
    item["yt_title"] = yt_title
    item["yt_description"] = yt_description
    item["yt_tags"] = yt_tags
    item["ig_caption"] = str(job_meta.get("ig_caption") or yt_description or "").strip()
    item["fb_caption"] = str(job_meta.get("fb_caption") or yt_description or "").strip()
    item["tiktok_caption"] = str(job_meta.get("tiktok_caption") or yt_description or "").strip()
    item["kwai_caption"] = str(job_meta.get("kwai_caption") or yt_description or "").strip()
    item["publish_at"] = publish_at
    item["video_format"] = video_format
    item["aspect_ratio"] = aspect_ratio
    item["publish_targets"] = publish_targets
    item["publish_results"] = publish_results
    item["template_type"] = job_meta.get("template_type") or checkpoint.get("template_type") or item.get("tipo") or ""
    item["composition_id"] = job_meta.get("composition_id") or checkpoint.get("composition_id") or ""
    item["has_video"] = has_video
    item["video_url"] = f"/api/video-factory/media/{job_id}/video" if has_video else ""
    item["thumbnail_path"] = thumb_path if has_thumbnail else ""
    item["has_thumbnail"] = has_thumbnail
    item["thumbnail_url"] = f"/api/video-factory/media/{job_id}/thumbnail" if has_thumbnail else ""
    item["cover_vertical_path"] = cover_vertical_path if has_cover_vertical else ""
    item["has_cover_vertical"] = has_cover_vertical
    item["cover_vertical_url"] = f"/api/video-factory/media/{job_id}/cover-vertical" if has_cover_vertical else ""
    item["preview_paths"] = valid_previews
    item["preview_urls"] = [
        f"/api/video-factory/media/{job_id}/preview/{idx}" for idx in range(len(valid_previews))
    ]
    item["duration_sec"] = job_meta.get("duration_sec") or checkpoint.get("duration_sec")
    item["gl_renderer"] = job_meta.get("gl_renderer") or checkpoint.get("gl_renderer") or ""
    item["bgm_used"] = job_meta.get("bgm_used") or checkpoint.get("bgm_used") or ""
    item["visual_preset"] = job_meta.get("visual_preset") or checkpoint.get("visual_preset") or ""
    item["style_id"] = job_meta.get("style_id") or checkpoint.get("style_id") or ""
    item["voice_provider_used"] = job_meta.get("voice_provider_used") or checkpoint.get("voice_provider_used") or ""
    item["sfx_events_count"] = int(job_meta.get("sfx_events_count") or checkpoint.get("sfx_events_count") or 0)
    item["reject_reason"] = job_meta.get("reject_reason") or checkpoint.get("reject_reason") or ""
    item["pause_after_script"] = bool(job_meta.get("pause_after_script", checkpoint.get("pause_after_script", False)))
    item["anti_hallucination"] = bool(job_meta.get("anti_hallucination", checkpoint.get("anti_hallucination", True)))

    job_dir = checkpoint.get("job_dir") or (os.path.dirname(mp4_path) if mp4_path else "")
    if roteiro is None and job_dir:
        cand_script = os.path.join(job_dir, "script.json")
        if os.path.isfile(cand_script) and os.path.getsize(cand_script) > 0:
            try:
                with open(cand_script, "r", encoding="utf-8", errors="replace") as handle:
                    loaded_sc = json.load(handle)
                if isinstance(loaded_sc, dict):
                    roteiro = loaded_sc
            except (OSError, ValueError):
                pass

    scene_mode = normalize_scene_mode(job_meta.get("scene_mode") or checkpoint.get("scene_mode"))
    protagonist_character_id = normalize_protagonist_character_id(
        job_meta.get("protagonist_character_id") if "protagonist_character_id" in job_meta else checkpoint.get("protagonist_character_id")
    )
    render_engine = str(job_meta.get("render_engine") or checkpoint.get("render_engine") or "auto").strip().lower()
    voice_id = str(job_meta.get("voice_id") or checkpoint.get("voice_id") or "").strip()

    item["roteiro"] = roteiro
    item["script"] = roteiro
    item["topic"] = str(job_meta.get("tema") or item.get("tema") or yt_title or "").strip()
    item["format"] = video_format
    item["template"] = item["template_type"]
    item["platforms"] = publish_targets
    item["scene_mode"] = scene_mode
    item["protagonist_character_id"] = protagonist_character_id
    item["render_engine"] = render_engine
    item["voice_id"] = voice_id
    item["wan_mode"] = str(job_meta.get("wan_mode") or checkpoint.get("wan_mode") or "")
    item["force_blender"] = bool(job_meta.get("force_blender", checkpoint.get("force_blender", False)))
    item["regenerated_from_job_id"] = str(job_meta.get("regenerated_from_job_id") or checkpoint.get("regenerated_from_job_id") or "").strip()
    item["regenerate_mode"] = str(job_meta.get("regenerate_mode") or checkpoint.get("regenerate_mode") or "").strip()
    item["regenerate_fallback_reason"] = str(job_meta.get("regenerate_fallback_reason") or "").strip()

    scenes_list = (roteiro or {}).get("scenes") if isinstance(roteiro, dict) else []
    from core.video_factory.checkpoints import summarize_checkpoint

    cp_summary = summarize_checkpoint(
        job_dir,
        total_scenes=len(scenes_list or []),
        publish_results=publish_results,
    )
    # Retrocompatibilidade visual para jobs antigos sem checkpoint.json
    if not os.path.isfile(os.path.join(job_dir, "checkpoint.json")) if job_dir else True:
        if roteiro:
            cp_summary["script"] = "paused_for_review" if item.get("status") == "revisao_roteiro" else "done"
        if has_video:
            cp_summary["tts"] = "done"
            cp_summary["audio_mix"] = "done"
            cp_summary["render"] = "done"
            cp_summary["metadata"] = "done"
    item["checkpoint_summary"] = cp_summary
    item["guard_report"] = job_meta.get("guard_report") or cp_summary.get("guard_report") or {}
    return item


def delete_video_job(job_id: str, remove_files: bool = True) -> bool:
    ensure_vf_tables()
    existing = get_video_job(job_id)
    if not existing:
        return False
    enriched = enrich_video_job(existing)

    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM vf_video_jobs WHERE job_id = ?", (str(job_id),))
        conn.commit()
        deleted = cursor.rowcount > 0
    finally:
        conn.close()

    if deleted and remove_files:
        job_dir = enriched.get("checkpoint", {}).get("job_dir") or ""
        if not job_dir and enriched.get("caminho_mp4"):
            job_dir = os.path.dirname(enriched["caminho_mp4"])
        if job_dir and os.path.isdir(job_dir):
            real_job_dir = os.path.realpath(job_dir)
            for render_root in map(os.path.realpath, render_roots()):
                try:
                    if os.path.commonpath([real_job_dir, render_root]) == render_root and real_job_dir != render_root:
                        shutil.rmtree(real_job_dir, ignore_errors=True)
                except ValueError:
                    pass
    return deleted


# --- CRUD vf_quota_usage ---


def get_quota_usage(channel_id: int, data: Optional[str] = None) -> Dict[str, Any]:
    ensure_vf_tables()
    day = data or datetime.now().strftime("%Y-%m-%d")
    default_limit = get_daily_quota_limit()
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM vf_quota_usage WHERE channel_id = ? AND data = ?",
            (int(channel_id), day),
        ).fetchone()
        if row:
            rec = dict(row)
            # Respeita limite configurado via env se o registro usava o antigo padrão 9500
            if os.environ.get("VF_YT_DAILY_QUOTA_LIMIT"):
                rec["unidades_limite"] = default_limit
            elif rec.get("unidades_limite") == 9500:
                rec["unidades_limite"] = default_limit
            return rec
        return {
            "channel_id": int(channel_id),
            "data": day,
            "unidades_usadas": 0,
            "unidades_limite": default_limit,
        }
    finally:
        conn.close()


def update_quota_usage(
    channel_id: int,
    data: str,
    increment: int = 1,
    unidades_limite: Optional[int] = None,
) -> Dict[str, Any]:
    ensure_vf_tables()
    limit_val = int(unidades_limite) if unidades_limite is not None else get_daily_quota_limit()
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO vf_quota_usage (channel_id, data, unidades_usadas, unidades_limite)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(channel_id, data) DO UPDATE SET
                unidades_usadas = vf_quota_usage.unidades_usadas + excluded.unidades_usadas,
                unidades_limite = CASE
                    WHEN ? IS NOT NULL THEN ?
                    ELSE vf_quota_usage.unidades_limite
                END
            """,
            (int(channel_id), str(data), int(increment), limit_val, unidades_limite, limit_val),
        )
        conn.commit()
    finally:
        conn.close()
    return get_quota_usage(channel_id, data)


def list_quota_usage(channel_id: int, limit: int = 30) -> List[Dict[str, Any]]:
    ensure_vf_tables()
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM vf_quota_usage WHERE channel_id = ? ORDER BY data DESC LIMIT ?",
            (int(channel_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
