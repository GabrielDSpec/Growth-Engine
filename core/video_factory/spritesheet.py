"""Montador automático de Spritesheet / Tileset (padrão PZ 2x) usando Pillow no `.venv`.

Gera na pasta do lote (`C:\\VideoFactoryRender\\iso_sprites\\<batch>`):
- `sheet.png`: tileset/spritesheet transparente em grade (padrão 8 colunas × células 128×256)
- `atlas.json`: metadados ordenados com coordenadas e offsets (`offX`, `offY`, `origW`, `origH`)
- `contact_sheet.png`: grade com fundo escuro sutil, bordas e rótulos `<DIR>/f<NN>`
"""

import json
import math
import os
import re
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont  # type: ignore

from core.video_factory.storage import DEFAULT_RENDER_DIR

DEFAULT_ISO_SPRITES_ROOT = os.path.join(DEFAULT_RENDER_DIR, "iso_sprites")
DEFAULT_CELL_WIDTH = 128
DEFAULT_CELL_HEIGHT = 256
DEFAULT_COLUMNS = 8
ALLOWED_ISO_FILE_EXTENSIONS = {".png", ".json"}
_IGNORED_PNGS = {"sheet.png", "contact_sheet.png"}
_DIR_ORDER = {"S": 0, "SW": 1, "W": 2, "NW": 3, "N": 4, "NE": 5, "E": 6, "SE": 7}
_FILENAME_META_RE = re.compile(r"^(?P<name>.+?)_(?P<dir>SW|NW|NE|SE|S|W|N|E)(?:_f(?P<frame>\d+))?\.png$", re.IGNORECASE)


def get_iso_sprites_root() -> str:
    raw = os.environ.get("VF_ISO_SPRITES_DIR")
    root = str(raw).strip().strip('"') if raw else DEFAULT_ISO_SPRITES_ROOT
    os.makedirs(root, exist_ok=True)
    return root


def sanitize_batch_name(batch: str) -> str:
    raw = str(batch or "").strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw or "\x00" in raw:
        raise ValueError("Nome de lote inválido.")
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw).strip("_")
    if not safe:
        raise ValueError("Nome de lote inválido.")
    return safe[:64]


def resolve_safe_iso_batch_dir(batch: str) -> str:
    safe_batch = sanitize_batch_name(batch)
    root_real = os.path.realpath(get_iso_sprites_root())
    target = os.path.realpath(os.path.join(root_real, safe_batch))
    if os.path.commonpath([target, root_real]) != root_real or target == root_real:
        raise ValueError("Acesso fora da pasta de sprites isométricos bloqueado.")
    return target


def resolve_safe_iso_file(batch: str, filename: str) -> str:
    raw_name = str(filename or "").strip()
    if not raw_name or "/" in raw_name or "\\" in raw_name or ".." in raw_name or "\x00" in raw_name:
        raise ValueError("Nome de arquivo inválido.")
    ext = os.path.splitext(raw_name)[1].lower()
    if ext not in ALLOWED_ISO_FILE_EXTENSIONS:
        raise ValueError(f"Extensão de arquivo não permitida ({ext or 'sem extensão'}).")
    batch_dir = resolve_safe_iso_batch_dir(batch)
    target = os.path.realpath(os.path.join(batch_dir, os.path.basename(raw_name)))
    if os.path.commonpath([target, batch_dir]) != batch_dir or target == batch_dir:
        raise ValueError("Tentativa de acesso fora do lote bloqueada.")
    return target


