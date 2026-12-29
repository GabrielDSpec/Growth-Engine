"""Leitor somente leitura de arquivos `.pack` (`PZPK` v1) do Project Zomboid.

Regras de segurança:
- A pasta do jogo (`VF_PZ_GAME_DIR`) é aberta EXCLUSIVAMENTE em modo leitura (`"rb"`).
- Índice leve (`pz_index.json`), PNGs extraídos sob demanda (`tiles_cache/`) e renders de teste
  ficam em `VF_PZ_ASSETS_CACHE_DIR` (`I:\\PZ-Assets-Blender`), fora do repositório e do OneDrive.
- Ignora completamente arquivos `.X` (DirectX) — foca apenas em `.pack` (`PZPK` v1).
"""

import io
import json
import os
import re
import struct
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image  # type: ignore

DEFAULT_PZ_GAME_DIR = r"I:\SteamLibrary\steamapps\common\ProjectZomboid"
DEFAULT_PZ_CACHE_DIR = r"I:\PZ-Assets-Blender"
DEFAULT_PACK_FILES = ("Tiles2x.floor.pack", "Tiles2x.pack", "Overlays2x.pack")
PZPK_MAGIC = b"PZPK"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
INDEX_FILENAME = "pz_index.json"
INDEX_VERSION = 2
_TILEDEF_REL_PATH = os.path.join("media", "tile_definitions", "newtiledefinitions.tiles.txt")
_ROOM_TAG_KEYS = ("livingRoom", "kitchen", "bedroom", "bathroom")


def get_pz_game_dir(game_dir: Optional[str] = None) -> str:
    if game_dir is not None:
        return str(game_dir).strip().strip('"')
    raw = os.environ.get("VF_PZ_GAME_DIR")
    return str(raw).strip().strip('"') if raw is not None else DEFAULT_PZ_GAME_DIR


def get_pz_cache_dir(cache_dir: Optional[str] = None) -> str:
    if cache_dir is not None:
        raw = str(cache_dir).strip().strip('"')
    else:
        env_val = os.environ.get("VF_PZ_ASSETS_CACHE_DIR")
        raw = str(env_val).strip().strip('"') if env_val else DEFAULT_PZ_CACHE_DIR
    return raw or DEFAULT_PZ_CACHE_DIR


def _get_texturepacks_dir(game_dir: Optional[str] = None) -> str:
    base = get_pz_game_dir(game_dir)
    if not base:
        return ""
    if os.path.basename(os.path.normpath(base)).lower() == "texturepacks":
        return base
    return os.path.join(base, "media", "texturepacks")


def _safe_sprite_filename(name: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(name or "").strip()).strip("._")
    return (safe or "tile")[:120] + ".png"


def categorize_tile_name(name: str) -> str:
    low = str(name or "").strip().lower()
    if low.startswith(("floors_", "floor_", "blends_natural_")):
        return "floors"
    if low.startswith(("street_", "blends_street_")):
        return "street"
    if low.startswith(("walls_", "fencing_")):
        return "walls"
    if low.startswith(("furniture_", "seating_", "storage_")):
        return "furniture"
    if low.startswith(("appliances_", "fixtures_")):
        return "appliances"
    if low.startswith(("vegetation_", "e_newgrass_", "d_plants_")):
        return "vegetation"
    return "other"


def _read_int32(handle) -> int:
    raw = handle.read(4)
    if len(raw) != 4:
        raise ValueError("Arquivo .pack truncado ao ler int32.")
    return struct.unpack("<i", raw)[0]


def _read_lp_string(handle) -> str:
    length = _read_int32(handle)
    if length < 0 or length > 4096:
        raise ValueError(f"Tamanho de string inválido no .pack: {length}")
    raw = handle.read(length)
    if len(raw) != length:
        raise ValueError("Arquivo .pack truncado ao ler string.")
    return raw.decode("utf-8", "replace")


