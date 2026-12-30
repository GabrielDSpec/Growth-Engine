import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

CHECKPOINT_FILENAME = "checkpoint.json"
VALID_STAGES = ("script", "tts_scenes", "audio_mix", "render", "metadata", "publish")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_checkpoint() -> Dict[str, Any]:
    return {
        "version": 1,
        "updated_at": _utc_now_iso(),
        "script": {
            "status": "pending",
            "saved_path": "",
            "guard_report": {},
            "updated_at": "",
        },
        "tts_scenes": {},
        "audio_mix": {
            "status": "pending",
            "scenes_fingerprint": "",
            "mixed_audio_path": "",
            "captions_path": "",
            "duration_sec": 0.0,
            "bgm_used": "",
            "updated_at": "",
        },
        "render": {
            "status": "pending",
            "inputs_fingerprint": "",
            "video_path": "",
            "previews": [],
            "thumbnail_path": "",
            "cover_vertical_path": "",
            "gl_renderer": "",
            "visual_preset": "",
            "sfx_events_count": 0,
            "updated_at": "",
        },
        "metadata": {
            "status": "pending",
            "saved": False,
            "updated_at": "",
        },
        "publish": {},
    }


def get_checkpoint_path(job_dir: str) -> str:
    return os.path.join(job_dir, CHECKPOINT_FILENAME)


def load_checkpoint(job_dir: str) -> Dict[str, Any]:
    base = default_checkpoint()
    if not job_dir:
        return base
    path = get_checkpoint_path(job_dir)
    if not os.path.isfile(path):
        return base
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            return base
        for key in ("script", "audio_mix", "render", "metadata"):
            if isinstance(loaded.get(key), dict):
                base[key].update(loaded[key])
        if isinstance(loaded.get("tts_scenes"), dict):
            base["tts_scenes"] = loaded["tts_scenes"]
        if isinstance(loaded.get("publish"), dict):
            base["publish"] = loaded["publish"]
        if loaded.get("updated_at"):
            base["updated_at"] = str(loaded["updated_at"])
        return base
    except (OSError, ValueError):
        return base


def save_checkpoint(job_dir: str, data: Dict[str, Any]) -> str:
    """Persiste checkpoint.json com escrita atômica (.tmp + os.replace) para resistir a quedas."""
    os.makedirs(job_dir, exist_ok=True)
    path = get_checkpoint_path(job_dir)
    tmp_path = f"{path}.tmp"
    payload = dict(data)
    payload["version"] = 1
    payload["updated_at"] = _utc_now_iso()
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)
    return path