def _load_entries_from_batch(batch_dir: str) -> List[Dict[str, Any]]:
    manifest_path = os.path.join(batch_dir, "manifest.json")
    entries: List[Dict[str, Any]] = []

    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError):
            manifest = []
        if isinstance(manifest, list):
            for item in manifest:
                if not isinstance(item, dict):
                    continue
                item_entries = item.get("entries")
                if isinstance(item_entries, list) and item_entries:
                    for ent in item_entries:
                        if not isinstance(ent, dict):
                            continue
                        fname = os.path.basename(str(ent.get("file") or ent.get("path") or ""))
                        fpath = os.path.join(batch_dir, fname)
                        if fname and fname.lower() not in _IGNORED_PNGS and os.path.isfile(fpath):
                            entries.append(
                                {
                                    "name": str(ent.get("name") or item.get("name") or os.path.splitext(fname)[0]),
                                    "file": fname,
                                    "path": fpath,
                                    "direction": str(ent.get("direction") or "").upper(),
                                    "frame": int(ent.get("frame") or 1),
                                    "offX": int(ent.get("offX") or 0),
                                    "offY": int(ent.get("offY") or 0),
                                    "origW": int(ent.get("origW") or item.get("origW") or 0),
                                    "origH": int(ent.get("origH") or item.get("origH") or 0),
                                }
                            )
                elif isinstance(item.get("files"), dict):
                    for d_key, raw_path in item["files"].items():
                        fname = os.path.basename(str(raw_path or ""))
                        fpath = os.path.join(batch_dir, fname)
                        if fname and fname.lower() not in _IGNORED_PNGS and os.path.isfile(fpath):
                            entries.append(
                                {
                                    "name": str(item.get("name") or os.path.splitext(fname)[0]),
                                    "file": fname,
                                    "path": fpath,
                                    "direction": str(d_key).upper(),
                                    "frame": 1,
                                    "offX": 0,
                                    "offY": 0,
                                    "origW": int(item.get("origW") or 0),
                                    "origH": int(item.get("origH") or 0),
                                }
                            )

    if entries:
        return entries

    # Fallback: varre arquivos PNG presentes na pasta do lote
    fallback_items: List[Dict[str, Any]] = []
    for fname in sorted(os.listdir(batch_dir)):
        low = fname.lower()
        if not low.endswith(".png") or low in _IGNORED_PNGS:
            continue
        fpath = os.path.join(batch_dir, fname)
        if not os.path.isfile(fpath):
            continue
        m = _FILENAME_META_RE.match(fname)
        if m:
            name = m.group("name")
            direction = m.group("dir").upper()
            frame = int(m.group("frame") or 1)
        else:
            name = os.path.splitext(fname)[0]
            direction = ""
            frame = 1
        fallback_items.append(
            {
                "name": name,
                "file": fname,
                "path": fpath,
                "direction": direction,
                "frame": frame,
                "offX": 0,
                "offY": 0,
                "origW": 0,
                "origH": 0,
            }
        )

    fallback_items.sort(
        key=lambda e: (e["name"].lower(), _DIR_ORDER.get(e["direction"], 99), e["frame"], e["file"].lower())
    )
    return fallback_items


