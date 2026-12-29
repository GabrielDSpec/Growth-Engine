"""Extrator e catalogador somente leitura dos efeitos sonoros oficiais do Project Zomboid.

Estratégia híbrida segura:
- Indexa os arquivos soltos `.ogg`/`.wav` de `media\\sound\\` (deduplicando por stem,
  preferindo `.ogg` nativo).
- Analisa bancos FMOD `media\\sound\\banks\\*.bank` (ignorando `*Music*.bank` para nunca
  extrair trilhas musicais longas/com copyright) via parser binário `FSB5`:
  * Registra metadados e nomes da `nameTable`;
  * Extrai e converte samples de codecs `FSB5` suportados pelo `ffmpeg`
    (`mode in {1, 2, 3, 4, 5, 11, 12}`), ignorando silenciosamente `mode == 15`
    (Vorbis FMOD proprietário sem cabeçalho de setup) sem travar.
- Converte todos os sons selecionados para `.ogg` leves em
  `I:\\PZ-Assets-Blender\\pz_sounds_cache\\extracted\\<categoria>\\<stem>.ogg`,
  valida duração real via `ffprobe` e grava `pz_sounds_catalog.json` atomicamente.
"""

from datetime import datetime, timezone
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.media_tools import localizar_ferramentas
from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir

CATALOG_VERSION = "1.0"
CACHE_SUBDIR = "pz_sounds_cache"
CATALOG_FILENAME = "pz_sounds_catalog.json"

PZ_SOUND_CATEGORIES: Tuple[str, ...] = (
    "pz_zombie",
    "pz_jumpscare",
    "pz_fire",
    "pz_window_door",
    "pz_loot_item",
    "pz_footstep",
    "pz_ui",
    "pz_rain_ambience",
)

PUNCTUAL_PZ_CATEGORIES = {
    "pz_zombie",
    "pz_jumpscare",
    "pz_window_door",
    "pz_loot_item",
    "pz_footstep",
    "pz_ui",
}

FSB5_SUPPORTED_FFMPEG_MODES = {1, 2, 3, 4, 5, 11, 12}

_EXCLUDED_TOKENS = (
    "firearm",
    "pistol",
    "rifle",
    "shotgun",
    "revolver",
    "9mm",
    "stormy",
    "bullet",
    "gun",
    "engine",
    "jeep",
    "truck",
    "newsreader",
    "radio_speech",
    "beingeaten",
    "maledeath",
    "femaledeath",
    "death_",
    "zombie_death",
    "music",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_pz_sounds_cache_dir(cache_dir: Optional[str] = None) -> str:
    base = get_pz_cache_dir(cache_dir)
    out = os.path.join(base, CACHE_SUBDIR)
    os.makedirs(out, exist_ok=True)
    return out


def get_pz_sounds_catalog_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_sounds_cache_dir(cache_dir), CATALOG_FILENAME)


def _safe_stem(raw_name: str) -> str:
    base = os.path.splitext(os.path.basename(str(raw_name or "")))[0]
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", base).strip("_-")
    return cleaned[:64] or "pz_sound"