def compute_scene_hash(text: str, provider: str, voice_cfg: Optional[Dict[str, Any]] = None) -> str:
    cfg = voice_cfg or {}
    canonical = json.dumps(
        {
            "text": str(text or "").strip(),
            "provider": str(provider or "edge_tts").strip().lower(),
            "voice": str(cfg.get("voice") or "").strip(),
            "rate": str(cfg.get("rate") or "").strip(),
            "ref_text": str(cfg.get("ref_text") or "").strip(),
            "style_prompt": str(cfg.get("style_prompt") or "").strip(),
            "lora_path": str(cfg.get("lora_path") or "").strip(),
            "cfg_value": cfg.get("cfg_value"),
            "inference_steps": cfg.get("inference_steps"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_scenes_fingerprint(scene_hashes: List[str], bgm_path: Optional[str] = None) -> str:
    bgm_sig = ""
    if bgm_path and os.path.isfile(bgm_path):
        bgm_sig = f"{os.path.basename(bgm_path)}:{os.path.getsize(bgm_path)}"
    raw = json.dumps({"hashes": list(scene_hashes), "bgm": bgm_sig}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_render_fingerprint(
    script_obj: Dict[str, Any],
    audio_path: str,
    template_type: str,
    video_format: str,
    visual_preset: Optional[str] = None,
    shader_overrides: Optional[Dict[str, Any]] = None,
    scene_mode: Optional[str] = None,
    protagonist_character_id: Optional[str] = None,
    scene_clips: Optional[List[str]] = None,
) -> str:
    audio_sig = ""
    if audio_path and os.path.isfile(audio_path):
        audio_sig = f"{os.path.basename(audio_path)}:{os.path.getsize(audio_path)}:{int(os.path.getmtime(audio_path))}"
    payload_fp: Dict[str, Any] = {
        "scenes": script_obj.get("scenes") or [],
        "title": script_obj.get("title") or "",
        "audio": audio_sig,
        "template_type": template_type,
        "video_format": video_format,
        "visual_preset": visual_preset or "",
        "shader_overrides": shader_overrides or {},
    }
    if scene_mode:
        payload_fp["scene_mode"] = str(scene_mode).strip().lower()
    if protagonist_character_id:
        payload_fp["protagonist_character_id"] = str(protagonist_character_id).strip().lower()
    if script_obj.get("style_id"):
        payload_fp["style_id"] = script_obj["style_id"]
    if scene_clips:
        payload_fp["scene_clips"] = sorted(scene_clips)
    raw = json.dumps(payload_fp, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def invalidate_from_stage(
    job_dir: str,
    stage: str,
    from_scene_index: Optional[int] = None,
) -> Dict[str, Any]:
    """Invalida seletivamente a partir de uma etapa (e opcionalmente de um índice de cena)."""
    st = str(stage or "").strip().lower()
    if st not in VALID_STAGES:
        raise ValueError(f"Etapa de checkpoint inválida: '{stage}'. Use: {', '.join(VALID_STAGES)}.")

    cp = load_checkpoint(job_dir)
    blank = default_checkpoint()

    if st == "script":
        cp["script"] = blank["script"]
        cp["tts_scenes"] = {}
        cp["audio_mix"] = blank["audio_mix"]
        cp["render"] = blank["render"]
        cp["metadata"] = blank["metadata"]
    elif st == "tts_scenes":
        if from_scene_index is not None:
            cutoff = max(0, int(from_scene_index))
            preserved: Dict[str, Any] = {}
            for k, v in (cp.get("tts_scenes") or {}).items():
                try:
                    if int(k) < cutoff:
                        preserved[str(k)] = v
                except ValueError:
                    continue
            cp["tts_scenes"] = preserved
        else:
            cp["tts_scenes"] = {}
        cp["audio_mix"] = blank["audio_mix"]
        cp["render"] = blank["render"]
        cp["metadata"] = blank["metadata"]
    elif st == "audio_mix":
        cp["audio_mix"] = blank["audio_mix"]
        cp["render"] = blank["render"]
        cp["metadata"] = blank["metadata"]
    elif st == "render":
        cp["render"] = blank["render"]
        cp["metadata"] = blank["metadata"]
    elif st == "metadata":
        cp["metadata"] = blank["metadata"]
    elif st == "publish":
        cp["publish"] = {}

    save_checkpoint(job_dir, cp)
    return cp


def reconcile_script_scene_hashes(
    job_dir: str,
    scenes: List[Dict[str, Any]],
    provider: str,
    voice_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Preserva o cache de áudio das cenas inalteradas e invalida somente cenas modificadas + downstream."""
    cp = load_checkpoint(job_dir)
    existing_tts = dict(cp.get("tts_scenes") or {})
    new_tts: Dict[str, Any] = {}
    preserved: List[int] = []
    invalidated: List[int] = []

    for idx, sc in enumerate(scenes):
        key = str(idx)
        narration = str(sc.get("narration") or "").strip()
        new_hash = compute_scene_hash(narration, provider, voice_cfg)
        entry = existing_tts.get(key)
        if (
            isinstance(entry, dict)
            and entry.get("status") == "done"
            and entry.get("text_hash") == new_hash
            and entry.get("audio_path")
            and os.path.isfile(entry["audio_path"])
            and os.path.getsize(entry["audio_path"]) > 0
        ):
            new_tts[key] = entry
            preserved.append(idx)
        else:
            invalidated.append(idx)

    changed = len(invalidated) > 0 or len(existing_tts) != len(new_tts)
    cp["tts_scenes"] = new_tts
    if changed:
        blank = default_checkpoint()
        cp["audio_mix"] = blank["audio_mix"]
        cp["render"] = blank["render"]
        cp["metadata"] = blank["metadata"]

    save_checkpoint(job_dir, cp)
    return {
        "preserved": preserved,
        "invalidated": invalidated,
        "changed": changed,
        "checkpoint": cp,
    }


def summarize_checkpoint(
    job_dir: str,
    total_scenes: int = 0,
    publish_results: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Retorna resumo enxuto das 6 etapas do stepper para renderização rápida na UI."""
    cp = load_checkpoint(job_dir) if (job_dir and os.path.isdir(job_dir)) else default_checkpoint()
    tts_map = cp.get("tts_scenes") or {}
    done_scenes = 0
    err_scenes = 0
    cached_indices: List[int] = []
    for k, entry in tts_map.items():
        if not isinstance(entry, dict):
            continue
        st = str(entry.get("status") or "").lower()
        audio_ok = bool(entry.get("audio_path") and os.path.isfile(entry["audio_path"]) and os.path.getsize(entry["audio_path"]) > 0)
        if st == "done" and audio_ok:
            done_scenes += 1
            try:
                cached_indices.append(int(k))
            except ValueError:
                pass
        elif st == "error":
            err_scenes += 1

    eff_total = max(int(total_scenes or 0), len(tts_map))
    if err_scenes > 0:
        tts_status = "error"
    elif eff_total > 0 and done_scenes >= eff_total:
        tts_status = "done"
    elif done_scenes > 0:
        tts_status = "partial"
    else:
        tts_status = "pending"

    pub_map = publish_results if publish_results is not None else (cp.get("publish") or {})
    if not pub_map:
        pub_status = "pending"
    else:
        statuses = [str(v.get("status") or "").lower() for v in pub_map.values() if isinstance(v, dict)]
        if statuses and all(s in {"publicado", "agendado", "rascunho", "pacote_pronto"} for s in statuses):
            pub_status = "done"
        elif any(s == "erro" for s in statuses):
            pub_status = "error"
        elif any(s in {"publicado", "agendado", "rascunho", "pacote_pronto", "simulado"} for s in statuses):
            pub_status = "partial"
        else:
            pub_status = "pending"

    return {
        "script": cp["script"].get("status", "pending"),
        "tts": tts_status,
        "tts_done_scenes": done_scenes,
        "tts_total_scenes": eff_total,
        "tts_cached_indices": sorted(cached_indices),
        "audio_mix": cp["audio_mix"].get("status", "pending"),
        "render": cp["render"].get("status", "pending"),
        "metadata": cp["metadata"].get("status", "pending"),
        "publish": pub_status,
        "guard_report": cp["script"].get("guard_report") or {},
        "updated_at": cp.get("updated_at") or "",
    }
