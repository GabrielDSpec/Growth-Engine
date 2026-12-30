"""Cria e importa o modelo 3D de um personagem do elenco.

Três caminhos, todos opcionais: sem nenhum deles o personagem sai com o corpo procedural do estilo, vestido pela mesma ficha.
1. Editor local (`tools/vrm-avatar-maker`) aberto num navegador sem janela, com a receita traduzida da ficha.
2. `pipeline/build_avatar.py` no Blender, quando ele tem as extensões MPFB e VRM.
3. Importação de qualquer `.glb`/`.vrm` pronto.

O mesmo servidor local entrega o editor para a pessoa usar pela interface (`start_maker`).

Uso: `python -m core.video_factory.character_generator <canal> <actor_id>` gera o modelo de quem já está no `cast.json`.
"""

import argparse
import functools
import http.server
import json
import logging
import os
import posixpath
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

import cv2
import numpy as np

from core.video_factory.asset_resolver import AssetError, glb_document, glb_size, write_atomic
from core.video_factory.cast_manager import actor_key, cast_dir, cast_slug, find_actor, save_actor
from core.video_factory.packsmith_bridge import find_browser

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PORT = 5288
# O palco normaliza a altura; estes limites só barram arquivos que travariam o render.
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
MAX_TEXTURE_PX = 512
TARGET_HEIGHT = 1.75
EXPORT_TIMEOUT_SEC = 120
BLENDER_TIMEOUT_SEC = 600

_maker_lock = threading.Lock()
_maker: Optional["MakerServer"] = None


class CharacterError(RuntimeError):
    """O modelo não pôde ser criado ou importado; a mensagem diz o motivo."""


def maker_dir() -> Path:
    return Path(os.environ.get("VF_AVATAR_MAKER_DIR") or ROOT / "tools" / "vrm-avatar-maker")


def maker_available() -> bool:
    return (maker_dir() / "web" / "editor" / "index.html").is_file()


# ---------------------------------------------------------------------------
# Ficha -> receita
# ---------------------------------------------------------------------------

_HAIR = {"bald": None, "buzz": "short04", "short": "short02", "medium": "bob02", "long": "long01", "curly": "afro01", "bun": "bob02", "ponytail": "ponytail01"}
_BEARD = {"stubble": "paint_stubble", "goatee": "beard_goatee", "full_beard": "paint_beard_short"}
_GLASSES = {"round": "spamrakuen_sagerfrogs_glasses_04", "square": "spamrakuen_tbm_glasses_frames_01", "sunglasses": "toigo_round_glasses_leopard"}
_OUTFIT = {"tshirt": "male_casualsuit04", "hoodie": "male_casualsuit02", "jacket": "male_casualsuit05", "suit": "male_elegantsuit01", "shirt": "male_casualsuit01"}
_OUTFIT_F = {**_OUTFIT, "tshirt": "female_casualsuit01", "shirt": "female_elegantsuit01"}
_WEIGHT = {"slim": (0.45, 0.25), "average": (0.5, 0.5), "athletic": (0.85, 0.5), "heavy": (0.45, 0.9)}
_EYE_COLORS = {"brown": "#5B3A22", "green": "#3E8E5A", "blue": "#3C7DD9", "grey": "#7C8894"}


def _luma(color: str) -> float:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return (0.3 * r + 0.59 * g + 0.11 * b) / 255