def classify_pz_sound_name(name: str) -> Optional[str]:
    """Classifica um nome/caminho de áudio do Project Zomboid em uma das 8 categorias."""
    raw = str(name or "").replace("\\", "/").strip().lower()
    if not raw:
        return None
    if raw.startswith(("car/", "newcar/", "vehicles/")):
        return None
    stem = os.path.splitext(os.path.basename(raw))[0].lower()
    if any(tok in raw for tok in _EXCLUDED_TOKENS):
        return None

    # 1. Chuva / ambiente
    if any(
        tok in stem
        for tok in (
            "heavyrainfall",
            "heavyrain",
            "ambientoutsideheavyrain",
            "ambientoutsidelightrainwoods",
            "ambientoutsiderainwindthunder",
            "ambientinsidewindrain",
        )
    ) or stem in ("rain", "lightrain", "rain_loop"):
        return "pz_rain_ambience"

    # 2. UI / cliques curtos
    if any(tok in stem for tok in ("pz_switch", "lightswitch", "singlebeep", "multiplebeep", "ui_", "button", "menu_")):
        return "pz_ui"

    # 3. Jumpscare / sting / alerta tenso
    if any(
        tok in stem
        for tok in (
            "jumpscare",
            "surprise",
            "sting",
            "scare",
            "horror_hit",
            "heart",
            "burgalarmbeep",
            "firealarm",
            "thumpdistant",
            "thumpa",
        )
    ) or re.match(r"^thump[1-6]$", stem):
        return "pz_jumpscare"

    # 4. Passos
    if any(tok in stem for tok in ("footstep", "woodfoot", "grassfoot", "player_fs", "walkonbrokenglass")):
        return "pz_footstep"

    # 5. Zumbis (exceto morte/comer/passos já filtrados)
    if any(tok in stem for tok in ("zombie", "fzombie", "zed", "groan", "bite")):
        if "eating" in stem or "step" in stem:
            return None
        return "pz_zombie"

    # 6. Fogo / fogueira / faísca
    if any(tok in stem for tok in ("pz_fire", "campfire", "placeingcampfire", "flame", "burn", "match", "lighter", "spark", "sizzle", "fire_01")):
        return "pz_fire"

    # 7. Janela / porta / vidro
    if any(
        tok in stem
        for tok in (
            "window",
            "door",
            "brokenglass",
            "smashwindow",
            "wooddoorcreaks",
            "lockdoor",
            "unlockdoor",
            "breakdoor",
            "chopdoor",
        )
    ):
        return "pz_window_door"

    # 8. Loot / itens / mochila / água / comida
    if any(
        tok in stem
        for tok in (
            "openbag",
            "closebag",
            "putinbag",
            "loot",
            "rummage",
            "getwater",
            "drinking",
            "eating",
            "clothesripping",
            "canned",
            "bandage",
            "choptree",
        )
    ):
        return "pz_loot_item"

    return None


def parse_fsb5_bank(bank_path: str, max_samples_meta: int = 50000) -> List[Dict[str, Any]]:
    """Analisa cabeçalhos `FSB5` dentro de um `.bank` FMOD (somente leitura, sem carregar todo o data em RAM)."""
    if not bank_path or not os.path.isfile(bank_path):
        return []
    if "music" in os.path.basename(bank_path).lower():
        return []

    file_size = os.path.getsize(bank_path)
    blocks: List[Dict[str, Any]] = []
    chunk_size = 4 * 1024 * 1024
    overlap = 64

    offsets: List[int] = []
    with open(bank_path, "rb") as fh:
        base = 0
        tail = b""
        while base < file_size:
            buf = fh.read(chunk_size)
            if not buf:
                break
            hay = tail + buf
            start_off = base - len(tail)
            pos = 0
            while True:
                idx = hay.find(b"FSB5", pos)
                if idx < 0:
                    break
                abs_off = start_off + idx
                if not offsets or abs_off > offsets[-1]:
                    offsets.append(abs_off)
                pos = idx + 4
            tail = hay[-overlap:] if len(hay) >= overlap else hay
            base += len(buf)

        for off in offsets:
            if off + 60 > file_size:
                continue
            fh.seek(off)
            hdr = fh.read(60)
            if len(hdr) < 60:
                continue
            magic, ver, num_s, sh_sz, nt_sz, d_sz, mode = struct.unpack_from("<4sIIIIII", hdr, 0)
            if magic != b"FSB5" or ver not in (0, 1) or not (0 < num_s <= max_samples_meta):
                continue
            if off + 60 + sh_sz + nt_sz + d_sz > file_size:
                continue

            sh_bytes = fh.read(sh_sz)
            nt_bytes = fh.read(nt_sz)
            if len(sh_bytes) < sh_sz or len(nt_bytes) < nt_sz:
                continue

            names: List[str] = []
            if nt_sz >= 4 * num_s:
                for i in range(num_s):
                    n_off = struct.unpack_from("<I", nt_bytes, i * 4)[0]
                    if n_off < nt_sz:
                        end_z = nt_bytes.find(b"\x00", n_off)
                        if end_z > n_off:
                            names.append(nt_bytes[n_off:end_z].decode("utf-8", "ignore"))
                            continue
                    names.append(f"sample_{i}")
            else:
                names = [f"sample_{i}" for i in range(num_s)]

            pos = 0
            samples: List[Dict[str, Any]] = []
            parse_ok = True
            for i in range(num_s):
                if pos + 8 > len(sh_bytes):
                    parse_ok = False
                    break
                val = struct.unpack_from("<Q", sh_bytes, pos)[0]
                pos += 8
                has_next = val & 1
                raw_off_28 = (val >> 6) & 0x0FFFFFFF
                num_pcm = (val >> 34) & 0x3FFFFFFF
                extra = bytearray()
                while has_next:
                    if pos + 4 > len(sh_bytes):
                        parse_ok = False
                        break
                    ch_hdr = struct.unpack_from("<I", sh_bytes, pos)[0]
                    pos += 4
                    has_next = ch_hdr & 1
                    ch_len = (ch_hdr >> 1) & 0xFFFFFF
                    if pos + ch_len > len(sh_bytes):
                        parse_ok = False
                        break
                    extra += struct.pack("<I", ch_hdr) + sh_bytes[pos:pos + ch_len]
                    pos += ch_len
                if not parse_ok:
                    break
                samples.append(
                    {
                        "index": i,
                        "name": names[i],
                        "raw_header": val,
                        "raw_off_28": raw_off_28,
                        "num_pcm": num_pcm,
                        "extra_chunks": bytes(extra),
                    }
                )
            if not samples:
                continue

            last_off = samples[-1]["raw_off_28"]
            stride = 16 if abs(last_off * 16 - d_sz) <= abs(last_off * 32 - d_sz) else 32
            data_start = off + 60 + sh_sz + nt_sz
            for i, sm in enumerate(samples):
                s_start = sm["raw_off_28"] * stride
                s_end = samples[i + 1]["raw_off_28"] * stride if (i + 1 < len(samples)) else d_sz
                sm["data_offset"] = s_start
                sm["data_length"] = max(0, s_end - s_start)

            blocks.append(
                {
                    "bank_path": bank_path,
                    "offset": off,
                    "version": ver,
                    "mode": mode,
                    "hdr_tail": hdr[28:60],
                    "data_start": data_start,
                    "data_size": d_sz,
                    "stride": stride,
                    "ffmpeg_supported": mode in FSB5_SUPPORTED_FFMPEG_MODES,
                    "samples": samples,
                }
            )
    return blocks


