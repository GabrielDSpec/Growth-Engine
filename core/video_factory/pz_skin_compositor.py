"""Compositor offline de skins reais do Project Zomboid e extrator DirectX ASCII (.X -> .OBJ).

Opera em modo ESTRITAMENTE SOMENTE LEITURA sobre a instalação do jogo
(`I:\\SteamLibrary\\steamapps\\common\\ProjectZomboid`). Todo cache de skins e malhas
exportadas é gravado exclusivamente em `I:\\PZ-Assets-Blender\\` (fora do Git).
"""

import hashlib
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageEnhance, ImageOps

from core.video_factory.pz_pack_reader import get_pz_cache_dir, get_pz_game_dir

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
COMPOSITOR_VERSION = "1.2"
MIN_RIGGED_MESH_BYTES = 10 * 1024
RIGGED_EXTENSIONS = (".fbx", ".glb", ".gltf")

# Animais de fazenda / skeletons presentes em media/textures/Body (especialmente Build 42)
_EXCLUDED_BODY_TOKENS = (
    "bull",
    "cow",
    "calf",
    "chicken",
    "chick",
    "cockerel",
    "hen",
    "pig",
    "boar",
    "sow",
    "piglet",
    "sheep",
    "ram",
    "ewe",
    "lamb",
    "deer",
    "stag",
    "doe",
    "fawn",
    "rat",
    "mouse",
    "raccoon",
    "turkey",
    "rabbit",
    "hare",
    "skeleton",
)

# Subpastas e prefixos de roupa excluídos (mantém apenas vestuário realista de sobrevivência)
_EXCLUDED_CLOTHES_TOKENS = (
    "mask",
    "armband",
    "tail",
    "jewellery",
    "hat",
    "bag",
    "shoes",
    "socks",
    "underwear",
    "bikini",
    "tie",
    "scarf",
    "gloves",
    "straps",
    "belt",
    "chest",
    "crotch",
    "angus",
    "holstein",
    "simmental",
    "bandages",
    "garter",
    "stockings",
    "leggings",
    "garbage",
    "tarp",
    "boxing",
    "croptop",
    "sheepskin",
    "bunny",
    "wedding",
    "spiffo",
    "ghillie",
    "hazmat",
    "apron",
    "bathrobe",
    "boobtube",
    "calf",
    "cow",
    "pig",
    "sheep",
    "deer",
    "hide",
    "dress",
    "skirt",
    "hoodieup",
    "_up",
    "camotree_up",
)

_PRIORITY_SHIRT_TOKENS = ("hoodie", "jacket", "coat", "jumper", "tshirt", "shirt")
_PRIORITY_PANTS_TOKENS = ("trousers", "jeans", "dungarees", "pants")

_SHIRT_DIR_TOKENS = (
    "shirt",
    "tshirt",
    "jacket",
    "hoodie",
    "jumper",
    "vest",
    "longcoat",
    "suitjacket",
)
_PANTS_DIR_TOKENS = (
    "trousers",
    "pants",
    "shorts",
    "dungarees",
    "suittrousers",
)

_FLOAT_TOKEN_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
_MESH_BLOCK_RE = re.compile(r"(?m)^[ \t]*(?!template\b)Mesh\b[^{]*\{")
_UV_BLOCK_RE = re.compile(r"(?m)^[ \t]*(?!template\b)MeshTextureCoords\b[^{]*\{")


def _extract_balanced_block(text: str, open_brace_idx: int) -> Tuple[str, int]:
    """Retorna (conteúdo interno entre `{` e `}`, índice após `}`)."""
    depth = 0
    for i in range(open_brace_idx, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_idx + 1 : i], i + 1
    raise ValueError("Bloco '{...}' desbalanceado no arquivo DirectX .X.")


def _has_token(text_low: str, tokens: Sequence[str]) -> bool:
    return any(tok in text_low for tok in tokens)


def _is_excluded_body_name(name_low: str) -> bool:
    return any(
        re.search(rf"(?:^|[_\-\s]){re.escape(tok)}(?:$|[_\-\d\s\.])", name_low)
        for tok in _EXCLUDED_BODY_TOKENS
    )


