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

if not PROJECT_ROOT:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STORAGE_ROOT = os.path.join(PROJECT_ROOT, "media", "video_factory")

VALID_REF_SLOTS = ("ref1", "ref2", "ref3")
VALID_FORMATS = {"16:9", "9:16"}
VALID_PRIVACY_STATUSES = {"private", "unlisted", "public"}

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


def get_channel_files(slug: str) -> Dict[str, str]:
    path = ensure_channel_dir(slug)
    return {
        "dir": path,
        "ref1": os.path.join(path, "ref1.mp4"),
        "ref2": os.path.join(path, "ref2.mp4"),
        "ref3": os.path.join(path, "ref3.mp4"),
        "dna_md": os.path.join(path, "DNA_ANIMACAO.md"),
        "dna_json": os.path.join(path, "dna_config.json"),
        "client_secret": os.path.join(path, "client_secret.json"),
        "youtube_token": os.path.join(path, "youtube_token.json"),
    }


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

    secret_path = channel.get("oauth_client_secret_path") or files.get("client_secret", "")
    token_path = channel.get("oauth_token_path") or files.get("youtube_token", "")
    has_client_secret = bool(secret_path and os.path.isfile(secret_path) and os.path.getsize(secret_path) > 0)
    has_youtube_token = bool(token_path and os.path.isfile(token_path) and os.path.getsize(token_path) > 0)

    channel["horarios_postagem"] = horarios
    channel["dna_config"] = dna_config
    channel["refs"] = refs
    channel["refs_count"] = sum(1 for item in refs.values() if item.get("exists"))
    channel["has_client_secret"] = has_client_secret
    channel["has_youtube_token"] = has_youtube_token
    channel["channel_dir"] = files.get("dir", "")
    return channel


# --- CRUD vf_channels ---


def create_channel(nome: str, slug: Optional[str] = None, **kwargs: Any) -> int:
    ensure_vf_tables()
    payload = _sanitize_channel_payload({"nome": nome, **kwargs}, is_create=True)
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

    ensure_channel_dir(final_slug)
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

    cleaned = _sanitize_channel_payload(data, is_create=False)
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
        ensure_channel_dir(slug)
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

    job_meta: Dict[str, Any] = {}
    meta_path = checkpoint.get("job_meta_path")
    if meta_path and os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8", errors="replace") as handle:
                loaded_meta = json.load(handle)
                if isinstance(loaded_meta, dict):
                    job_meta = loaded_meta
        except (OSError, ValueError):
            pass

    mp4_path = item.get("caminho_mp4") or job_meta.get("output_path") or ""
    has_video = bool(mp4_path and os.path.isfile(mp4_path) and os.path.getsize(mp4_path) > 0)

    raw_previews = job_meta.get("previews") or checkpoint.get("previews") or []
    valid_previews = [
        p for p in raw_previews if isinstance(p, str) and os.path.isfile(p) and os.path.getsize(p) > 0
    ]
    job_id = item.get("job_id") or ""

    item["checkpoint"] = checkpoint
    item["roteiro"] = roteiro
    item["tags_list"] = tags
    item["template_type"] = job_meta.get("template_type") or checkpoint.get("template_type") or item.get("tipo") or ""
    item["composition_id"] = job_meta.get("composition_id") or checkpoint.get("composition_id") or ""
    item["has_video"] = has_video
    item["video_url"] = f"/api/video-factory/media/{job_id}/video" if has_video else ""
    item["preview_paths"] = valid_previews
    item["preview_urls"] = [
        f"/api/video-factory/media/{job_id}/preview/{idx}" for idx in range(len(valid_previews))
    ]
    item["duration_sec"] = job_meta.get("duration_sec") or checkpoint.get("duration_sec")
    item["gl_renderer"] = job_meta.get("gl_renderer") or checkpoint.get("gl_renderer") or ""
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
        render_root = os.path.realpath((os.environ.get("VF_RENDER_DIR") or r"C:\VideoFactoryRender").strip())
        job_dir = enriched.get("checkpoint", {}).get("job_dir") or ""
        if not job_dir and enriched.get("caminho_mp4"):
            job_dir = os.path.dirname(enriched["caminho_mp4"])
        if job_dir and os.path.isdir(job_dir):
            real_job_dir = os.path.realpath(job_dir)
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
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM vf_quota_usage WHERE channel_id = ? AND data = ?",
            (int(channel_id), day),
        ).fetchone()
        if row:
            return dict(row)
        return {
            "channel_id": int(channel_id),
            "data": day,
            "unidades_usadas": 0,
            "unidades_limite": 9500,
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
    limit_val = int(unidades_limite) if unidades_limite is not None else 9500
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