def slice_fsb5_sample(
    bank_path: str,
    block: Dict[str, Any],
    sample_idx: int,
    out_fsb_path: str,
) -> bool:
    """Reconstrói um arquivo `.fsb` standalone de 1 sample pronto para `ffmpeg`."""
    samples = block.get("samples") or []
    if not (0 <= sample_idx < len(samples)):
        return False
    sm = samples[sample_idx]
    s_off = int(sm.get("data_offset") or 0)
    s_len = int(sm.get("data_length") or 0)
    if s_len <= 0:
        return False

    new_val = int(sm["raw_header"]) & ~(0x0FFFFFFF << 6)
    new_sh = struct.pack("<Q", new_val) + bytes(sm.get("extra_chunks") or b"")
    hdr_tail = bytes(block.get("hdr_tail") or b"\x00" * 32)
    new_hdr = struct.pack(
        "<4sIIIIII",
        b"FSB5",
        int(block.get("version") or 1),
        1,
        len(new_sh),
        0,
        s_len,
        int(block.get("mode") or 0),
    ) + hdr_tail

    with open(bank_path, "rb") as fh:
        fh.seek(int(block["data_start"]) + s_off)
        s_data = fh.read(s_len)
    if len(s_data) != s_len:
        return False

    os.makedirs(os.path.dirname(out_fsb_path), exist_ok=True)
    with open(out_fsb_path, "wb") as out_fh:
        out_fh.write(new_hdr + new_sh + s_data)
    return True


def _probe_duration(ffprobe: Optional[str], path: str) -> float:
    if not ffprobe or not os.path.isfile(path):
        return 0.0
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
        val = float((res.stdout or "").strip())
        return val if val > 0 else 0.0
    except Exception:
        return 0.0


def _convert_to_ogg(
    ffmpeg: Optional[str],
    src_path: str,
    dest_ogg: str,
    max_duration_sec: Optional[float] = None,
) -> bool:
    if not src_path or not os.path.isfile(src_path):
        return False
    os.makedirs(os.path.dirname(dest_ogg), exist_ok=True)
    ext = os.path.splitext(src_path)[1].lower()
    if ext == ".ogg" and max_duration_sec is None:
        if os.path.abspath(src_path) != os.path.abspath(dest_ogg):
            shutil.copy2(src_path, dest_ogg)
        return os.path.isfile(dest_ogg) and os.path.getsize(dest_ogg) > 0
    if not ffmpeg:
        return False
    cmd = [ffmpeg, "-y", "-i", src_path]
    if max_duration_sec is not None and max_duration_sec > 0:
        cmd.extend(["-t", f"{max_duration_sec:.2f}"])
    cmd.extend(["-vn", "-c:a", "libvorbis", "-q:a", "3", dest_ogg])
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
    return res.returncode == 0 and os.path.isfile(dest_ogg) and os.path.getsize(dest_ogg) > 0


