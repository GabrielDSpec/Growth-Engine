"""Ponte com o Packsmith local: gera e guarda os cenários `.glb` do palco 3D.

O pacote depende só do tema e do estilo, então fica guardado com o resumo dos arquivos que o produziram e nunca é
exportado duas vezes. Os pacotes nativos já vêm prontos em `remotion_studio/public/packs`; o render não precisa da
ferramenta nem de rede. Ela só entra quando um tema ou estilo muda.

Uso: `python -m core.video_factory.packsmith_bridge [export|check] [tema ...] [--style id ...]`
"""

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from core.video_factory.stage_contract import PACK_WORLDS

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
PACK_STYLES = ("ps1", "ps2", "stylized_3d", "low_poly", "claymation")
STAMP = "source.sha256"
EXPORT_TIMEOUT_SEC = 180

_lock = threading.Lock()


class PacksmithError(RuntimeError):
    """O Packsmith não pôde gerar o pacote; a mensagem diz o motivo."""


def tool_dir() -> Path:
    return Path(os.environ.get("VF_PACKSMITH_DIR") or ROOT / "tools" / "packsmith")


def packs_dir() -> Path:
    return Path(os.environ.get("VF_PACKS_DIR") or ROOT / "remotion_studio" / "public" / "packs")


def pack_name(theme: str, style_id: str) -> str:
    return f"{theme}-{style_id}"


def find_browser() -> str:
    """Chromium para a exportação: `CHROME`, o da imagem Docker (`VF_REMOTION_BROWSER`) ou o que o Remotion baixou."""
    for name in ("CHROME", "VF_REMOTION_BROWSER"):
        path = (os.environ.get(name) or "").strip().strip('"')
        if path:
            return path
    folder = ROOT / "remotion_studio" / "node_modules" / ".remotion"
    for pattern in ("chrome-headless-shell.exe", "chrome-headless-shell"):
        found = next((p for p in sorted(folder.rglob(pattern)) if p.is_file()), None) if folder.is_dir() else None
        if found:
            return str(found)
    return ""


def _sources(theme: str, style_id: str) -> List[Path]:
    tool = tool_dir()
    files = [tool / "themes" / f"{theme}.js", tool / "styles" / f"{style_id}.json"]
    for path in files:
        if not path.is_file():
            raise PacksmithError(f"arquivo do Packsmith não encontrado: {path.name}")
    # Módulos que o tema importa também mudam o resultado.
    text = files[0].read_text(encoding="utf-8")
    files += [files[0].parent / name for name in sorted(set(re.findall(r"from '\./([\w-]+\.js)'", text)))]
    return files