def build_spritesheet(
    batch_dir: str,
    cell_width: int = DEFAULT_CELL_WIDTH,
    cell_height: int = DEFAULT_CELL_HEIGHT,
    columns: int = DEFAULT_COLUMNS,
    padding: int = 4,
    batch_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Monta `sheet.png`, `atlas.json` e `contact_sheet.png` em uma pasta de lote existente."""
    if not batch_dir or not os.path.isdir(batch_dir):
        raise ValueError("Pasta do lote de sprites não encontrada.")
    cw = int(cell_width)
    ch = int(cell_height)
    cols = int(columns)
    pad = max(0, int(padding))
    if cw < 16 or ch < 16:
        raise ValueError("Dimensões da célula devem ser no mínimo 16×16 pixels.")
    if cols < 1:
        raise ValueError("Número de colunas deve ser no mínimo 1.")
    if pad * 2 >= cw or pad * 2 >= ch:
        pad = 0

    entries = _load_entries_from_batch(batch_dir)
    if not entries:
        raise ValueError("Nenhum sprite PNG encontrado no lote para montar o spritesheet.")

    loaded_images: List[Image.Image] = []
    try:
        for ent in entries:
            with Image.open(ent["path"]) as raw_img:
                loaded_images.append(raw_img.convert("RGBA"))

        max_w = max(1, max(im.width for im in loaded_images))
        max_h = max(1, max(im.height for im in loaded_images))
        avail_w = max(1, cw - 2 * pad)
        avail_h = max(1, ch - 2 * pad)
        scale = min(avail_w / float(max_w), avail_h / float(max_h))

        rows = int(math.ceil(len(entries) / float(cols)))
        sheet_w = cols * cw
        sheet_h = rows * ch

        sheet = Image.new("RGBA", (sheet_w, sheet_h), (0, 0, 0, 0))
        contact = Image.new("RGBA", (sheet_w, sheet_h), (18, 24, 32, 255))
        draw = ImageDraw.Draw(contact)
        font = ImageFont.load_default()

        has_animated_frames = any(int(ent.get("frame") or 1) > 1 for ent in entries)
        atlas_sprites: List[Dict[str, Any]] = []

        for idx, (ent, img) in enumerate(zip(entries, loaded_images)):
            col = idx % cols
            row = idx // cols
            cell_x = col * cw
            cell_y = row * ch

            new_w = max(1, min(avail_w, int(round(img.width * scale))))
            new_h = max(1, min(avail_h, int(round(img.height * scale))))
            resized = img.resize((new_w, new_h), Image.Resampling.NEAREST)

            # Centraliza horizontalmente e alinha pela base da célula
            dest_x = cell_x + (cw - new_w) // 2
            dest_y = cell_y + ch - pad - new_h
            sheet.paste(resized, (dest_x, dest_y), resized)

            # Folha de contato com fundo escuro sutil, borda e rótulo legível
            draw.rectangle(
                [cell_x + 1, cell_y + 1, cell_x + cw - 2, cell_y + ch - 2],
                fill=(26, 34, 46, 255),
                outline=(71, 85, 105, 220),
                width=1,
            )
            contact.paste(resized, (dest_x, dest_y), resized)

            dir_lbl = ent.get("direction") or "?"
            frame_num = int(ent.get("frame") or 1)
            label = f"{dir_lbl}/f{frame_num:02d}" if has_animated_frames else f"{dir_lbl}"
            text_x = cell_x + 6
            text_y = cell_y + 5
            draw.rectangle([text_x - 2, text_y - 1, text_x + len(label) * 7 + 4, text_y + 13], fill=(15, 23, 42, 210))
            draw.text((text_x, text_y), label, fill=(226, 232, 240, 255), font=font)

            orig_w = int(ent.get("origW") or img.width)
            orig_h = int(ent.get("origH") or img.height)
            atlas_sprites.append(
                {
                    "name": ent["name"],
                    "file": ent["file"],
                    "direction": dir_lbl if dir_lbl != "?" else "",
                    "frame": frame_num,
                    "col": col,
                    "row": row,
                    "x": cell_x,
                    "y": cell_y,
                    "w": cw,
                    "h": ch,
                    "offX": int(ent.get("offX") or 0),
                    "offY": int(ent.get("offY") or 0),
                    "origW": orig_w,
                    "origH": orig_h,
                }
            )

        sheet_path = os.path.join(batch_dir, "sheet.png")
        contact_path = os.path.join(batch_dir, "contact_sheet.png")
        atlas_path = os.path.join(batch_dir, "atlas.json")
        sheet.save(sheet_path, format="PNG")
        contact.save(contact_path, format="PNG")

        eff_batch = batch_name or os.path.basename(os.path.normpath(batch_dir))
        atlas = {
            "batch": eff_batch,
            "columns": cols,
            "rows": rows,
            "cell_width": cw,
            "cell_height": ch,
            "sheet_width": sheet_w,
            "sheet_height": sheet_h,
            "scale_factor": round(scale, 6),
            "count": len(atlas_sprites),
            "sheet_file": "sheet.png",
            "contact_sheet_file": "contact_sheet.png",
            "sprites": atlas_sprites,
        }
        tmp_atlas = f"{atlas_path}.tmp"
        with open(tmp_atlas, "w", encoding="utf-8") as handle:
            json.dump(atlas, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_atlas, atlas_path)

        return {
            "batch": eff_batch,
            "sheet_path": sheet_path,
            "contact_sheet_path": contact_path,
            "atlas_path": atlas_path,
            "sheet_width": sheet_w,
            "sheet_height": sheet_h,
            "columns": cols,
            "rows": rows,
            "cell_width": cw,
            "cell_height": ch,
            "count": len(atlas_sprites),
            "atlas": atlas,
        }
    finally:
        for im in loaded_images:
            im.close()