def _duration_allowed(category: str, duration_sec: float) -> bool:
    if duration_sec <= 0.05:
        return False
    if category == "pz_rain_ambience":
        return 3.0 <= duration_sec <= 15.0
    if category == "pz_fire":
        return 0.05 < duration_sec <= 15.0
    return 0.05 < duration_sec <= 2.5


def _write_json_atomic(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_pz_sound_catalog(cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """Lê `pz_sounds_catalog.json` do cache sem tocar na pasta da Steam."""
    cat_path = get_pz_sounds_catalog_path(cache_dir)
    empty: Dict[str, Any] = {
        "version": CATALOG_VERSION,
        "exists": False,
        "catalog_path": cat_path,
        "cache_dir": os.path.dirname(cat_path),
        "total": 0,
        "counts": {c: 0 for c in PZ_SOUND_CATEGORIES},
        "fsb5_samples_indexed": 0,
        "categories": {c: [] for c in PZ_SOUND_CATEGORIES},
    }
    if not os.path.isfile(cat_path):
        return empty
    try:
        with open(cat_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return empty
    except (OSError, ValueError):
        return empty
    cats = data.get("categories") if isinstance(data.get("categories"), dict) else {}
    normalized_cats = {c: list(cats.get(c) or []) for c in PZ_SOUND_CATEGORIES}
    counts = {c: len(normalized_cats[c]) for c in PZ_SOUND_CATEGORIES}
    return {
        **data,
        "exists": True,
        "catalog_path": cat_path,
        "categories": normalized_cats,
        "counts": counts,
        "total": sum(counts.values()),
    }


def build_pz_sound_catalog(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
    max_per_category: int = 18,
) -> Dict[str, Any]:
    """Extrai e cataloga efeitos sonoros oficiais do PZ (somente leitura na Steam)."""
    eff_game = get_pz_game_dir(game_dir)
    sounds_cache_dir = get_pz_sounds_cache_dir(cache_dir)
    extracted_root = os.path.join(sounds_cache_dir, "extracted")
    cat_path = os.path.join(sounds_cache_dir, CATALOG_FILENAME)

    if not force_rebuild and os.path.isfile(cat_path):
        existing = load_pz_sound_catalog(cache_dir)
        if existing.get("exists") and existing.get("version") == CATALOG_VERSION and existing.get("total", 0) > 0:
            return existing

    snd_dir = os.path.join(eff_game, "media", "sound") if eff_game else ""
    if not snd_dir or not os.path.isdir(snd_dir):
        return load_pz_sound_catalog(cache_dir)

    ffmpeg, ffprobe = localizar_ferramentas()
    os.makedirs(extracted_root, exist_ok=True)

    # 1. Indexa arquivos soltos .ogg/.wav deduplicando por stem (prefere .ogg)
    loose_by_stem: Dict[str, Tuple[str, str]] = {}
    for root, _dirs, files in os.walk(snd_dir):
        if "banks" in os.path.relpath(root, snd_dir).lower().split(os.sep):
            continue
        for fname in sorted(files):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in (".ogg", ".wav"):
                continue
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, snd_dir).replace("\\", "/")
            stem_key = os.path.splitext(rel)[0].lower()
            prev = loose_by_stem.get(stem_key)
            if prev is None or (ext == ".ogg" and os.path.splitext(prev[1])[1].lower() != ".ogg"):
                loose_by_stem[stem_key] = (rel, full)

    candidates: Dict[str, List[Tuple[str, str]]] = {c: [] for c in PZ_SOUND_CATEGORIES}
    for rel, full in sorted(loose_by_stem.values()):
        cat = classify_pz_sound_name(rel)
        if cat:
            candidates[cat].append((rel, full))

    categories_out: Dict[str, List[Dict[str, Any]]] = {c: [] for c in PZ_SOUND_CATEGORIES}

    for cat in PZ_SOUND_CATEGORIES:
        cat_out_dir = os.path.join(extracted_root, cat)
        os.makedirs(cat_out_dir, exist_ok=True)
        trim_limit = 12.0 if cat in ("pz_rain_ambience", "pz_fire") else None
        for rel, full in candidates[cat]:
            if len(categories_out[cat]) >= max_per_category:
                break
            stem = _safe_stem(rel)
            dest_ogg = os.path.join(cat_out_dir, f"{stem}.ogg")
            if not (os.path.isfile(dest_ogg) and os.path.getsize(dest_ogg) > 0):
                # Verifica duração prévia para evitar converter arquivos enormes de ambiente sem necessidade
                raw_dur = _probe_duration(ffprobe, full)
                if raw_dur > 0 and raw_dur <= 0.05:
                    continue
                if cat in PUNCTUAL_PZ_CATEGORIES and raw_dur > 2.8:
                    continue
                if cat == "pz_rain_ambience" and 0 < raw_dur < 3.0:
                    continue
                need_trim = trim_limit if (trim_limit is not None and raw_dur > 15.0) else None
                ok = _convert_to_ogg(ffmpeg, full, dest_ogg, max_duration_sec=need_trim)
                if not ok:
                    continue
            dur = _probe_duration(ffprobe, dest_ogg)
            if not _duration_allowed(cat, dur):
                try:
                    os.remove(dest_ogg)
                except OSError:
                    pass
                continue
            categories_out[cat].append(
                {
                    "id": f"{cat}_{stem}",
                    "name": stem,
                    "category": cat,
                    "path": dest_ogg,
                    "source": f"loose:{rel}",
                    "duration_sec": round(dur, 3),
                }
            )

    # 2. Varre bancos FSB5 (ignorando *Music*.bank) e extrai apenas codecs suportados pelo ffmpeg
    fsb5_samples_indexed = 0
    banks_dir = os.path.join(snd_dir, "banks")
    if os.path.isdir(banks_dir):
        for bname in sorted(os.listdir(banks_dir)):
            if not bname.lower().endswith(".bank") or "strings" in bname.lower() or "music" in bname.lower():
                continue
            bpath = os.path.join(banks_dir, bname)
            try:
                blocks = parse_fsb5_bank(bpath)
            except Exception:
                continue
            for blk in blocks:
                samples = blk.get("samples") or []
                fsb5_samples_indexed += len(samples)
                if not blk.get("ffmpeg_supported") or not ffmpeg:
                    continue
                with tempfile.TemporaryDirectory() as td:
                    for sm in samples:
                        cat = classify_pz_sound_name(sm["name"])
                        if not cat or len(categories_out[cat]) >= max_per_category:
                            continue
                        stem = _safe_stem(sm["name"])
                        dest_ogg = os.path.join(extracted_root, cat, f"fsb_{stem}.ogg")
                        if not os.path.isfile(dest_ogg):
                            tmp_fsb = os.path.join(td, f"{stem}.fsb")
                            if not slice_fsb5_sample(bpath, blk, int(sm["index"]), tmp_fsb):
                                continue
                            trim_limit = 12.0 if cat in ("pz_rain_ambience", "pz_fire") else None
                            if not _convert_to_ogg(ffmpeg, tmp_fsb, dest_ogg, max_duration_sec=trim_limit):
                                continue
                        dur = _probe_duration(ffprobe, dest_ogg)
                        if not _duration_allowed(cat, dur):
                            try:
                                os.remove(dest_ogg)
                            except OSError:
                                pass
                            continue
                        categories_out[cat].append(
                            {
                                "id": f"{cat}_fsb_{stem}",
                                "name": stem,
                                "category": cat,
                                "path": dest_ogg,
                                "source": f"fsb5:{bname}/{sm['name']}",
                                "duration_sec": round(dur, 3),
                            }
                        )

    counts = {c: len(categories_out[c]) for c in PZ_SOUND_CATEGORIES}
    payload: Dict[str, Any] = {
        "version": CATALOG_VERSION,
        "updated_at": _utc_now_iso(),
        "game_dir": eff_game,
        "cache_dir": sounds_cache_dir,
        "total": sum(counts.values()),
        "counts": counts,
        "fsb5_samples_indexed": fsb5_samples_indexed,
        "categories": categories_out,
    }
    _write_json_atomic(cat_path, payload)
    return {**payload, "exists": True, "catalog_path": cat_path}