def pack_hash(theme: str, style_id: str) -> str:
    """Resumo de tema + estilo; a quebra de linha do sistema não conta."""
    digest = hashlib.sha256()
    for path in _sources(theme, style_id):
        digest.update(path.name.encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _run(script: str, args: Sequence[str]) -> subprocess.CompletedProcess:
    node = shutil.which("node")
    if not node:
        raise PacksmithError("Node.js não encontrado no PATH")
    browser = find_browser()
    env = {**os.environ, "PACKSMITH_OFFLINE": "1", **({"CHROME": browser} if browser else {})}
    try:
        return subprocess.run(
            [node, f"scripts/{script}.mjs", *args], cwd=tool_dir(), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=EXPORT_TIMEOUT_SEC,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PacksmithError(f"{script} não terminou: {exc}") from exc


def _valid(folder: Path) -> bool:
    return (folder / "pack.json").is_file() and any(folder.glob("*.glb"))


def _stamp(folder: Path) -> str:
    try:
        return (folder / STAMP).read_text(encoding="ascii").strip()
    except OSError:
        return ""


def ensure_pack(theme: str, style_id: str) -> Dict[str, Any]:
    """Pacote pronto para o estúdio: `{"path", "hash", "exported"}`. Só exporta quando tema ou estilo mudou."""
    if theme not in PACK_WORLDS or style_id not in PACK_STYLES:
        raise PacksmithError(f"pacote desconhecido: {theme} / {style_id}")
    target = packs_dir() / pack_name(theme, style_id)
    with _lock:
        try:
            wanted = pack_hash(theme, style_id)
        except PacksmithError:
            # Imagem de render sem a ferramenta: vale o pacote que veio com o projeto.
            if _valid(target):
                return {"path": str(target), "hash": _stamp(target), "exported": False}
            raise
        if _valid(target) and _stamp(target) == wanted:
            return {"path": str(target), "hash": wanted, "exported": False}
        done = _run("export", [style_id, theme])
        source = tool_dir() / "out" / "pack" / pack_name(theme, style_id)
        if done.returncode or not _valid(source):
            raise PacksmithError((done.stderr or done.stdout or "exportação sem arquivos").strip()[-600:])
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name(f".{target.name}.novo")
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(source, staging)
        # O estúdio só usa medidas e luzes; a vitrine do Packsmith não vai junto.
        meta = json.loads((staging / "pack.json").read_text(encoding="utf-8"))
        slim = {"assets": [{k: a[k] for k in ("name", "kind", "footprint", "variants", "light")} for a in meta["assets"]]}
        (staging / "pack.json").write_text(json.dumps(slim, separators=(",", ":")), encoding="utf-8")
        (staging / STAMP).write_text(wanted, encoding="ascii")
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
        logger.info("Pacote %s exportado pelo Packsmith.", target.name)
        return {"path": str(target), "hash": wanted, "exported": True}


def worlds_in(scenes: Sequence[Dict[str, Any]]) -> List[str]:
    """Cenários do Packsmith pedidos pelo roteiro."""
    used = {(((s.get("visual_elements") or {}).get("stage")) or {}).get("world") for s in scenes if isinstance(s, dict)}
    return [world for world in PACK_WORLDS if world in used]


def pack_style_for(style_id: str) -> str:
    """Estilo do Packsmith que veste cada estilo 3D do registro (mesma tabela de `stage3d/packs/recipes.ts`)."""
    if style_id in PACK_STYLES:
        return style_id
    return {"minecraft": "ps1", "roblox": "low_poly", "brick_toy": "low_poly"}.get(style_id, "stylized_3d")


def prepare_packs(scenes: Sequence[Dict[str, Any]], style_id: str) -> List[str]:
    """Garante os pacotes do vídeo antes do render e devolve avisos; um pacote antigo ainda serve se a exportação falhar."""
    warnings = []
    for world in worlds_in(scenes):
        style = pack_style_for(style_id)
        try:
            ensure_pack(world, style)
        except PacksmithError as exc:
            if not _valid(packs_dir() / pack_name(world, style)):
                raise
            warnings.append(f"cenário {world} usou o pacote já guardado: {exc}")
    return warnings


def check_theme(theme: str, style_id: str, detail: str = "light") -> str:
    """Relatório do `check.mjs`; erro de regra do Packsmith vira exceção."""
    done = _run("check", [style_id, theme, detail])
    if done.returncode:
        raise PacksmithError((done.stdout + done.stderr).strip()[-4000:])
    return done.stdout


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Gera os cenários do palco 3D com o Packsmith local.")
    parser.add_argument("command", choices=("export", "check"), nargs="?", default="export")
    parser.add_argument("themes", nargs="*", default=[])
    parser.add_argument("--style", action="append", default=[])
    args = parser.parse_args(argv)
    failed = 0
    for theme in args.themes or PACK_WORLDS:
        for style in args.style or PACK_STYLES:
            try:
                if args.command == "check":
                    print(f"== {theme} / {style}\n{check_theme(theme, style)}")
                else:
                    done = ensure_pack(theme, style)
                    print(f"{pack_name(theme, style)}: {'exportado' if done['exported'] else 'em cache'}")
            except PacksmithError as exc:
                failed = 1
                print(f"{pack_name(theme, style)}: ERRO\n{exc}")
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
