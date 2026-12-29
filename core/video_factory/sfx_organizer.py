import json
import os
import re
import shutil
import subprocess
import threading
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from core.media_tools import localizar_ferramentas
from core.utils import registrar_log
from core.video_factory.llm_resolver import resolve_llm_config
from core.video_factory.storage import STORAGE_ROOT

SFX_CATEGORIES: Tuple[str, ...] = (
    "whoosh",
    "ui",
    "impact",
    "riser",
    "alert",
    "ambience",
    "foley",
    "horror",
    "outros",
)

SFX_ALLOWED_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
SFX_JOBS_FILE = os.path.join(STORAGE_ROOT, "sfx_jobs.json")
DEFAULT_SFX_DIR = r"I:\Sound-FX-Videos"
DEFAULT_SFX_SOURCE_DIR = r"I:\Sound-FX-Videos\Sonniss.com-GDC2026-GameAudioBundle"
DEFAULT_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LLM_MODEL = "qwen2.5vl:7b"

_JOBS_LOCK = threading.RLock()

_CATEGORY_RULES: List[Tuple[str, Tuple[str, ...], float]] = [
    ("whoosh", ("whoosh", "swish", "swoosh", "woosh", "swsh", "whsh", "transition", "whip", "flyby", "passby"), 0.92),
    ("alert", ("alert", "alarm", "siren", "radio", "static", "heartbeat", "pulse", "notify", "warning", "beep_alert", "emergency"), 0.90),
    ("horror", ("zombie", "groan", "scream", "horror", "hrr_", "scary", "jumpscare", "creak", "dark", "monster", "eerie", "ghost", "terror"), 0.90),
    ("impact", ("impact", "imp_", "hit", "boom", "slam", "punch", "thud", "drop", "crash", "explosion", "subboom", "sub_boom", "smash"), 0.88),
    ("riser", ("riser", "swell", "buildup", "build_up", "tension", "ascending", "uplifter"), 0.88),
    ("ui", ("click", "pop", "ui_", "_ui_", "interface", "button", "btn_", "beep", "tick", "chart", "menu", "hover", "switch", "toggle", "chime", "ping"), 0.86),
    ("foley", ("footstep", "step", "door", "wood", "glass", "cloth", "reload", "gun", "knife", "foley", "fol_", "metal", "keys", "paper", "zipper", "walk"), 0.85),
    ("ambience", ("rain", "storm", "wind", "thunder", "ambience", "ambient", "amb_", "night", "drone", "loop", "atmosphere", "forest", "city", "roomtone"), 0.85),
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_default_sfx_dir() -> str:
    return (os.environ.get("VF_SFX_DIR") or DEFAULT_SFX_DIR).strip() or DEFAULT_SFX_DIR


def get_default_sfx_source_dir() -> str:
    return (os.environ.get("VF_SFX_SOURCE_DIR") or DEFAULT_SFX_SOURCE_DIR).strip() or DEFAULT_SFX_SOURCE_DIR


def _resolve_llm_config() -> Tuple[str, str, str]:
    return resolve_llm_config(task="text")


def _snake_slug(text: str, fallback: str = "som", max_len: int = 40) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    cleaned = re.sub(r"_{2,}", "_", cleaned)
    return cleaned[:max_len].strip("_") or fallback


def _probe_duration_safe(ffprobe: Optional[str], path: str) -> Optional[float]:
    if not ffprobe:
        return None
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            val = float(res.stdout.strip())
            if val > 0:
                return round(val, 3)
    except Exception:
        pass
    return None


def scan_sfx_source(
    source_dir: str,
    target_dir: str,
    probe_duration: bool = True,
) -> List[Dict[str, Any]]:
    """Varre recursivamente source_dir ignorando categorias já criadas em target_dir e sfx_index.json."""
    if not source_dir or not os.path.isdir(source_dir):
        raise ValueError(f"Pasta de origem de SFX não encontrada: {source_dir}")

    source_real = os.path.realpath(source_dir)
    target_real = os.path.realpath(target_dir or get_default_sfx_dir())

    excluded_dirs = {
        os.path.realpath(os.path.join(target_real, cat)) for cat in SFX_CATEGORIES
    }
    excluded_index = os.path.realpath(os.path.join(target_real, "sfx_index.json"))

    ffprobe: Optional[str] = None
    if probe_duration:
        try:
            _, ffprobe = localizar_ferramentas()
        except Exception:
            ffprobe = None

    found: List[Dict[str, Any]] = []
    for root, dirs, files in os.walk(source_real):
        # Remove pastas ocultas e as 9 subpastas de categoria de target_dir (evita loop/duplicação)
        kept_dirs = []
        for d in sorted(dirs):
            if d.startswith("."):
                continue
            cand_real = os.path.realpath(os.path.join(root, d))
            if cand_real in excluded_dirs:
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs

        for fname in sorted(files):
            if fname.startswith("."):
                continue
            full_path = os.path.join(root, fname)
            full_real = os.path.realpath(full_path)
            if full_real == excluded_index:
                continue
            ext = os.path.splitext(fname)[1].lower()
            if ext not in SFX_ALLOWED_EXTENSIONS:
                continue
            try:
                size_bytes = os.path.getsize(full_path)
            except OSError:
                continue
            if size_bytes <= 0:
                continue

            rel_path = os.path.relpath(full_path, source_real).replace("\\", "/")
            parent_rel = os.path.relpath(root, source_real).replace("\\", "/")
            parent_folders = [] if parent_rel == "." else [p for p in parent_rel.split("/") if p]
            duration_sec = _probe_duration_safe(ffprobe, full_path)

            found.append(
                {
                    "id": len(found) + 1,
                    "source_path": full_path,
                    "rel_source": rel_path,
                    "original_name": fname,
                    "ext": ext,
                    "parent_folders": parent_folders,
                    "size_bytes": size_bytes,
                    "duration_sec": duration_sec,
                }
            )
    return found


def classify_sfx_heuristic(
    filename: str,
    parent_folders: List[str],
    duration_sec: Optional[float] = None,
) -> Tuple[str, str, List[str], float]:
    """Camada 1: classificação heurística rápida por nome, pastas-pai e duração."""
    stem = os.path.splitext(filename)[0]
    combined = f"{stem} {' '.join(parent_folders or [])}"
    norm = unicodedata.normalize("NFKD", combined).encode("ascii", "ignore").decode("ascii").lower()
    tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if len(t) >= 2]
    joined = "_" + "_".join(tokens) + "_"

    matched_category = "outros"
    matched_tags: List[str] = []
    confidence = 0.25

    for cat, keywords, base_conf in _CATEGORY_RULES:
        hits = [kw for kw in keywords if kw in joined or kw in norm]
        if hits:
            # UI exige som curto quando não há keyword muito explícita
            if cat == "ui" and duration_sec is not None and duration_sec > 5.0 and "ui" not in tokens and "interface" not in tokens:
                continue
            matched_category = cat
            matched_tags.extend(hits[:4])
            confidence = base_conf
            break

    if matched_category == "outros" and duration_sec is not None and duration_sec > 12.0:
        matched_category = "ambience"
        matched_tags.append("long_duration")
        confidence = 0.72

    # Gera slug descritivo limpo a partir do nome original
    raw_slug = _snake_slug(stem, fallback=matched_category, max_len=36)
    # Remove prefixos curtos de pack tipo swsh_, btn_, imp_, hrr_ e sufixo numérico final
    clean_slug = re.sub(r"^(?:sfx|fx|snd|aud)_", "", raw_slug)
    clean_slug = re.sub(r"_\d+$", "", clean_slug).strip("_")
    if clean_slug.startswith(f"{matched_category}_"):
        clean_slug = clean_slug[len(matched_category) + 1:].strip("_")
    clean_slug = clean_slug[:32].strip("_") or "padrao"

    tags = []
    seen = set()
    for t in [matched_category] + matched_tags + [t for t in tokens[:4] if not t.isdigit()]:
        tk = _snake_slug(t, fallback="", max_len=24)
        if tk and tk not in seen:
            seen.add(tk)
            tags.append(tk)
    return matched_category, clean_slug, tags[:6], confidence