def parse_pzpk_v1_pack(pack_path: str) -> Dict[str, Any]:
    """Lê apenas os metadados e offsets PNG de um `.pack` (`PZPK` v1) em modo somente leitura."""
    if not pack_path or not os.path.isfile(pack_path):
        raise FileNotFoundError(f"Arquivo .pack não encontrado: {pack_path}")

    file_size = os.path.getsize(pack_path)
    pack_filename = os.path.basename(pack_path)
    pages: List[Dict[str, Any]] = []
    sprites: Dict[str, Dict[str, Any]] = {}

    with open(pack_path, "rb") as handle:
        magic = handle.read(4)
        if magic != PZPK_MAGIC:
            raise ValueError(f"Assinatura inválida em {pack_filename}: esperado PZPK, encontrado {magic!r}.")
        version = _read_int32(handle)
        if version != 1:
            raise ValueError(f"Versão PZPK não suportada em {pack_filename}: {version} (esperado 1).")
        num_pages = _read_int32(handle)
        if num_pages < 0 or num_pages > 10000:
            raise ValueError(f"Número de páginas inválido em {pack_filename}: {num_pages}")

        for page_index in range(num_pages):
            page_name = _read_lp_string(handle)
            num_entries = _read_int32(handle)
            mask = _read_int32(handle)
            if num_entries < 0 or num_entries > 100000:
                raise ValueError(f"Número de entradas inválido na página '{page_name}': {num_entries}")

            for _ in range(num_entries):
                sprite_name = _read_lp_string(handle)
                raw_rect = handle.read(32)
                if len(raw_rect) != 32:
                    raise ValueError(f"Entrada '{sprite_name}' truncada em {pack_filename}.")
                x, y, w, h, off_x, off_y, orig_w, orig_h = struct.unpack("<8i", raw_rect)
                sprites[sprite_name] = {
                    "pack_file": pack_filename,
                    "page_index": page_index,
                    "page_name": page_name,
                    "x": int(x),
                    "y": int(y),
                    "w": int(w),
                    "h": int(h),
                    "offX": int(off_x),
                    "offY": int(off_y),
                    "origW": int(orig_w),
                    "origH": int(orig_h),
                    "category": categorize_tile_name(sprite_name),
                }

            png_len = _read_int32(handle)
            png_offset = handle.tell()
            if png_len <= 16 or png_offset + png_len > file_size:
                raise ValueError(f"Payload PNG inválido na página '{page_name}' ({png_len} bytes).")

            head = handle.read(8)
            if head != PNG_MAGIC:
                raise ValueError(f"Assinatura PNG ausente na página '{page_name}' de {pack_filename}.")

            tail_len = min(16, png_len)
            handle.seek(png_offset + png_len - tail_len, os.SEEK_SET)
            tail = handle.read(tail_len)
            if b"IEND" not in tail:
                raise ValueError(f"Bloco IEND ausente no PNG da página '{page_name}' de {pack_filename}.")

            handle.seek(png_offset + png_len, os.SEEK_SET)
            pages.append(
                {
                    "page_index": page_index,
                    "page_name": page_name,
                    "mask": int(mask),
                    "entries_count": int(num_entries),
                    "png_offset": int(png_offset),
                    "png_len": int(png_len),
                }
            )

    stat = os.stat(pack_path)
    return {
        "pack_file": pack_filename,
        "size": int(stat.st_size),
        "mtime": int(stat.st_mtime),
        "pages": pages,
        "sprites": sprites,
    }


def _index_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_cache_dir(cache_dir), INDEX_FILENAME)