def recipe_for(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Receita do editor a partir da ficha; o que o acervo não tem vira a peça mais parecida."""
    look = profile.get("appearance") or {}
    # A ficha não registra gênero: só penteado e saia pedem as medidas do corpo feminino.
    feminine = look.get("bottom") == "skirt" or look.get("hair_style") in ("long", "bun", "ponytail", "medium") and look.get("facial_hair", "none") == "none"
    muscle, weight = _WEIGHT[look.get("build", "average")]
    skin = look.get("skin_tone") or "#E9B892"
    light = _luma(skin)
    eyes = look.get("eye_color")
    hair = look.get("hair_color") or "#3A2517"
    beard = look.get("facial_hair", "none")
    top, bottom = look.get("top", "tshirt"), look.get("bottom", "jeans")
    recipe: Dict[str, Any] = {
        "version": 1, "editor": "AvatarEditor", "name": profile.get("name") or profile["actor_id"],
        "body": {"gender": 0 if feminine else 1, "age": 0.5, "muscle": muscle, "weight": weight, "race": {"african": 0.8, "asian": 0.05, "caucasian": 0.15} if light < 0.42 else {"african": 0.1, "asian": 0.1, "caucasian": 0.8}},
        "skin": {"tone": round(min(1.0, max(0.0, (0.86 - light) / 0.62)), 2), "color": None},
        "eyes": min(_EYE_COLORS, key=lambda name: sum(abs(int(_EYE_COLORS[name][i:i + 2], 16) - int(eyes[i:i + 2], 16)) for i in (1, 3, 5))) if eyes else "brown",
        "hair": {"style": _HAIR[look.get("hair_style", "short")], "color": hair.lower()},
        "moustache": "rehmanpolanski_moustache_viking" if beard in ("mustache", "handlebar") else None,
        "beard": _BEARD.get(beard),
        "glasses": _GLASSES.get(look.get("glasses", "none")),
        "hat": "fedora01" if look.get("hat") == "fedora" else None,
        "outfit": None, "top": None, "bottom": None, "shoes": "shoes02",
    }
    if top == "tank" or bottom in ("shorts", "skirt") or bottom == "trousers" and top == "tshirt":
        recipe["top"] = "toigo_keyhole_tank_top" if top == "tank" else "joepal_crude_t-shirt_female" if feminine else "namuhekam_male_polo_shirt" if top == "shirt" else "elvs_crude_t-shirt_male"
        recipe["bottom"] = {"shorts": "cortu_jeans_shorts", "skirt": "toigo_long_full_skirt"}.get(bottom, "toigo_wool_pants")
    else:
        recipe["outfit"] = (_OUTFIT_F if feminine else _OUTFIT)[top]
    return recipe


def blender_recipe(profile: Dict[str, Any]) -> Dict[str, Any]:
    """A mesma ficha no formato de `pipeline/recipes/*.json`."""
    web = recipe_for(profile)

    def path(kind: str, name: Optional[str]) -> Optional[str]:
        return f"{kind}/{name}/{name}.mhclo" if name else None

    worn = [web["outfit"], web["top"], web["bottom"], web["shoes"], web["glasses"], web["hat"]]
    tone = "african" if web["body"]["race"]["african"] > 0.5 else "caucasian"
    skin = f"young_{tone}_{'male' if web['body']['gender'] else 'female'}"
    out = {
        "name": web["name"], "body": web["body"], "skin": f"skins/{skin}/{skin}.mhmat", "eyes": "eyes/low-poly/low-poly.mhclo",
        "eyebrows": "eyebrows/eyebrow001/eyebrow001.mhclo", "eyelashes": "eyelashes/eyelashes01/eyelashes01.mhclo",
        "hair": path("hair", web["hair"]["style"]), "clothes": [path("clothes", name) for name in worn if name], "max_texture": MAX_TEXTURE_PX,
    }
    return {key: value for key, value in out.items() if value}


# ---------------------------------------------------------------------------
# Arquivo .glb: conferência e peso
# ---------------------------------------------------------------------------


def _split(blob: bytes) -> Tuple[Dict[str, Any], bytes]:
    doc = glb_document(blob)
    start = 20 + struct.unpack("<I", blob[12:16])[0]
    if len(blob) < start + 8:
        return doc, b""
    return doc, blob[start + 8:start + 8 + struct.unpack("<I", blob[start:start + 4])[0]]


def _join(doc: Dict[str, Any], binary: bytes) -> bytes:
    head = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    head += b" " * (-len(head) % 4)
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(head) + 8 + len(binary)
    return b"glTF" + struct.pack("<II", 2, total) + struct.pack("<I", len(head)) + b"JSON" + head + struct.pack("<I", len(binary)) + b"BIN\0" + binary


def lighten_glb(blob: bytes, max_px: int = MAX_TEXTURE_PX) -> bytes:
    """Reduz as texturas embutidas: na tela o personagem tem poucas centenas de pixels, e o render é por CPU."""
    doc, binary = _split(blob)
    views = doc.get("bufferViews") or []
    images = {img["bufferView"]: img for img in doc.get("images") or [] if "bufferView" in img}
    if len(doc.get("buffers") or []) != 1 or not images:
        return blob
    out = bytearray()
    for index, view in enumerate(views):
        start = view.get("byteOffset", 0)
        data = binary[start:start + view["byteLength"]]
        if index in images:
            picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
            if picture is not None and max(picture.shape[:2]) > max_px:
                k = max_px / max(picture.shape[:2])
                picture = cv2.resize(picture, (max(1, round(picture.shape[1] * k)), max(1, round(picture.shape[0] * k))), interpolation=cv2.INTER_AREA)
                clear = picture.ndim == 3 and picture.shape[2] == 4 and picture[..., 3].min() < 255
                ok, encoded = cv2.imencode(".png", picture) if clear else cv2.imencode(".jpg", picture[..., :3] if picture.ndim == 3 else picture, [cv2.IMWRITE_JPEG_QUALITY, 86])
                if ok:
                    data = encoded.tobytes()
                    images[index]["mimeType"] = "image/png" if clear else "image/jpeg"
        out += b"\0" * (-len(out) % 4)
        view["byteOffset"], view["byteLength"] = len(out), len(data)
        out += data
    doc["buffers"][0]["byteLength"] = len(out)
    return _join(doc, bytes(out))


def import_model(channel: Any, actor_id: Any, blob: bytes, profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Confere, alivia e grava o modelo no personagem; devolve a ficha atualizada."""
    key = actor_key(actor_id)
    if not key:
        raise CharacterError("escolha o personagem que vai receber o modelo")
    if len(blob) > MAX_UPLOAD_BYTES:
        raise CharacterError(f"modelo maior que {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    try:
        doc = glb_document(blob)
        height = glb_size(blob)[1]
    except AssetError as exc:
        raise CharacterError(str(exc)) from exc
    # O carregador do estúdio não embute descompressores: aceitar daria um ator invisível no render.
    packed = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu"} & set(doc.get("extensionsRequired") or [])
    if packed:
        raise CharacterError(f"o modelo usa compressão sem suporte ({', '.join(sorted(packed))}); exporte sem compressão")
    if height <= 0:
        raise CharacterError("o modelo não tem altura")
    slug = cast_slug(channel)
    name = f"{key.replace('_', '-')}.glb"
    write_atomic(cast_dir() / slug / name, lighten_glb(blob))
    base = profile or find_actor(channel, key) or {"actor_id": key}
    logger.info("Modelo de %s importado: %.2f m, vira %.2f m no palco.", key, height, TARGET_HEIGHT)
    return save_actor(channel, {**base, "actor_id": key, "model_glb": f"assets/cast/{slug}/{name}"})


# ---------------------------------------------------------------------------
# Editor local
# ---------------------------------------------------------------------------

# Página da mesma origem do editor: manda a receita, espera as peças carregarem e aperta o botão de envio.
_ROBOT = """<!doctype html><meta charset="utf-8"><title>Gerador</title><iframe id="maker" style="width:900px;height:700px"></iframe><script>
const report = (path, body) => fetch(path, { method: 'POST', body });
(async () => {
  const recipe = await (await fetch('/__robot__/recipe')).json();
  const frame = document.getElementById('maker');
  let started = false, delivered = false;
  addEventListener('message', async (e) => {
    if (e.origin !== location.origin || e.source !== frame.contentWindow) return;
    if (e.data.type === 'avatar-handoff:ready' && !started) {
      started = true;
      frame.contentWindow.postMessage({ type: 'avatar-handoff:start', version: 1, recipe, name: recipe.name, label: 'elenco' }, location.origin);
      let seen = -1, calm = 0;
      const tick = setInterval(() => {
        const n = frame.contentWindow.performance.getEntriesByType('resource').length;
        calm = n === seen ? calm + 1 : 0; seen = n;
        const send = frame.contentDocument.getElementById('send');
        if (calm < 6 || send.disabled) return;
        clearInterval(tick);
        // A prévia desenhando sem parar na CPU deixaria a compressão das texturas sem vez.
        frame.contentWindow.requestAnimationFrame = () => 0;
        // Uma textura que não chegou devolve o botão ao estado inicial: aperta de novo.
        let tries = 0;
        const push = () => {
          if (delivered || send.disabled) return;
          if (++tries > 4) report('/__robot__/error', 'as peças do avatar não carregaram');
          else send.click();
        };
        push();
        setInterval(push, 1000);
      }, 500);
    } else if (e.data.type === 'avatar-handoff:avatar') { delivered = true; report('/__robot__/avatar', e.data.vrm); }
  });
  frame.src = '/web/editor/?host=' + encodeURIComponent(location.origin);
})().catch((err) => report('/__robot__/error', String(err)));
</script>"""


class _MakerHandler(http.server.SimpleHTTPRequestHandler):
    server: "MakerServer"

    def log_message(self, *args: Any) -> None:
        return

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _reply(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.server.recipe is not None and self.path == "/__robot__/":
            self._reply(_ROBOT.encode("utf-8"), "text/html; charset=utf-8")
        elif self.server.recipe is not None and self.path == "/__robot__/recipe":
            self._reply(json.dumps(self.server.recipe).encode("utf-8"), "application/json")
        # Confere o caminho já resolvido: `/web/../x` sairia da pasta do editor.
        elif posixpath.normpath(unquote(self.path.split("?")[0])).startswith("/web/"):
            super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        if self.server.recipe is None or self.path not in ("/__robot__/avatar", "/__robot__/error") or not 0 < size <= MAX_UPLOAD_BYTES:
            self.send_error(404)
            return
        body = self.rfile.read(size)
        self.server.result = (self.path.rsplit("/", 1)[1], body)
        self._reply(b"ok", "text/plain")
        self.server.done.set()


class MakerServer(http.server.ThreadingHTTPServer):
    """Só o editor, só nesta máquina. Com `recipe`, atende também a página que gera o avatar sozinha."""

    daemon_threads = True
    # O editor pede perto de cem arquivos de uma vez.
    request_queue_size = 128

    def __init__(self, port: int, recipe: Optional[Dict[str, Any]] = None):
        self.recipe = recipe
        self.result: Tuple[str, bytes] = ("", b"")
        self.done = threading.Event()
        super().__init__(("127.0.0.1", port), functools.partial(_MakerHandler, directory=str(maker_dir())))
        threading.Thread(target=self.serve_forever, name="avatar-maker", daemon=True).start()

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


def start_maker() -> Dict[str, Any]:
    """Liga o editor local (uma vez por processo) e diz em que endereço a interface deve abri-lo."""
    global _maker
    if not maker_available():
        raise CharacterError("o criador 3D não está instalado: clone vrm-avatar-maker em tools/vrm-avatar-maker ou aponte VF_AVATAR_MAKER_DIR")
    with _maker_lock:
        if _maker is None:
            port = int(os.environ.get("VF_AVATAR_MAKER_PORT") or DEFAULT_PORT)
            try:
                _maker = MakerServer(port)
            except OSError:
                _maker = MakerServer(0)
    return {"origin": _maker.origin, "url": f"{_maker.origin}/web/editor/"}


def _with_browser(profile: Dict[str, Any]) -> bytes:
    if not maker_available():
        raise CharacterError("o criador 3D não está em tools/vrm-avatar-maker")
    browser = find_browser()
    if not browser:
        raise CharacterError("nenhum Chromium encontrado (CHROME ou VF_REMOTION_BROWSER)")
    server = MakerServer(0, recipe_for(profile))
    with tempfile.TemporaryDirectory(prefix="vf-avatar-", ignore_cleanup_errors=True) as profile_dir:
        args = [
            browser, "--headless=new", "--no-first-run", "--no-default-browser-check", "--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            "--window-size=960,760", f"--user-data-dir={profile_dir}", "--remote-debugging-port=0", f"{server.origin}/__robot__/",
        ]
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + EXPORT_TIMEOUT_SEC
            while not server.done.wait(1):
                if process.poll() is not None:
                    raise CharacterError(f"o navegador fechou antes de entregar o modelo (código {process.returncode})")
                if time.monotonic() > deadline:
                    raise CharacterError(f"o editor não entregou o modelo em {EXPORT_TIMEOUT_SEC}s")
        finally:
            process.kill()
            process.wait(15)
            server.shutdown()
            server.server_close()
    kind, body = server.result
    if kind != "avatar":
        raise CharacterError(f"o editor falhou: {body[:200].decode('utf-8', 'replace')}")
    return body


def _with_blender(profile: Dict[str, Any]) -> bytes:
    from core.video_factory.blender_renderer import find_blender_executable

    script = maker_dir() / "pipeline" / "build_avatar.py"
    blender = find_blender_executable()
    if not blender or not script.is_file():
        raise CharacterError("Blender ou pipeline/build_avatar.py ausente")
    with tempfile.TemporaryDirectory(prefix="vf-avatar-", ignore_cleanup_errors=True) as folder:
        recipe, out = Path(folder) / "recipe.json", Path(folder) / "avatar.vrm"
        recipe.write_text(json.dumps(blender_recipe(profile), ensure_ascii=False), encoding="utf-8")
        try:
            done = subprocess.run([blender, "-b", "--python-exit-code", "1", "--python", str(script), "--", str(recipe), str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=BLENDER_TIMEOUT_SEC)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CharacterError(f"Blender não terminou: {exc}") from exc
        if done.returncode or not out.is_file():
            lines = [line for line in (done.stderr or done.stdout or "").strip().splitlines() if line.strip()]
            raise CharacterError(f"Blender falhou: {(lines or ['sem mensagem'])[-1][:200]}")
        return out.read_bytes()


def generate_model(channel: Any, actor_id: Any) -> Dict[str, Any]:
    """Gera o `.glb` pela ficha. Sem nenhuma ferramenta, a ficha volta como está e o rig procedural continua valendo."""
    profile = find_actor(channel, actor_id)
    if not profile:
        raise CharacterError("personagem não encontrado no elenco")
    reasons: List[str] = []
    for build in (_with_browser, _with_blender):
        try:
            return {"profile": import_model(channel, actor_id, build(profile), profile), "generated": True, "reasons": reasons}
        except CharacterError as exc:
            reasons.append(str(exc))
            logger.warning("Modelo de %s: %s", profile["actor_id"], exc)
    return {"profile": profile, "generated": False, "reasons": reasons}


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera o modelo 3D de um personagem do elenco.")
    parser.add_argument("channel")
    parser.add_argument("actor_id")
    args = parser.parse_args()
    result = generate_model(args.channel, args.actor_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["generated"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