def _is_valid_texture_dim(path: str, min_side: int = 64) -> bool:
    try:
        with Image.open(path) as im:
            w, h = im.size
        return w >= min_side and h >= min_side
    except (OSError, ValueError):
        return False


def _pick_preferred_variant(paths: Sequence[str], variant: int, min_side: int = 128) -> Optional[str]:
    """Escolhe deterministicamente uma textura pelo índice `variant`, preferindo >= 128×128."""
    if not paths:
        return None
    n = len(paths)
    start = abs(int(variant)) % n
    for offset in range(n):
        cand = paths[(start + offset) % n]
        if _is_valid_texture_dim(cand, min_side=min_side):
            return cand
    return paths[start]


def scan_pz_character_textures(game_dir: Optional[str] = None) -> Dict[str, Any]:
    """Descobre texturas reais de corpo humano, zumbi, roupas e sangue na instalação do PZ."""
    eff_game_dir = get_pz_game_dir(game_dir)
    tex_root = os.path.join(eff_game_dir, "media", "textures") if eff_game_dir else ""
    body_dir = os.path.join(tex_root, "Body")
    clothes_dir = os.path.join(tex_root, "Clothes")
    blood_dir = os.path.join(tex_root, "BloodTextures")
    body_dmg_dir = os.path.join(tex_root, "BodyDmg")

    human_bodies: List[str] = []
    zombie_bodies: List[str] = []
    shirts: List[str] = []
    pants: List[str] = []
    shoes: List[str] = []
    blood_overlays: List[str] = []
    dirt_overlays: List[str] = []

    if not tex_root or not os.path.isdir(tex_root):
        return {
            "game_detected": False,
            "game_dir": eff_game_dir,
            "human_bodies": human_bodies,
            "zombie_bodies": zombie_bodies,
            "shirts": shirts,
            "pants": pants,
            "shoes": shoes,
            "blood_overlays": blood_overlays,
            "dirt_overlays": dirt_overlays,
            "total_body_textures": 0,
            "total_clothes_textures": 0,
            "total_textures": 0,
        }

    # 1. Corpos humanos e zumbis em media/textures/Body
    if os.path.isdir(body_dir):
        for root, _dirs, files in os.walk(body_dir):
            for fname in sorted(files):
                if not fname.lower().endswith(".png"):
                    continue
                low = fname.lower()
                if _is_excluded_body_name(low) or "bandage" in low or "mask" in low:
                    continue
                full = os.path.join(root, fname)
                if "dirt" in low or "grime" in low or "mud" in low:
                    dirt_overlays.append(full)
                    continue
                if "zedbody" in low or "zomb" in low:
                    zombie_bodies.append(full)
                elif low.startswith("malebody") or low.startswith("femalebody"):
                    human_bodies.append(full)

    # 2. Roupas realistas (camisas/jaquetas, calças e botas) em media/textures/Clothes
    if os.path.isdir(clothes_dir):
        for root, _dirs, files in os.walk(clothes_dir):
            rel_dir = os.path.relpath(root, clothes_dir).replace("\\", "/").lower()
            is_shoes_dir = "shoes" in rel_dir
            if not is_shoes_dir and rel_dir != "." and _has_token(rel_dir, _EXCLUDED_CLOTHES_TOKENS):
                continue
            for fname in sorted(files):
                if not fname.lower().endswith(".png"):
                    continue
                low = fname.lower()
                full = os.path.join(root, fname)
                if "dirt" in low or "grime" in low or "mud" in low:
                    dirt_overlays.append(full)
                    continue
                if "blood" in low or "mask" in low:
                    continue
                if is_shoes_dir:
                    if any(k in low for k in ("boots", "shoes", "sneakers")) and "sock" not in low:
                        shoes.append(full)
                    continue
                if _has_token(low, _EXCLUDED_CLOTHES_TOKENS):
                    continue
                if _has_token(rel_dir, _PANTS_DIR_TOKENS) or any(
                    k in low for k in ("trousers", "pants", "jeans")
                ):
                    pants.append(full)
                elif _has_token(rel_dir, _SHIRT_DIR_TOKENS) or any(
                    k in low for k in ("shirt", "tshirt", "jacket", "hoodie", "vest")
                ):
                    shirts.append(full)

    # 3. Overlays de sangue / sujeira em BodyDmg e BloodTextures
    for scan_dir in (body_dmg_dir, blood_dir):
        if not os.path.isdir(scan_dir):
            continue
        for root, _dirs, files in os.walk(scan_dir):
            for fname in sorted(files):
                if not fname.lower().endswith(".png"):
                    continue
                low = fname.lower()
                full = os.path.join(root, fname)
                if "dirt" in low or "grime" in low or "mud" in low:
                    dirt_overlays.append(full)
                elif "blood" in low:
                    blood_overlays.append(full)

    human_bodies.sort()
    zombie_bodies.sort()
    shirts.sort(key=lambda p: (0 if any(t in os.path.basename(p).lower() for t in _PRIORITY_SHIRT_TOKENS) else 1, p.lower()))
    pants.sort(key=lambda p: (0 if any(t in os.path.basename(p).lower() for t in _PRIORITY_PANTS_TOKENS) else 1, p.lower()))
    shoes.sort()
    blood_overlays.sort()
    dirt_overlays.sort()

    total_body = len(human_bodies) + len(zombie_bodies)
    total_clothes = len(shirts) + len(pants) + len(shoes)
    total_all = total_body + total_clothes + len(blood_overlays) + len(dirt_overlays)

    return {
        "game_detected": True,
        "game_dir": eff_game_dir,
        "human_bodies": human_bodies,
        "zombie_bodies": zombie_bodies,
        "shirts": shirts,
        "pants": pants,
        "shoes": shoes,
        "blood_overlays": blood_overlays,
        "dirt_overlays": dirt_overlays,
        "total_body_textures": total_body,
        "total_clothes_textures": total_clothes,
        "total_textures": total_all,
    }