def _write_json_atomic(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
        handle.flush()
    os.replace(tmp_path, path)


def _pack_signatures(texturepacks_dir: str, pack_files: Sequence[str]) -> Dict[str, Dict[str, int]]:
    sigs: Dict[str, Dict[str, int]] = {}
    for fname in pack_files:
        fpath = os.path.join(texturepacks_dir, fname)
        if os.path.isfile(fpath):
            st = os.stat(fpath)
            sigs[fname] = {"size": int(st.st_size), "mtime": int(st.st_mtime)}
    return sigs


def _tiledef_signature(game_dir: str) -> Dict[str, int]:
    path = os.path.join(game_dir, _TILEDEF_REL_PATH)
    if not path or not os.path.isfile(path):
        return {}
    try:
        st = os.stat(path)
        return {"size": int(st.st_size), "mtime": int(st.st_mtime)}
    except OSError:
        return {}


def _parse_tile_definitions_streaming(game_dir: str, allowed_sprites: set) -> Dict[str, Dict[str, Any]]:
    """Lê `newtiledefinitions.tiles.txt` em streaming e extrai metadados só de tiles presentes no índice."""
    path = os.path.join(game_dir, _TILEDEF_REL_PATH)
    if not path or not os.path.isfile(path) or not allowed_sprites:
        return {}

    result: Dict[str, Dict[str, Any]] = {}
    cur_file = ""
    cur_w = 8
    cur_tile: Optional[Dict[str, str]] = None

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            s = raw_line.strip()
            if not s or s.startswith("//"):
                continue
            if cur_tile is None:
                if s.startswith("file = "):
                    cur_file = s[7:].strip()
                elif s.startswith("size = "):
                    parts = s[7:].split(",")
                    try:
                        cur_w = max(1, int(parts[0].strip()))
                    except (ValueError, IndexError):
                        cur_w = 8
                elif s == "tile":
                    cur_tile = {}
                continue

            if s == "}":
                xy_raw = cur_tile.get("xy", "")
                if cur_file and "," in xy_raw:
                    try:
                        tx_s, ty_s = xy_raw.split(",", 1)
                        idx = int(ty_s.strip()) * cur_w + int(tx_s.strip())
                        sprite_name = f"{cur_file}_{idx}"
                    except ValueError:
                        sprite_name = ""
                    if sprite_name and sprite_name in allowed_sprites:
                        meta: Dict[str, Any] = {}
                        facing = cur_tile.get("Facing", "").strip().upper()
                        if facing in ("S", "E", "N", "W"):
                            meta["facing"] = facing
                        move_type = cur_tile.get("MoveType", "").strip()
                        if move_type:
                            meta["move_type"] = move_type
                        for side in ("N", "W", "S", "E"):
                            if f"attached{side}" in cur_tile:
                                meta["attached"] = side
                                break
                        sgp_raw = cur_tile.get("SpriteGridPos", "").strip()
                        if "," in sgp_raw:
                            try:
                                dx_s, dy_s = sgp_raw.split(",", 1)
                                meta["sprite_grid_pos"] = [int(dx_s.strip()), int(dy_s.strip())]
                            except ValueError:
                                pass
                        group_name = cur_tile.get("GroupName", "").strip()
                        if group_name:
                            meta["group_name"] = group_name
                        custom_name = cur_tile.get("CustomName", "").strip()
                        if custom_name:
                            meta["custom_name"] = custom_name
                        if "corner" in f"{group_name} {custom_name}".lower():
                            meta["is_corner"] = True
                        room_tags = [rk for rk in _ROOM_TAG_KEYS if rk in cur_tile]
                        container_val = cur_tile.get("container", "").strip().lower()
                        if container_val:
                            room_tags.append(f"container:{container_val}")
                        if room_tags:
                            meta["room_tags"] = room_tags
                        if meta:
                            result[sprite_name] = meta
                cur_tile = None
            elif "=" in s:
                key, val = s.split("=", 1)
                cur_tile[key.strip()] = val.strip()

    return result


def build_or_load_pz_index(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
    pack_files: Sequence[str] = DEFAULT_PACK_FILES,
) -> Dict[str, Any]:
    """Carrega `pz_index.json` se válido ou reconstrói o índice leve somente leitura dos `.pack`."""
    eff_game_dir = get_pz_game_dir(game_dir)
    tex_dir = _get_texturepacks_dir(eff_game_dir)
    eff_cache_dir = get_pz_cache_dir(cache_dir)
    idx_path = _index_path(eff_cache_dir)

    if not tex_dir or not os.path.isdir(tex_dir):
        raise FileNotFoundError(f"Pasta texturepacks do Project Zomboid não encontrada: {tex_dir}")

    current_sigs = _pack_signatures(tex_dir, pack_files)
    current_tdef_sig = _tiledef_signature(eff_game_dir)
    if not current_sigs:
        raise FileNotFoundError(f"Nenhum arquivo .pack esperado encontrado em: {tex_dir}")

    if not force_rebuild and os.path.isfile(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8") as handle:
                existing = json.load(handle)
            if (
                isinstance(existing, dict)
                and existing.get("version") == INDEX_VERSION
                and isinstance(existing.get("sprites"), dict)
                and isinstance(existing.get("packs"), dict)
                and (existing.get("tiledef_sig") or {}) == current_tdef_sig
            ):
                same_packs = set(existing["packs"].keys()) == set(current_sigs.keys())
                if same_packs and all(
                    existing["packs"][k].get("size") == v["size"]
                    and existing["packs"][k].get("mtime") == v["mtime"]
                    for k, v in current_sigs.items()
                ):
                    return existing
        except (OSError, ValueError):
            pass

    packs_meta: Dict[str, Any] = {}
    all_sprites: Dict[str, Dict[str, Any]] = {}
    cat_counts: Counter = Counter()

    for fname in pack_files:
        fpath = os.path.join(tex_dir, fname)
        if not os.path.isfile(fpath):
            continue
        parsed = parse_pzpk_v1_pack(fpath)
        packs_meta[fname] = {
            "size": parsed["size"],
            "mtime": parsed["mtime"],
            "pages": parsed["pages"],
        }
        for s_name, s_meta in parsed["sprites"].items():
            # Prioriza entradas já carregadas de pacotes anteriores apenas se não for overlay
            if s_name not in all_sprites or fname == "Tiles2x.pack":
                all_sprites[s_name] = s_meta

    # Enriquece em streaming somente os tiles realmente presentes nos .pack indexados
    defs_map = _parse_tile_definitions_streaming(eff_game_dir, set(all_sprites.keys()))
    for s_name, s_meta in all_sprites.items():
        s_def = defs_map.get(s_name)
        if s_def:
            s_meta["def"] = s_def

    for s_meta in all_sprites.values():
        cat_counts[s_meta.get("category") or "other"] += 1

    index_obj: Dict[str, Any] = {
        "version": INDEX_VERSION,
        "game_dir": eff_game_dir,
        "texturepacks_dir": tex_dir,
        "tiledef_sig": current_tdef_sig,
        "defs_count": len(defs_map),
        "packs": packs_meta,
        "total_tiles": len(all_sprites),
        "categories": dict(sorted(cat_counts.items())),
        "sprites": all_sprites,
    }
    _write_json_atomic(idx_path, index_obj)
    return index_obj


def _count_cached_tiles(cache_dir: str) -> int:
    tiles_root = os.path.join(cache_dir, "tiles_cache")
    if not os.path.isdir(tiles_root):
        return 0
    total = 0
    for _root, _dirs, files in os.walk(tiles_root):
        for fname in files:
            if fname.lower().endswith(".png"):
                total += 1
    return total


def get_pz_status(game_dir: Optional[str] = None, cache_dir: Optional[str] = None) -> Dict[str, Any]:
    eff_game_dir = get_pz_game_dir(game_dir)
    tex_dir = _get_texturepacks_dir(eff_game_dir)
    eff_cache_dir = get_pz_cache_dir(cache_dir)
    idx_path = _index_path(eff_cache_dir)
    game_detected = bool(tex_dir and os.path.isdir(tex_dir) and any(
        os.path.isfile(os.path.join(tex_dir, pf)) for pf in DEFAULT_PACK_FILES
    ))
    index_exists = os.path.isfile(idx_path) and os.path.getsize(idx_path) > 0
    total_tiles = 0
    categories: Dict[str, int] = {}
    if index_exists:
        try:
            with open(idx_path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            total_tiles = int(loaded.get("total_tiles") or len(loaded.get("sprites") or {}))
            categories = dict(loaded.get("categories") or {})
        except (OSError, ValueError):
            index_exists = False
    # Enriquece status com informações de skins PZ e malhas nativas (import lazy evita ciclo)
    has_pz_rigged_mesh = False
    pz_rigged_meshes: Dict[str, str] = {"male": "", "female": "", "any": ""}
    body_textures_count = 0
    clothes_textures_count = 0
    skin_textures_count = 0
    exported_meshes: List[str] = []
    try:
        from core.video_factory.pz_skin_compositor import (
            detect_pz_rigged_meshes,
            list_exported_base_meshes,
            scan_pz_character_textures,
        )

        pz_rigged_meshes = detect_pz_rigged_meshes()
        has_pz_rigged_mesh = bool(pz_rigged_meshes.get("any"))
        tex_scan = scan_pz_character_textures(game_dir=eff_game_dir)
        body_textures_count = int(tex_scan.get("total_body_textures") or 0)
        clothes_textures_count = int(tex_scan.get("total_clothes_textures") or 0)
        skin_textures_count = body_textures_count + clothes_textures_count
        exported_meshes = list_exported_base_meshes(cache_dir=eff_cache_dir)
    except Exception:
        pass

    has_bip01_rig = False
    native_anims_count = 0
    skinned_clothes_count = 0
    try:
        from core.video_factory.pz_anim_catalog import build_or_load_pz_anim_catalog, count_skinned_clothes

        male_x = os.path.join(eff_game_dir, "media", "models_X", "Skinned", "MaleBody.x") if eff_game_dir else ""
        rig_blend = os.path.join(eff_cache_dir, "rigs_cache", "pz_bip01_male.blend")
        has_bip01_rig = bool((male_x and os.path.isfile(male_x)) or (rig_blend and os.path.isfile(rig_blend)))
        anim_cat = build_or_load_pz_anim_catalog(game_dir=eff_game_dir, cache_dir=eff_cache_dir)
        native_anims_count = int(anim_cat.get("indexed_count") or 0)
        skinned_clothes_count = count_skinned_clothes(game_dir=eff_game_dir)
    except Exception:
        pass

    pz_sounds_count = 0
    try:
        from core.video_factory.pz_sound_catalog import load_pz_sound_catalog

        pz_sounds_count = int(load_pz_sound_catalog(cache_dir=eff_cache_dir).get("total") or 0)
    except Exception:
        pass

    pz_prefabs_count = 0
    try:
        from core.video_factory.pz_map_prefabs import count_cached_prefabs

        pz_prefabs_count = int(count_cached_prefabs(cache_dir=eff_cache_dir))
    except Exception:
        pass

    pz_outfits_count = 0
    try:
        from core.video_factory.pz_outfit_catalog import count_cached_outfits

        pz_outfits_count = int(count_cached_outfits(cache_dir=eff_cache_dir))
    except Exception:
        pass

    return {
        "game_detected": game_detected,
        "game_dir": eff_game_dir,
        "texturepacks_dir": tex_dir,
        "cache_dir": eff_cache_dir,
        "index_exists": index_exists,
        "index_path": idx_path,
        "total_tiles": total_tiles,
        "categories": categories,
        "cached_tiles_count": _count_cached_tiles(eff_cache_dir),
        "has_pz_rigged_mesh": has_pz_rigged_mesh,
        "pz_rigged_meshes": pz_rigged_meshes,
        "body_textures_count": body_textures_count,
        "clothes_textures_count": clothes_textures_count,
        "skin_textures_count": skin_textures_count,
        "exported_meshes": exported_meshes,
        "has_bip01_rig": has_bip01_rig,
        "native_anims_count": native_anims_count,
        "skinned_clothes_count": skinned_clothes_count,
        "pz_sounds_count": pz_sounds_count,
        "pz_prefabs_count": pz_prefabs_count,
        "pz_outfits_count": pz_outfits_count,
    }


def extract_tiles_by_prefixes(
    prefixes: Optional[Sequence[str]] = None,
    tile_names: Optional[Sequence[str]] = None,
    max_per_category: int = 30,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Extrai seletivamente tiles solicitados e recompõe em canvas transparente `origW×origH`."""
    eff_game_dir = get_pz_game_dir(game_dir)
    eff_cache_dir = get_pz_cache_dir(cache_dir)
    idx = index if index is not None else build_or_load_pz_index(game_dir=eff_game_dir, cache_dir=eff_cache_dir)
    tex_dir = str(idx.get("texturepacks_dir") or _get_texturepacks_dir(eff_game_dir))
    sprites_map: Dict[str, Dict[str, Any]] = idx.get("sprites") or {}
    packs_meta: Dict[str, Any] = idx.get("packs") or {}

    selected: Dict[str, Dict[str, Any]] = {}
    for exact in tile_names or ():
        name = str(exact or "").strip()
        if name in sprites_map:
            selected[name] = sprites_map[name]

    if prefixes:
        norm_prefixes = tuple(str(p or "").strip().lower() for p in prefixes if str(p or "").strip())
        cat_picked: Counter = Counter()
        for name in sorted(sprites_map.keys()):
            low = name.lower()
            if not any(low.startswith(p) for p in norm_prefixes):
                continue
            meta = sprites_map[name]
            cat = str(meta.get("category") or "other")
            if max_per_category > 0 and cat_picked[cat] >= max_per_category:
                continue
            selected[name] = meta
            cat_picked[cat] += 1

    tiles_root = os.path.join(eff_cache_dir, "tiles_cache")
    os.makedirs(tiles_root, exist_ok=True)

    result_tiles: Dict[str, str] = {}
    by_category: Dict[str, List[str]] = defaultdict(list)
    to_extract: Dict[Tuple[str, int], List[Tuple[str, Dict[str, Any], str]]] = defaultdict(list)
    cached_count = 0
    extracted_count = 0

    for name, meta in selected.items():
        cat = str(meta.get("category") or "other")
        cat_dir = os.path.join(tiles_root, cat)
        os.makedirs(cat_dir, exist_ok=True)
        out_path = os.path.join(cat_dir, _safe_sprite_filename(name))
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
            result_tiles[name] = out_path
            by_category[cat].append(out_path)
            cached_count += 1
        else:
            key = (str(meta["pack_file"]), int(meta["page_index"]))
            to_extract[key].append((name, meta, out_path))

    # Agrupa por (pack_file, page_index) para abrir cada .pack uma única vez
    by_pack: Dict[str, List[Tuple[int, List[Tuple[str, Dict[str, Any], str]]]]] = defaultdict(list)
    for (pack_file, page_index), group in to_extract.items():
        by_pack[pack_file].append((page_index, group))

    for pack_file, page_groups in by_pack.items():
        pack_path = os.path.join(tex_dir, pack_file)
        if not os.path.isfile(pack_path):
            raise FileNotFoundError(f"Pacote .pack necessário não encontrado: {pack_path}")
        pages_list = (packs_meta.get(pack_file) or {}).get("pages") or []
        page_lookup = {int(pg["page_index"]): pg for pg in pages_list}

        with open(pack_path, "rb") as handle:
            for page_index, group in sorted(page_groups, key=lambda it: it[0]):
                pg = page_lookup.get(page_index)
                if not pg:
                    continue
                handle.seek(int(pg["png_offset"]), os.SEEK_SET)
                png_bytes = handle.read(int(pg["png_len"]))
                if not png_bytes.startswith(PNG_MAGIC) or b"IEND" not in png_bytes[-16:]:
                    raise ValueError(f"PNG corrompido na página {page_index} de {pack_file}.")
                with Image.open(io.BytesIO(png_bytes)) as page_img:
                    rgba_page = page_img.convert("RGBA")
                    for name, meta, out_path in group:
                        x = int(meta["x"])
                        y = int(meta["y"])
                        w = int(meta["w"])
                        h = int(meta["h"])
                        off_x = int(meta["offX"])
                        off_y = int(meta["offY"])
                        orig_w = max(1, int(meta.get("origW") or 128))
                        orig_h = max(1, int(meta.get("origH") or 256))

                        crop_box = (
                            max(0, x),
                            max(0, y),
                            min(rgba_page.width, x + max(1, w)),
                            min(rgba_page.height, y + max(1, h)),
                        )
                        sprite_crop = rgba_page.crop(crop_box)
                        canvas = Image.new("RGBA", (orig_w, orig_h), (0, 0, 0, 0))
                        canvas.paste(sprite_crop, (off_x, off_y), sprite_crop)

                        tmp_png = f"{out_path}.tmp"
                        canvas.save(tmp_png, format="PNG")
                        os.replace(tmp_png, out_path)

                        cat = str(meta.get("category") or "other")
                        result_tiles[name] = out_path
                        by_category[cat].append(out_path)
                        extracted_count += 1

    return {
        "tiles": result_tiles,
        "by_category": dict(by_category),
        "extracted_count": extracted_count,
        "cached_count": cached_count,
    }


def _pick_first_matching(sprites: Dict[str, Dict[str, Any]], preferred: Sequence[str], category: str, predicate=None) -> str:
    for name in preferred:
        if name in sprites:
            return name
    for name in sorted(sprites.keys()):
        meta = sprites[name]
        if meta.get("category") != category:
            continue
        if predicate is None or predicate(meta):
            return name
    return ""


def _pick_many_matching(sprites: Dict[str, Dict[str, Any]], preferred: Sequence[str], category: str, limit: int = 3) -> List[str]:
    chosen: List[str] = []
    for name in preferred:
        if name in sprites and name not in chosen:
            chosen.append(name)
    if len(chosen) < limit:
        for name in sorted(sprites.keys()):
            if name in chosen:
                continue
            if sprites[name].get("category") == category:
                chosen.append(name)
                if len(chosen) >= limit:
                    break
    return chosen


def prepare_diorama_tile_kit(
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Prepara um kit curado de tiles autênticos 128×256 do PZ para o Diorama 2.5D."""
    idx = build_or_load_pz_index(game_dir=game_dir, cache_dir=cache_dir)
    sprites = idx.get("sprites") or {}

    floor_interior = _pick_first_matching(
        sprites,
        ("floors_interior_tilesandwood_01_0", "floors_interior_tilesandwood_01_1"),
        "floors",
    )
    floor_street = _pick_first_matching(
        sprites,
        ("blends_street_01_0", "blends_street_01_96"),
        "street",
    )
    wall_w = _pick_first_matching(
        sprites,
        ("walls_exterior_house_01_0", "walls_interior_house_01_0"),
        "walls",
        predicate=lambda m: int(m.get("offX") or 0) < 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150,
    )
    wall_n = _pick_first_matching(
        sprites,
        ("walls_exterior_house_01_1", "walls_interior_house_01_1"),
        "walls",
        predicate=lambda m: int(m.get("offX") or 0) >= 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150,
    )
    wall_corner = _pick_first_matching(
        sprites,
        ("walls_exterior_house_01_2", "walls_interior_house_01_2"),
        "walls",
        predicate=lambda m: int(m.get("w") or 0) >= 100 and int(m.get("h") or 0) >= 150,
    )
    furniture = _pick_many_matching(
        sprites,
        ("furniture_shelving_01_0", "furniture_seating_indoor_01_0", "furniture_shelving_01_1"),
        "furniture",
        limit=3,
    )
    appliances = _pick_many_matching(
        sprites,
        ("appliances_refrigeration_01_0",),
        "appliances",
        limit=1,
    )
    vegetation = _pick_many_matching(
        sprites,
        ("vegetation_ornamental_01_0", "vegetation_ornamental_01_1"),
        "vegetation",
        limit=2,
    )
    street = _pick_many_matching(
        sprites,
        ("street_decoration_01_0",),
        "street",
        limit=1,
    )

    all_names = [n for n in [floor_interior, floor_street, wall_w, wall_n, wall_corner, *furniture, *appliances, *vegetation, *street] if n]
    extracted = extract_tiles_by_prefixes(
        tile_names=all_names,
        game_dir=game_dir,
        cache_dir=cache_dir,
        index=idx,
    )
    tmap = extracted["tiles"]
    return {
        "floor_interior": tmap.get(floor_interior, ""),
        "floor_street": tmap.get(floor_street, ""),
        "wall_w": tmap.get(wall_w, ""),
        "wall_n": tmap.get(wall_n, ""),
        "wall_corner": tmap.get(wall_corner, ""),
        "furniture": [tmap[n] for n in furniture if n in tmap],
        "appliances": [tmap[n] for n in appliances if n in tmap],
        "vegetation": [tmap[n] for n in vegetation if n in tmap],
        "street": [tmap[n] for n in street if n in tmap],
        "extracted_count": extracted["extracted_count"],
        "cached_count": extracted["cached_count"],
        "total_tiles_indexed": idx.get("total_tiles", 0),
    }