def _classify_batch_with_llm(batch: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """Camada 2: envia lote de até 50 SFX para LLM OpenAI-compatible retornando mapa id -> classificação."""
    if not batch:
        return {}
    base_url, model, api_key = _resolve_llm_config()
    endpoint = f"{base_url}/chat/completions"

    compact_items = [
        {
            "id": item["id"],
            "arquivo": item["original_name"],
            "pasta_pai": "/".join(item.get("parent_folders") or [])[-80:],
            "duracao_seg": item.get("duration_sec"),
        }
        for item in batch
    ]

    prompt = (
        "Classifique cada efeito sonoro em EXATAMENTE uma destas categorias fixas: "
        f"{', '.join(SFX_CATEGORIES)}.\n"
        "Regras:\n"
        "- clean_name deve ser um slug curto descritivo em snake_case sem a categoria na frente e sem extensão (ex.: fast_air, dry_click, rain_storm).\n"
        "- tags deve ser lista de 2 a 4 tags curtas em snake_case.\n"
        'Retorne EXCLUSIVAMENTE JSON válido no formato: {"items": [{"id": 1, "category": "whoosh", "clean_name": "fast_air", "tags": ["whoosh", "air"]}]}.\n\n'
        f"Itens:\n{json.dumps(compact_items, ensure_ascii=False)}"
    )

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(
            {
                "model": model,
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": "Você é um organizador técnico de bibliotecas de efeitos sonoros. Retorne somente JSON válido."},
                    {"role": "user", "content": prompt},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = resp.read().decode("utf-8", errors="replace")

    parsed = json.loads(raw)
    content = (parsed.get("choices") or [{}])[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    text = str(content or "").strip()
    fenced = list(re.finditer(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE))
    if fenced:
        obj = json.loads(fenced[-1].group(1))
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("LLM não retornou JSON válido para classificação de SFX.")
        obj = json.loads(text[start:end + 1])

    out: Dict[int, Dict[str, Any]] = {}
    for entry in obj.get("items") or []:
        if not isinstance(entry, dict) or "id" not in entry:
            continue
        try:
            item_id = int(entry["id"])
        except (TypeError, ValueError):
            continue
        cat = str(entry.get("category") or "").strip().lower()
        if cat not in SFX_CATEGORIES:
            cat = "outros"
        clean_name = _snake_slug(entry.get("clean_name") or "", fallback="padrao", max_len=32)
        if clean_name.startswith(f"{cat}_"):
            clean_name = clean_name[len(cat) + 1:].strip("_") or "padrao"
        raw_tags = entry.get("tags") or []
        tags = [_snake_slug(t, fallback="", max_len=24) for t in raw_tags if _snake_slug(t, fallback="")] if isinstance(raw_tags, list) else []
        out[item_id] = {"category": cat, "clean_name": clean_name, "tags": tags[:6]}
    return out


def _allocate_target_filename(
    target_dir: str,
    category: str,
    clean_slug: str,
    ext: str,
    reserved_rel_paths: set,
) -> Tuple[str, str]:
    cat_dir = os.path.join(target_dir, category)
    counter = 1
    while True:
        filename = f"{category}_{clean_slug}_{counter:02d}{ext}"
        rel_path = f"{category}/{filename}"
        full_path = os.path.join(cat_dir, filename)
        if rel_path.lower() not in reserved_rel_paths and not os.path.exists(full_path):
            reserved_rel_paths.add(rel_path.lower())
            return rel_path, full_path
        counter += 1


def load_sfx_index(sfx_dir: Optional[str] = None) -> Dict[str, Any]:
    target = os.path.realpath(sfx_dir or get_default_sfx_dir())
    index_path = os.path.join(target, "sfx_index.json")
    empty = {
        "exists": False,
        "index_path": index_path,
        "target_dir": target,
        "source_dir": "",
        "updated_at": None,
        "total": 0,
        "counts": {cat: 0 for cat in SFX_CATEGORIES},
        "items": [],
    }
    if not os.path.isfile(index_path):
        return empty
    try:
        with open(index_path, "r", encoding="utf-8", errors="replace") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            return empty
    except (OSError, ValueError):
        return empty

    items = data.get("items") if isinstance(data.get("items"), list) else []
    counts = {cat: 0 for cat in SFX_CATEGORIES}
    for item in items:
        cat = str(item.get("category") or "outros")
        if cat in counts:
            counts[cat] += 1
        else:
            counts["outros"] += 1

    return {
        "exists": True,
        "index_path": index_path,
        "target_dir": data.get("target_dir") or target,
        "source_dir": data.get("source_dir") or "",
        "updated_at": data.get("updated_at"),
        "total": len(items),
        "counts": counts,
        "items": items,
    }


def _save_incremental_sfx_index(
    target_dir: str,
    source_dir: str,
    new_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    target_real = os.path.realpath(target_dir)
    os.makedirs(target_real, exist_ok=True)
    index_path = os.path.join(target_real, "sfx_index.json")

    existing = load_sfx_index(target_real)
    by_rel: Dict[str, Dict[str, Any]] = {}
    for item in existing.get("items") or []:
        rel = str(item.get("rel_path") or "").replace("\\", "/")
        if not rel:
            continue
        full = os.path.join(target_real, *rel.split("/"))
        if os.path.isfile(full):
            by_rel[rel.lower()] = item

    for item in new_items:
        rel = str(item.get("rel_path") or "").replace("\\", "/")
        if rel:
            by_rel[rel.lower()] = item

    merged_items = sorted(by_rel.values(), key=lambda x: (str(x.get("category", "")), str(x.get("rel_path", ""))))
    counts = {cat: 0 for cat in SFX_CATEGORIES}
    for item in merged_items:
        cat = str(item.get("category") or "outros")
        counts[cat if cat in counts else "outros"] += 1

    payload = {
        "updated_at": _utc_now_iso(),
        "source_dir": os.path.realpath(source_dir),
        "target_dir": target_real,
        "total": len(merged_items),
        "counts": counts,
        "items": merged_items,
    }
    tmp_path = f"{index_path}.{uuid.uuid4().hex}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp_path, index_path)
    return payload


def organize_sfx_directory(
    source_dir: str,
    target_dir: Optional[str] = None,
    mode: str = "copy",
    use_ai: bool = True,
    force_ai_all: bool = False,
    dry_run: bool = False,
    progress_callback=None,
) -> Dict[str, Any]:
    """Executa organização (ou simulação dry_run) de SFX com classificação híbrida e índice incremental."""
    mode_clean = str(mode or "copy").strip().lower()
    if mode_clean not in {"copy", "move"}:
        raise ValueError("Modo inválido. Use 'copy' ou 'move'.")

    target = os.path.realpath(target_dir or get_default_sfx_dir())
    source = os.path.realpath(source_dir)
    if not os.path.isdir(source):
        raise ValueError(f"Pasta de origem não encontrada: {source_dir}")

    warnings: List[str] = []
    if progress_callback:
        progress_callback(10.0, "escaneando", "Escaneando arquivos de áudio na pasta de origem...")

    scanned = scan_sfx_source(source, target, probe_duration=True)
    if not scanned:
        existing_idx = load_sfx_index(target)
        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "mode": mode_clean,
            "source_dir": source,
            "target_dir": target,
            "scanned_count": 0,
            "processed_count": 0,
            "counts": existing_idx["counts"],
            "warnings": ["Nenhum arquivo de áudio novo encontrado na pasta de origem."],
            "plan": [],
        }

    if progress_callback:
        progress_callback(30.0, "classificando_regras", f"Classificando {len(scanned)} arquivo(s) via heurística local...")

    # Camada 1: regras locais
    classified: List[Dict[str, Any]] = []
    ai_candidates: List[Dict[str, Any]] = []
    for item in scanned:
        cat, clean_slug, tags, conf = classify_sfx_heuristic(
            item["original_name"], item["parent_folders"], item["duration_sec"]
        )
        entry = {
            **item,
            "category": cat,
            "clean_slug": clean_slug,
            "tags": tags,
            "confidence": conf,
            "classified_by": "heuristica",
        }
        classified.append(entry)
        if use_ai and (force_ai_all or cat == "outros" or conf < 0.7):
            ai_candidates.append(entry)

    # Camada 2: IA em lotes de até 50
    if use_ai and ai_candidates:
        if progress_callback:
            progress_callback(50.0, "classificando_ia", f"Consultando IA para {len(ai_candidates)} item(ns) ambíguo(s)...")
        by_id = {entry["id"]: entry for entry in classified}
        batch_size = 50
        for start_idx in range(0, len(ai_candidates), batch_size):
            batch = ai_candidates[start_idx:start_idx + batch_size]
            try:
                ai_map = _classify_batch_with_llm(batch)
                for item_id, ai_res in ai_map.items():
                    if item_id in by_id:
                        by_id[item_id]["category"] = ai_res["category"]
                        by_id[item_id]["clean_slug"] = ai_res["clean_name"]
                        if ai_res["tags"]:
                            by_id[item_id]["tags"] = ai_res["tags"]
                        by_id[item_id]["classified_by"] = "ia"
            except Exception as exc:
                warnings.append(
                    f"LLM indisponível no lote {start_idx // batch_size + 1}; aplicado fallback heurístico local ({exc})."
                )
                break

    if progress_callback:
        progress_callback(72.0, "planejando", "Padronizando nomes e resolvendo colisões...")

    reserved_rel: set = set()
    plan: List[Dict[str, Any]] = []
    planned_counts = {cat: 0 for cat in SFX_CATEGORIES}

    for entry in classified:
        rel_path, dest_path = _allocate_target_filename(
            target, entry["category"], entry["clean_slug"], entry["ext"], reserved_rel
        )
        clean_filename = os.path.basename(dest_path)
        planned_counts[entry["category"]] += 1
        plan.append(
            {
                "id": entry["id"],
                "before": entry["rel_source"],
                "after": rel_path,
                "source_path": entry["source_path"],
                "dest_path": dest_path,
                "rel_path": rel_path,
                "category": entry["category"],
                "clean_name": os.path.splitext(clean_filename)[0],
                "original_name": entry["original_name"],
                "tags": entry["tags"],
                "duration_sec": entry["duration_sec"],
                "classified_by": entry["classified_by"],
            }
        )

    if dry_run:
        if progress_callback:
            progress_callback(100.0, "concluido", f"Simulação concluída: {len(plan)} arquivo(s) mapeado(s).")
        return {
            "ok": True,
            "dry_run": True,
            "mode": mode_clean,
            "source_dir": source,
            "target_dir": target,
            "scanned_count": len(scanned),
            "processed_count": 0,
            "counts": planned_counts,
            "warnings": warnings,
            "plan": [
                {
                    "before": p["before"],
                    "after": p["after"],
                    "category": p["category"],
                    "clean_name": p["clean_name"],
                    "original_name": p["original_name"],
                    "tags": p["tags"],
                    "duration_sec": p["duration_sec"],
                    "classified_by": p["classified_by"],
                }
                for p in plan
            ],
        }

    # Execução real em disco
    os.makedirs(target, exist_ok=True)
    for cat in SFX_CATEGORIES:
        os.makedirs(os.path.join(target, cat), exist_ok=True)

    new_index_items: List[Dict[str, Any]] = []
    for idx, step in enumerate(plan, start=1):
        os.makedirs(os.path.dirname(step["dest_path"]), exist_ok=True)
        if mode_clean == "move":
            shutil.move(step["source_path"], step["dest_path"])
        else:
            shutil.copy2(step["source_path"], step["dest_path"])

        new_index_items.append(
            {
                "rel_path": step["rel_path"],
                "category": step["category"],
                "clean_name": step["clean_name"],
                "original_name": step["original_name"],
                "tags": step["tags"],
                "duration_sec": step["duration_sec"],
            }
        )
        if progress_callback and (idx % 20 == 0 or idx == len(plan)):
            pct = 75.0 + (20.0 * idx / max(1, len(plan)))
            progress_callback(round(pct, 1), "aplicando", f"Organizado {idx}/{len(plan)} arquivo(s)...")

    index_data = _save_incremental_sfx_index(target, source, new_index_items)
    registrar_log(
        f"[VideoFactory] SFX organizado ({mode_clean}): {len(new_index_items)} arquivo(s) em {target}"
    )

    if progress_callback:
        progress_callback(100.0, "concluido", f"Organização concluída: {len(new_index_items)} arquivo(s) indexado(s).")

    return {
        "ok": True,
        "dry_run": False,
        "mode": mode_clean,
        "source_dir": source,
        "target_dir": target,
        "scanned_count": len(scanned),
        "processed_count": len(new_index_items),
        "total_indexed": index_data["total"],
        "counts": index_data["counts"],
        "warnings": warnings,
        "plan": [
            {
                "before": p["before"],
                "after": p["after"],
                "category": p["category"],
                "clean_name": p["clean_name"],
                "original_name": p["original_name"],
                "tags": p["tags"],
                "duration_sec": p["duration_sec"],
                "classified_by": p["classified_by"],
            }
            for p in plan[:200]
        ],
    }


# --- Persistência de jobs assíncronos de SFX ---


def _read_sfx_jobs_store() -> Dict[str, Any]:
    with _JOBS_LOCK:
        if not os.path.isfile(SFX_JOBS_FILE):
            return {"jobs": {}, "latest_job_id": None}
        try:
            with open(SFX_JOBS_FILE, "r", encoding="utf-8", errors="replace") as handle:
                data = json.load(handle)
            if isinstance(data, dict) and isinstance(data.get("jobs"), dict):
                return data
        except (OSError, ValueError):
            pass
        return {"jobs": {}, "latest_job_id": None}


def _write_sfx_jobs_store(store: Dict[str, Any]) -> None:
    with _JOBS_LOCK:
        os.makedirs(os.path.dirname(SFX_JOBS_FILE), exist_ok=True)
        # Mantém até os 20 jobs mais recentes
        jobs = store.get("jobs") or {}
        if len(jobs) > 20:
            ordered = sorted(jobs.items(), key=lambda kv: str(kv[1].get("created_at") or ""), reverse=True)[:20]
            store["jobs"] = dict(ordered)
        tmp_path = f"{SFX_JOBS_FILE}.{uuid.uuid4().hex}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(store, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, SFX_JOBS_FILE)


def _update_sfx_job(job_id: str, **fields: Any) -> Dict[str, Any]:
    with _JOBS_LOCK:
        store = _read_sfx_jobs_store()
        job = store["jobs"].get(job_id) or {"job_id": job_id}
        job.update(fields)
        job["updated_at"] = _utc_now_iso()
        store["jobs"][job_id] = job
        store["latest_job_id"] = job_id
        _write_sfx_jobs_store(store)
        return dict(job)


def get_sfx_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _JOBS_LOCK:
        store = _read_sfx_jobs_store()
        job = store["jobs"].get(str(job_id))
        return dict(job) if job else None


def get_latest_sfx_job() -> Optional[Dict[str, Any]]:
    with _JOBS_LOCK:
        store = _read_sfx_jobs_store()
        latest_id = store.get("latest_job_id")
        if latest_id and latest_id in store["jobs"]:
            return dict(store["jobs"][latest_id])
        return None


def get_sfx_status(sfx_dir: Optional[str] = None) -> Dict[str, Any]:
    target = sfx_dir or get_default_sfx_dir()
    idx = load_sfx_index(target)
    return {
        "default_sfx_dir": get_default_sfx_dir(),
        "default_source_dir": get_default_sfx_source_dir(),
        "categories": list(SFX_CATEGORIES),
        "index": {
            "exists": idx["exists"],
            "target_dir": idx["target_dir"],
            "source_dir": idx["source_dir"],
            "updated_at": idx["updated_at"],
            "total": idx["total"],
            "counts": idx["counts"],
            "recent_items": idx["items"][:60],
        },
        "latest_job": get_latest_sfx_job(),
    }


def start_sfx_organization(
    source_dir: str,
    target_dir: Optional[str] = None,
    mode: str = "copy",
    use_ai: bool = True,
    force_ai_all: bool = False,
    dry_run: bool = False,
) -> str:
    mode_clean = str(mode or "copy").strip().lower()
    if mode_clean not in {"copy", "move"}:
        raise ValueError("Modo inválido. Use 'copy' ou 'move'.")
    if not source_dir or not os.path.isdir(source_dir):
        raise ValueError(f"Pasta de origem de SFX não encontrada: {source_dir}")

    target = target_dir or get_default_sfx_dir()
    job_id = f"sfx_{uuid.uuid4().hex[:12]}"
    _update_sfx_job(
        job_id,
        status="queued",
        progress=0.0,
        stage="na_fila",
        message="Organização de SFX enfileirada.",
        error=None,
        source_dir=source_dir,
        target_dir=target,
        mode=mode_clean,
        use_ai=bool(use_ai),
        force_ai_all=bool(force_ai_all),
        dry_run=bool(dry_run),
        created_at=_utc_now_iso(),
        result=None,
    )

    def _worker() -> None:
        try:
            _update_sfx_job(job_id, status="running", progress=5.0, stage="iniciando", message="Iniciando organização de SFX...")

            def on_progress(pct: float, stage: str, msg: str) -> None:
                _update_sfx_job(job_id, status="running", progress=pct, stage=stage, message=msg)

            result = organize_sfx_directory(
                source_dir=source_dir,
                target_dir=target,
                mode=mode_clean,
                use_ai=bool(use_ai),
                force_ai_all=bool(force_ai_all),
                dry_run=bool(dry_run),
                progress_callback=on_progress,
            )
            _update_sfx_job(
                job_id,
                status="completed",
                progress=100.0,
                stage="concluido",
                message=(
                    f"Simulação pronta ({result['scanned_count']} arquivo(s))."
                    if dry_run
                    else f"Organização concluída ({result['processed_count']} arquivo(s) processado(s))."
                ),
                error=None,
                result=result,
            )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            registrar_log(f"[VideoFactory] Falha na organização de SFX job={job_id}: {err_msg}")
            _update_sfx_job(
                job_id,
                status="failed",
                stage="erro",
                message=f"Falha ao organizar SFX: {err_msg}",
                error=err_msg,
            )

    thread = threading.Thread(target=_worker, name=f"vf-sfx-{job_id}", daemon=True)
    thread.start()
    return job_id


def resolve_safe_sfx_audio_path(rel_path: str, sfx_dir: Optional[str] = None) -> str:
    """Resolve caminho de áudio relativo dentro de VF_SFX_DIR com proteção estrita anti-path-traversal."""
    from pathlib import Path

    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or "\x00" in raw or ":" in raw or raw.startswith("/") or ".." in raw.split("/"):
        raise ValueError("Caminho rel_path inválido (path traversal bloqueado).")

    base_dir = os.path.realpath(sfx_dir or get_default_sfx_dir())
    idx = load_sfx_index(base_dir)
    if idx.get("target_dir") and os.path.isdir(idx["target_dir"]):
        base_dir = os.path.realpath(idx["target_dir"])

    base_path = Path(base_dir).resolve()
    target_path = Path(os.path.join(base_dir, *raw.split("/"))).resolve()
    if not target_path.is_relative_to(base_path) or target_path == base_path:
        raise ValueError("Acesso fora da pasta de SFX bloqueado.")

    target_real = str(target_path)
    ext = os.path.splitext(target_real)[1].lower()
    if ext not in SFX_ALLOWED_EXTENSIONS:
        raise ValueError("Extensão de arquivo de áudio não permitida.")
    if not os.path.isfile(target_real):
        raise LookupError("Arquivo de SFX não encontrado.")
    return target_real


# --- Seletor automático de SFX para vídeos (curadoria estrita) ---

SFX_MAX_PUNCTUAL_DURATION_SEC: Dict[str, float] = {
    "ui": 0.8,
    "whoosh": 1.2,
    "impact": 1.8,
    "alert": 2.2,
    "horror": 2.2,
    "riser": 2.5,
}
SFX_MIN_PUNCTUAL_DURATION_SEC = 0.05
SFX_PUNCTUAL_COOLDOWN_SEC = 2.5
SFX_PUNCTUAL_BLACKLIST: Tuple[str, ...] = (
    "quadcopter",
    "toy",
    "crowd",
    "walla",
    "fridge",
    "factory_hall",
    "radio_ham",
    "newspaper",
    "music",
    "loop",
)


def _is_blacklisted_punctual_sfx(item: Dict[str, Any]) -> bool:
    blob = " ".join(
        [
            str(item.get("rel_path") or ""),
            str(item.get("clean_name") or ""),
            str(item.get("original_name") or ""),
            " ".join(str(t) for t in (item.get("tags") or [])),
        ]
    ).lower()
    return any(bad in blob for bad in SFX_PUNCTUAL_BLACKLIST)


def _has_exterior_or_rain_context(scenes: List[Dict[str, Any]]) -> bool:
    for sc in scenes or []:
        if not isinstance(sc, dict):
            continue
        director = sc.get("director") if isinstance(sc.get("director"), dict) else None
        if director and str(director.get("weather") or "").strip().lower() in {"rain_day", "rain_night"}:
            return True
        env = str((director.get("environment") if director else None) or sc.get("environment") or "").strip().lower()
        if env in {"street_night", "street_exterior", "city_street", "alley_urban", "gas_station", "house_exterior"}:
            return True
        text = " ".join(
            str(sc.get(k) or "") for k in ("headline", "subheadline", "narration", "broll_tag")
        ).lower()
        norm = unicodedata.normalize("NFD", text)
        norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
        if any(k in norm for k in ("chuva", "tempestade", "trovoada", "noite", "rua", "avenida", "exterior")):
            return True
    return False


def _load_pz_sfx_pools(pz_catalog: Optional[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    data = pz_catalog
    if data is None:
        try:
            from core.video_factory.pz_sound_catalog import build_pz_sound_catalog, load_pz_sound_catalog

            data = load_pz_sound_catalog()
            if not data.get("total"):
                data = build_pz_sound_catalog()
        except Exception:
            return {}
    cats = (data or {}).get("categories") if isinstance(data, dict) else {}
    if not isinstance(cats, dict):
        return {}
    pools: Dict[str, List[Dict[str, Any]]] = {}
    for cat_key, entries in cats.items():
        valid = []
        for it in (entries or []):
            if not isinstance(it, dict):
                continue
            p = str(it.get("path") or "")
            if p and os.path.isfile(p) and os.path.getsize(p) > 0:
                valid.append({**it, "full_path": p, "rel_path": f"{cat_key}/{os.path.basename(p)}"})
        if valid:
            pools[cat_key] = valid
    return pools


def pick_sfx_for_video(
    scenes: List[Dict[str, Any]],
    fps: int = 30,
    template_type: str = "dna_2d",
    sfx_dir: Optional[str] = None,
    total_duration_frames: Optional[int] = None,
    scene_mode: Optional[str] = None,
    pz_catalog: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Seleciona eventos determinísticos de SFX com curadoria estrita (prioriza sons oficiais PZ no `pz_cutscene`)."""
    mode_low = str(scene_mode or "").strip().lower()
    use_pz_sounds = mode_low in {"pz_cutscene", "pz_3d_isometric"} or (pz_catalog is not None)
    pz_pools = _load_pz_sfx_pools(pz_catalog) if use_pz_sounds else {}

    idx = load_sfx_index(sfx_dir)
    if (not idx["exists"] or not idx["items"]) and not pz_pools:
        return []

    target_root = os.path.realpath(idx["target_dir"])
    by_cat: Dict[str, List[Dict[str, Any]]] = {cat: [] for cat in SFX_CATEGORIES}
    for item in idx.get("items") or []:
        rel = str(item.get("rel_path") or "").replace("\\", "/")
        cat = str(item.get("category") or "outros")
        full = os.path.join(target_root, *rel.split("/"))
        if not (rel and cat in by_cat and os.path.isfile(full) and os.path.getsize(full) > 0):
            continue
        if cat in SFX_MAX_PUNCTUAL_DURATION_SEC:
            raw_dur = item.get("duration_sec")
            try:
                dur_sec = float(raw_dur) if raw_dur is not None else 0.0
            except (TypeError, ValueError):
                dur_sec = 0.0
            max_dur = SFX_MAX_PUNCTUAL_DURATION_SEC[cat]
            if not (SFX_MIN_PUNCTUAL_DURATION_SEC < dur_sec <= max_dur):
                continue
            if _is_blacklisted_punctual_sfx(item):
                continue
        by_cat[cat].append({**item, "full_path": full})

    cursors: Dict[str, int] = {}
    last_picked_by_cat: Dict[str, str] = {}

    def pick_from_pool(pool: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
        if not pool:
            return None
        start_pos = cursors.get(key, 0)
        last_rel = last_picked_by_cat.get(key)
        for offset in range(len(pool)):
            cand = pool[(start_pos + offset) % len(pool)]
            if len(pool) == 1 or cand["rel_path"] != last_rel:
                cursors[key] = (start_pos + offset + 1) % len(pool)
                last_picked_by_cat[key] = cand["rel_path"]
                return cand
        return pool[0]

    def pick_from(categories: Tuple[str, ...], preferred_keywords: Tuple[str, ...] = ()) -> Optional[Dict[str, Any]]:
        pool: List[Dict[str, Any]] = []
        for c in categories:
            pool.extend(by_cat.get(c) or [])
        if not pool:
            return None

        if preferred_keywords:
            prioritized = [
                it for it in pool
                if any(
                    kw in f"{it.get('clean_name', '')} {' '.join(it.get('tags') or [])}".lower()
                    for kw in preferred_keywords
                )
            ]
            if prioritized:
                pool = prioritized

        key = "+".join(categories) + ":" + ",".join(preferred_keywords)
        return pick_from_pool(pool, key)

    events: List[Dict[str, Any]] = []
    max_frame = total_duration_frames or max(
        fps,
        max((int(s.get("start_frame", 0)) + int(s.get("duration_frames", fps)) for s in scenes), default=fps),
    )

    # Atmosfera de chuva/tempestade somente quando o vídeo tiver contexto externo/chuva
    if (template_type == "pz_3d_isometric" or use_pz_sounds) and _has_exterior_or_rain_context(scenes):
        pz_rain = pick_from_pool(pz_pools.get("pz_rain_ambience") or [], "pz_rain_ambience")
        amb = pz_rain or pick_from(("ambience",), ("rain", "storm", "wind", "night"))
        if amb:
            events.append(
                {
                    "id": "sfx_ambience_0",
                    "category": amb.get("category") or "ambience",
                    "rel_path": amb["rel_path"],
                    "file_path": amb["full_path"],
                    "fromFrame": 0,
                    "durationInFrames": max_frame,
                    "volume": 0.06,
                    "loop": True,
                }
            )

    cooldown_frames = int(round(SFX_PUNCTUAL_COOLDOWN_SEC * max(1, fps)))
    last_punctual_frame = -cooldown_frames
    jumpscare_used = 0
    prev_moodles: set = set()

    for s_idx, scene in enumerate(scenes or []):
        start_f = max(0, int(scene.get("start_frame", 0)))
        dur_f = max(15, int(scene.get("duration_frames", 60)))
        director = scene.get("director") if isinstance(scene.get("director"), dict) else {}
        layout_var = str(scene.get("layout_variant") or "").strip().lower()
        vtype = str(scene.get("visual_type") or "").lower()
        moodles = [str(m).strip().lower() for m in (scene.get("moodles") or []) if m]
        moodles_set = set(moodles)
        new_tension_moodle = bool((moodles_set - prev_moodles) & {"panic", "panico", "bleeding", "sangramento"})
        prev_moodles = moodles_set
        chart_data = scene.get("chart_data") or []
        raw_zcount = scene.get("zombie_count")
        if raw_zcount is not None:
            zombie_count = int(raw_zcount or 0)
        else:
            try:
                from core.video_factory.diorama_layout import _detect_zombie_count

                zombie_count = int(_detect_zombie_count(scene))
            except Exception:
                zombie_count = 0

        chosen_item: Optional[Dict[str, Any]] = None
        ev_id = ""
        ev_frame = start_f
        ev_vol = 0.14

        # Prioridade PZ oficial quando `pz_pools` estiver disponível
        if pz_pools:
            d_hazard = str(director.get("hazard_state") or "none").strip().lower()
            d_action = str(director.get("character_action") or "").strip().lower()
            d_hand = str(director.get("hand_item") or "none").strip().lower()

            if zombie_count >= 1 or new_tension_moodle:
                if jumpscare_used < 1 and pz_pools.get("pz_jumpscare"):
                    chosen_item = pick_from_pool(pz_pools["pz_jumpscare"], "pz_jumpscare")
                    ev_id = f"sfx_pz_jumpscare_{s_idx}"
                    ev_frame = start_f + 4
                    ev_vol = 0.18
                    jumpscare_used += 1
                elif pz_pools.get("pz_zombie"):
                    chosen_item = pick_from_pool(pz_pools["pz_zombie"], "pz_zombie")
                    ev_id = f"sfx_pz_zombie_{s_idx}"
                    ev_frame = start_f + 6
                    ev_vol = 0.16
            elif d_hazard in {"sparks", "fire_small", "fire_spreading"} and pz_pools.get("pz_fire"):
                chosen_item = pick_from_pool(pz_pools["pz_fire"], "pz_fire")
                ev_id = f"sfx_pz_fire_{s_idx}"
                ev_frame = start_f + 2
                ev_vol = 0.15
            elif d_action == "climb_window" and pz_pools.get("pz_window_door"):
                chosen_item = pick_from_pool(pz_pools["pz_window_door"], "pz_window_door")
                ev_id = f"sfx_pz_window_{s_idx}"
                ev_frame = start_f + 4
                ev_vol = 0.16
            elif (d_action in {"loot_mid", "loot_low"} or d_hand not in {"", "none"}) and pz_pools.get("pz_loot_item"):
                chosen_item = pick_from_pool(pz_pools["pz_loot_item"], "pz_loot_item")
                ev_id = f"sfx_pz_loot_{s_idx}"
                ev_frame = start_f + 5
                ev_vol = 0.15
            elif d_action in {"walk", "run"} and pz_pools.get("pz_footstep"):
                chosen_item = pick_from_pool(pz_pools["pz_footstep"], "pz_footstep")
                ev_id = f"sfx_pz_step_{s_idx}"
                ev_frame = start_f + 4
                ev_vol = 0.13
            elif chart_data and pz_pools.get("pz_ui"):
                chosen_item = pick_from_pool(pz_pools["pz_ui"], "pz_ui")
                ev_id = f"sfx_pz_ui_{s_idx}"
                ev_frame = start_f + 6
                ev_vol = 0.14

        # Fallback transparente para biblioteca I:\Sound-FX-Videos
        if not chosen_item:
            if moodles:
                cand = pick_from(("alert", "horror"), ("alert", "panic", "heartbeat", "alarm", "pulse", "horror"))
                if cand:
                    chosen_item = cand
                    ev_id = f"sfx_moodle_{s_idx}"
                    ev_frame = start_f + 8
                    ev_vol = 0.18
            elif layout_var == "big_stat" or vtype in {"hook", "alert", "stat"}:
                cand = pick_from(("impact", "riser"))
                if cand:
                    chosen_item = cand
                    ev_id = f"sfx_accent_{s_idx}"
                    ev_frame = start_f + 2
                    ev_vol = 0.16
            elif chart_data:
                cand = pick_from(("ui",))
                if cand:
                    chosen_item = cand
                    ev_id = f"sfx_ui_{s_idx}"
                    ev_frame = start_f + 6
                    ev_vol = 0.14
            elif s_idx > 0:
                cand = pick_from(("whoosh",))
                if cand:
                    chosen_item = cand
                    ev_id = f"sfx_whoosh_{s_idx}"
                    ev_frame = max(0, start_f - 2)
                    ev_vol = 0.12

        if not chosen_item or ev_frame >= max_frame:
            continue
        if ev_frame - last_punctual_frame < cooldown_frames:
            continue

        cat_name = str(chosen_item.get("category") or "outros")
        max_cat_dur = SFX_MAX_PUNCTUAL_DURATION_SEC.get(cat_name, 2.5)
        raw_dur = min(max_cat_dur, float(chosen_item.get("duration_sec") or 0.7))
        ev_dur = max(6, min(max_frame - ev_frame, dur_f, int(round(raw_dur * fps))))
        events.append(
            {
                "id": ev_id,
                "category": cat_name,
                "rel_path": chosen_item["rel_path"],
                "file_path": chosen_item["full_path"],
                "fromFrame": ev_frame,
                "durationInFrames": ev_dur,
                "volume": ev_vol,
                "loop": False,
            }
        )
        last_punctual_frame = ev_frame

    return events