def _file_sig_str(path: Optional[str]) -> str:
    if not path or not os.path.isfile(path):
        return ""
    try:
        st = os.stat(path)
        return f"{os.path.abspath(path)}:{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return os.path.abspath(path)


def _apply_zombie_tint_pillow(img: Image.Image) -> Image.Image:
    """Aplica tom esverdeado/acinzentado cadavérico caso não exista textura zombie separada."""
    rgba = img.convert("RGBA")
    r, g, b, a = rgba.split()
    rgb = Image.merge("RGB", (r, g, b))
    rgb = ImageEnhance.Color(rgb).enhance(0.42)
    rgb = ImageEnhance.Brightness(rgb).enhance(0.84)
    rr, gg, bb = rgb.split()
    rr = rr.point(lambda v: max(0, min(255, int(v * 0.80))))
    gg = gg.point(lambda v: max(0, min(255, int(v * 1.05))))
    bb = bb.point(lambda v: max(0, min(255, int(v * 0.78))))
    return Image.merge("RGBA", (rr, gg, bb, a))


def _load_overlay_layer(path: str, target_size: Tuple[int, int], is_blood_mask: bool = False) -> Image.Image:
    """Carrega overlay de roupa ou sangue, convertendo máscaras P/L/luminância em vermelho-escuro."""
    with Image.open(path) as raw:
        raw_mode = raw.mode
        layer = raw.convert("RGBA")

    if layer.size != target_size:
        layer = layer.resize(target_size, resample=Image.Resampling.NEAREST)

    if not is_blood_mask:
        return layer

    # Verifica se é máscara (P/L ou RGBA praticamente opaca com fundo claro/preto)
    alpha_extrema = layer.getchannel("A").getextrema()
    looks_like_mask = raw_mode in ("P", "L", "1") or (alpha_extrema == (255, 255))
    if looks_like_mask:
        gray = ImageOps.grayscale(layer)
        # Se a média for muito clara, inverte assumindo fundo branco com manchas escuras
        mean_val = sum(gray.histogram()[i] * i for i in range(256)) / max(1, target_size[0] * target_size[1])
        mask = ImageOps.invert(gray) if mean_val > 180 else gray
        alpha = mask.point(lambda v: 0 if v < 36 else min(195, int((v - 36) * 0.85)))
        blood_rgba = Image.new("RGBA", target_size, (115, 16, 16, 0))
        blood_rgba.putalpha(alpha)
        return blood_rgba

    return layer


def _resolve_texture_from_list(paths: Sequence[str], target_id: Optional[str]) -> Optional[str]:
    """Resolve um ID de textura (caminho relativo, basename ou stem) contra a lista escaneada."""
    raw = str(target_id or "").strip().replace("\\", "/")
    if not raw or raw.lower() in {"none", "nenhum", "nenhuma"}:
        return None
    low = raw.lower()
    base_low = os.path.basename(low)
    stem_low = os.path.splitext(base_low)[0]
    for p in paths:
        p_norm = p.replace("\\", "/").lower()
        p_base = os.path.basename(p_norm)
        p_stem = os.path.splitext(p_base)[0]
        if p_norm == low or p_norm.endswith("/" + low) or p_base == base_low or p_stem == stem_low:
            return p
    return None


def _filter_bodies_by_gender(paths: Sequence[str], gender: str) -> List[str]:
    g = "female" if str(gender or "").strip().lower().startswith("f") else "male"
    prefixes = ("femalebody", "f_zedbody", "f_") if g == "female" else ("malebody", "m_zedbody", "m_")
    filtered = [p for p in paths if os.path.basename(p).lower().startswith(prefixes)]
    return filtered or list(paths)


def _apply_dirt_overlay(
    canvas: Image.Image,
    dirt_path: Optional[str] = None,
    variant: int = 0,
) -> Image.Image:
    """Aplica overlay de sujeira/poeira (PNG real se disponível ou máscara determinística Pillow)."""
    target_size = canvas.size
    if dirt_path and os.path.isfile(dirt_path):
        try:
            layer = _load_overlay_layer(dirt_path, target_size, is_blood_mask=False)
            return Image.alpha_composite(canvas, layer)
        except (OSError, ValueError):
            pass

    w, h = target_size
    dirt = Image.new("RGBA", target_size, (0, 0, 0, 0))
    px = dirt.load()
    seed = (abs(int(variant)) * 2654435761) & 0xFFFFFFFF
    # Sujeira suave concentrada nas pernas/barra da calça (sem poluir rosto/mãos com ruído forte)
    for y in range(h):
        yf = y / float(max(1, h - 1))
        if yf < 0.60:
            continue
        band = min(1.0, (yf - 0.60) / 0.36)
        for x in range(w):
            # Ruído em blocos 4x4 mais suave, compatível com pixel-art PZ
            bx = x // 4
            by = y // 4
            n = (((bx * 374761393 + by * 668265263 + seed) ^ (bx * by * 1274126177)) >> 16) & 0xFF
            noise = n / 255.0
            n2 = (((x // 2) * 1442695041 + (y // 2) * 97431231 + seed) >> 20) & 0xFF
            clump = n2 / 255.0
            val = (noise * 0.65 + clump * 0.35) * band
            if val > 0.38:
                alpha = int(min(72, (val - 0.38) * 135))
                px[x, y] = (62, 50, 38, alpha)
    return Image.alpha_composite(canvas, dirt)


def build_pz_character_skin(
    role: str = "survivor",
    variant: int = 0,
    bloody: bool = False,
    dirty: bool = False,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Compõe em Pillow (RGBA, UV nativa) uma skin PZ com cache em `I:\\PZ-Assets-Blender\\skins_cache\\`.

    Quando `profile` é informado, respeita exatamente `role`, `gender`, `body_id`, `shirt_id`,
    `pants_id`, `shoes_id`, `bloody` e `dirty` escolhidos pelo usuário no Criador de Personagens.
    """
    prof = profile if isinstance(profile, dict) else None
    if prof is not None:
        role_norm = "zombie" if str(prof.get("role") or role).strip().lower() == "zombie" else "survivor"
        gender_norm = "female" if str(prof.get("gender") or "male").strip().lower().startswith("f") else "male"
        eff_variant = abs(int(prof.get("variant", variant) or 0))
        eff_bloody = bool(prof.get("bloody", bloody))
        eff_dirty = bool(prof.get("dirty", dirty))
    else:
        role_norm = "zombie" if str(role or "").strip().lower() == "zombie" else "survivor"
        gender_norm = "male"
        eff_variant = abs(int(variant or 0))
        eff_bloody = bool(bloody) or (role_norm == "zombie")
        eff_dirty = bool(dirty)

    scanned = scan_pz_character_textures(game_dir=game_dir)
    human_bodies: List[str] = scanned["human_bodies"]
    zombie_bodies: List[str] = scanned["zombie_bodies"]
    shirts: List[str] = scanned["shirts"]
    pants: List[str] = scanned["pants"]
    shoes: List[str] = scanned.get("shoes") or []
    blood_overlays: List[str] = scanned["blood_overlays"]
    dirt_overlays: List[str] = scanned.get("dirt_overlays") or []

    if not human_bodies and not zombie_bodies:
        return None

    used_zombie_fallback_tint = False
    base_path: Optional[str] = None

    if prof is not None:
        req_body = str(prof.get("body_id") or "").strip()
        if req_body:
            all_bodies = zombie_bodies + human_bodies if role_norm == "zombie" else human_bodies + zombie_bodies
            base_path = _resolve_texture_from_list(all_bodies, req_body)
            if base_path and role_norm == "zombie" and base_path in human_bodies and not zombie_bodies:
                used_zombie_fallback_tint = True
        if not base_path:
            if role_norm == "zombie":
                pool = _filter_bodies_by_gender(zombie_bodies, gender_norm) if zombie_bodies else _filter_bodies_by_gender(human_bodies, gender_norm)
                used_zombie_fallback_tint = not bool(zombie_bodies)
            else:
                pool = _filter_bodies_by_gender(human_bodies or zombie_bodies, gender_norm)
            base_path = _pick_preferred_variant(pool, eff_variant)

        def _pick_profile_slot(slot_key: str, pool_list: List[str]) -> Optional[str]:
            if slot_key not in prof:
                return _pick_preferred_variant(pool_list, eff_variant)
            raw_val = str(prof.get(slot_key) or "").strip()
            if not raw_val or raw_val.lower() in {"none", "nenhum", "nenhuma"}:
                return None
            return _resolve_texture_from_list(pool_list, raw_val)

        pants_path = _pick_profile_slot("pants_id", pants)
        shirt_path = _pick_profile_slot("shirt_id", shirts)
        shoes_path = _pick_profile_slot("shoes_id", shoes)
    else:
        if role_norm == "zombie":
            if zombie_bodies:
                base_path = _pick_preferred_variant(zombie_bodies, eff_variant)
            else:
                base_path = _pick_preferred_variant(human_bodies, eff_variant)
                used_zombie_fallback_tint = True
        else:
            base_path = _pick_preferred_variant(human_bodies or zombie_bodies, eff_variant)
        pants_path = _pick_preferred_variant(pants, eff_variant)
        shirt_path = _pick_preferred_variant(shirts, eff_variant)
        shoes_path = _pick_preferred_variant(shoes, eff_variant)

    if not base_path or not os.path.isfile(base_path):
        return None

    blood_path = _pick_preferred_variant(blood_overlays, eff_variant) if eff_bloody else None
    dirt_path = _pick_preferred_variant(dirt_overlays, eff_variant) if eff_dirty else None

    sig_payload = "|".join(
        [
            COMPOSITOR_VERSION,
            "profile" if prof is not None else "auto",
            role_norm,
            gender_norm,
            str(eff_variant),
            "1" if eff_bloody else "0",
            "1" if eff_dirty else "0",
            "1" if used_zombie_fallback_tint else "0",
            _file_sig_str(base_path),
            _file_sig_str(pants_path),
            _file_sig_str(shirt_path),
            _file_sig_str(shoes_path),
            _file_sig_str(blood_path),
            _file_sig_str(dirt_path),
        ]
    )
    short_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:12]

    eff_cache_dir = get_pz_cache_dir(cache_dir)
    skins_dir = os.path.join(eff_cache_dir, "skins_cache")
    os.makedirs(skins_dir, exist_ok=True)
    out_path = os.path.join(skins_dir, f"{role_norm}_{gender_norm[0]}_v{eff_variant}_{short_hash}.png")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
        return out_path

    with Image.open(base_path) as base_img:
        canvas = base_img.convert("RGBA")
    if used_zombie_fallback_tint:
        canvas = _apply_zombie_tint_pillow(canvas)

    target_size = canvas.size
    for clothes_path in (pants_path, shoes_path, shirt_path):
        if clothes_path and os.path.isfile(clothes_path):
            try:
                layer = _load_overlay_layer(clothes_path, target_size, is_blood_mask=False)
                canvas = Image.alpha_composite(canvas, layer)
            except (OSError, ValueError):
                pass

    if eff_dirty:
        canvas = _apply_dirt_overlay(canvas, dirt_path=dirt_path, variant=eff_variant)

    if blood_path and os.path.isfile(blood_path):
        try:
            blood_layer = _load_overlay_layer(blood_path, target_size, is_blood_mask=True)
            canvas = Image.alpha_composite(canvas, blood_layer)
        except (OSError, ValueError):
            pass

    tmp_path = f"{out_path}.tmp"
    canvas.save(tmp_path, format="PNG")
    os.replace(tmp_path, out_path)
    return out_path


def parse_directx_ascii_mesh(text: str) -> Dict[str, Any]:
    """Faz o parse puro em Python de `Mesh` e `MeshTextureCoords` em DirectX .X ASCII (`txt`)."""
    header = (text or "")[:32].lower()
    if not header.startswith("xof "):
        raise ValueError("Cabeçalho DirectX .X inválido.")
    if "bin" in header and "txt" not in header:
        raise ValueError("Formato DirectX .X binário não suportado.")
    if "txt" not in header:
        raise ValueError("Formato DirectX .X não é ASCII texto ('txt').")

    mesh_match = _MESH_BLOCK_RE.search(text)
    if not mesh_match:
        raise ValueError("Bloco de dados 'Mesh' não encontrado no arquivo .X.")

    open_idx = text.find("{", mesh_match.start())
    mesh_body, _end_idx = _extract_balanced_block(text, open_idx)

    # Lê cabeçalho de vértices e coordenadas
    cursor = 0
    m_nv = re.search(r"(\d+)\s*;", mesh_body[cursor:])
    if not m_nv:
        raise ValueError("Contagem de vértices ausente no bloco 'Mesh'.")
    n_verts = int(m_nv.group(1))
    cursor += m_nv.end()

    # Cada vértice tem 3 floats separados por `;`
    semi_pos = mesh_body.find(";;", cursor)
    verts_section = mesh_body[cursor : semi_pos + 1] if semi_pos != -1 else mesh_body[cursor:]
    vert_nums = _FLOAT_TOKEN_RE.findall(verts_section)
    if len(vert_nums) < n_verts * 3:
        raise ValueError(f"Vértices insuficientes no bloco 'Mesh': esperado {n_verts * 3} números.")
    vertices: List[Tuple[float, float, float]] = [
        (float(vert_nums[i * 3]), float(vert_nums[i * 3 + 1]), float(vert_nums[i * 3 + 2]))
        for i in range(n_verts)
    ]

    # Avança para seção de faces logo após `;;`
    face_cursor = (semi_pos + 2) if semi_pos != -1 else cursor
    m_nf = re.search(r"(\d+)\s*;", mesh_body[face_cursor:])
    if not m_nf:
        raise ValueError("Contagem de faces ausente no bloco 'Mesh'.")
    n_faces = int(m_nf.group(1))
    face_cursor += m_nf.end()

    faces: List[Tuple[int, int, int]] = []
    face_pattern = re.compile(r"(\d+)\s*;\s*([\d,\s]+)\s*;")
    for fi_match in face_pattern.finditer(mesh_body, face_cursor):
        if len(faces) >= n_faces and fi_match.start() > face_cursor:
            # Permite n-gons que geraram múltiplos triângulos sem ultrapassar n_faces polígonos lidos
            pass
        k = int(fi_match.group(1))
        idxs = [int(tok) for tok in fi_match.group(2).split(",") if tok.strip().isdigit()]
        if len(idxs) < 3 or k < 3:
            continue
        idxs = idxs[:k]
        for j in range(1, len(idxs) - 1):
            faces.append((idxs[0], idxs[j], idxs[j + 1]))
        n_faces -= 1
        if n_faces <= 0:
            break

    # Lê bloco MeshTextureCoords (dentro do Mesh ou em seguida no documento)
    uvs: List[Tuple[float, float]] = []
    uv_match = _UV_BLOCK_RE.search(mesh_body) or _UV_BLOCK_RE.search(text)
    if uv_match:
        uv_src = mesh_body if _UV_BLOCK_RE.search(mesh_body) else text
        uv_open = uv_src.find("{", uv_match.start())
        uv_body, _ = _extract_balanced_block(uv_src, uv_open)
        m_nuv = re.search(r"(\d+)\s*;", uv_body)
        if m_nuv:
            n_uvs = int(m_nuv.group(1))
            uv_nums = _FLOAT_TOKEN_RE.findall(uv_body[m_nuv.end() :])
            if len(uv_nums) >= n_uvs * 2:
                uvs = [
                    (float(uv_nums[i * 2]), 1.0 - float(uv_nums[i * 2 + 1]))
                    for i in range(n_uvs)
                ]

    return {
        "vertices": vertices,
        "uvs": uvs,
        "faces": faces,
        "vertex_count": len(vertices),
        "uv_count": len(uvs),
        "face_count": len(faces),
    }


def write_obj_from_mesh(mesh_data: Dict[str, Any], obj_path: str, object_name: str = "PZBody") -> str:
    """Exporta um dicionário de malha (`vertices`, `uvs`, `faces`) para arquivo Wavefront `.obj`."""
    os.makedirs(os.path.dirname(os.path.abspath(obj_path)), exist_ok=True)
    vertices: List[Tuple[float, float, float]] = mesh_data["vertices"]
    uvs: List[Tuple[float, float]] = mesh_data.get("uvs") or []
    faces: List[Tuple[int, int, int]] = mesh_data["faces"]
    has_uv = len(uvs) == len(vertices) and len(uvs) > 0

    lines: List[str] = [
        "# Exportado automaticamente pelo Growth Engine (somente leitura do PZ)",
        f"o {object_name}",
    ]
    for vx, vy, vz in vertices:
        lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
    if has_uv:
        for u, v in uvs:
            lines.append(f"vt {u:.6f} {v:.6f}")
    for i0, i1, i2 in faces:
        a, b, c = i0 + 1, i1 + 1, i2 + 1
        if has_uv:
            lines.append(f"f {a}/{a} {b}/{b} {c}/{c}")
        else:
            lines.append(f"f {a} {b} {c}")

    tmp_path = f"{obj_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(tmp_path, obj_path)
    return obj_path


def export_pz_body_to_obj(
    game_dir: Optional[str] = None,
    out_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Exporta `MaleBody.x` (e `FemaleBody.x`) do PZ para `.obj` com UV pronto para Mixamo Auto-Rigger."""
    eff_game_dir = get_pz_game_dir(game_dir)
    skinned_dir = os.path.join(eff_game_dir, "media", "models_X", "Skinned") if eff_game_dir else ""
    eff_out_dir = str(out_dir or os.path.join(get_pz_cache_dir(), "meshes")).strip()

    if not skinned_dir or not os.path.isdir(skinned_dir):
        return {
            "ok": False,
            "error": f"Pasta Skinned do Project Zomboid não encontrada: {skinned_dir or '(não definida)'}",
            "out_dir": eff_out_dir,
            "exported": [],
            "male_obj": "",
            "female_obj": "",
        }

    targets = (
        ("MaleBody.x", "pz_male_base.obj", "PZMaleBase", "male_obj"),
        ("FemaleBody.x", "pz_female_base.obj", "PZFemaleBase", "female_obj"),
    )
    exported: List[Dict[str, Any]] = []
    errors: List[str] = []
    paths_by_key = {"male_obj": "", "female_obj": ""}

    for src_name, dst_name, obj_name, key in targets:
        src_path = os.path.join(skinned_dir, src_name)
        if not os.path.isfile(src_path):
            continue
        try:
            with open(src_path, "r", encoding="latin-1") as handle:
                text = handle.read()
            mesh = parse_directx_ascii_mesh(text)
            dst_path = os.path.join(eff_out_dir, dst_name)
            write_obj_from_mesh(mesh, dst_path, object_name=obj_name)
            size_bytes = os.path.getsize(dst_path)
            paths_by_key[key] = dst_path
            exported.append(
                {
                    "source": src_name,
                    "output": dst_path,
                    "vertex_count": mesh["vertex_count"],
                    "uv_count": mesh["uv_count"],
                    "face_count": mesh["face_count"],
                    "size_bytes": size_bytes,
                }
            )
        except (OSError, ValueError) as exc:
            errors.append(f"{src_name}: {exc}")

    if not exported:
        return {
            "ok": False,
            "error": "; ".join(errors) if errors else "Nenhum arquivo MaleBody.x/FemaleBody.x encontrado.",
            "out_dir": eff_out_dir,
            "exported": [],
            "male_obj": "",
            "female_obj": "",
        }

    return {
        "ok": True,
        "out_dir": eff_out_dir,
        "exported": exported,
        "errors": errors,
        **paths_by_key,
    }


def detect_pz_rigged_meshes(extra_root: Optional[str] = None) -> Dict[str, str]:
    """Detecta se `pz_male_base`/`pz_female_base` já foram rigados e salvos em disco."""
    search_dirs: List[str] = [
        os.path.join(PROJECT_ROOT, "media", "video_factory", "models_3d", "survivor"),
        os.path.join(PROJECT_ROOT, "media", "video_factory", "models_3d", "zombie"),
    ]
    eff_extra = extra_root
    if eff_extra is None:
        eff_extra = str(os.environ.get("VF_3D_MODELS_EXTRA_DIR") or r"I:\modelos3d").strip()
    if eff_extra:
        search_dirs.append(os.path.join(eff_extra, "mixamo", "characters"))
        search_dirs.append(eff_extra)

    result = {"male": "", "female": "", "any": ""}
    for base_key, stem in (("male", "pz_male_base"), ("female", "pz_female_base")):
        found = ""
        for directory in search_dirs:
            if not directory or not os.path.isdir(directory):
                continue
            for ext in RIGGED_EXTENSIONS:
                cand = os.path.join(directory, f"{stem}{ext}")
                try:
                    if os.path.isfile(cand) and os.path.getsize(cand) >= MIN_RIGGED_MESH_BYTES:
                        found = cand
                        break
                except OSError:
                    continue
            if found:
                break
        result[base_key] = found
    result["any"] = result["male"] or result["female"]
    return result


def list_exported_base_meshes(cache_dir: Optional[str] = None) -> List[str]:
    """Lista arquivos `.obj` já exportados em `<cache_dir>/meshes/`."""
    meshes_dir = os.path.join(get_pz_cache_dir(cache_dir), "meshes")
    if not os.path.isdir(meshes_dir):
        return []
    return sorted(
        os.path.join(meshes_dir, fname)
        for fname in os.listdir(meshes_dir)
        if fname.lower().endswith(".obj")
    )
