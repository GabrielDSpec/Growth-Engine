"""Registro em disco do que foi gerado sob demanda (`remotion_studio/public/assets/generated/<categoria>/<conceito>.json`).

Regra do cache: conceito que já está aqui não volta ao LLM. Cada entrada leva versão, licença, status (`draft` |
`approved`) e o hash do conteúdo; entrada com hash ou versão diferente é ignorada e gerada de novo.

O gerado leva também a impressão do gerador (prompt, `GENERATOR_VERSION` e modelo): rascunho ou recusa de um gerador
antigo é refeito; `approved` nunca.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = ("prop_blueprint", "place", "species", "sfx")
STATUSES = ("draft", "approved")
VERSION = "1"
# Suba quando o código que valida ou conserta a resposta mudar: rascunhos e recusas antigos são refeitos.
GENERATOR_VERSION = "2"
GENERATED_LICENSE = "generated-local"
_memo: Dict[str, Any] = {}


def generated_dir() -> Path:
    return Path(os.environ.get("VF_GENERATED_DIR") or ROOT / "remotion_studio" / "public" / "assets" / "generated")


def concept_key(name: Any) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", str(name or "").lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:48]


def content_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


@lru_cache(maxsize=8)
def _configured_model(*env: str) -> str:
    try:
        from core.video_factory.llm_resolver import resolve_llm_config

        return resolve_llm_config(task="text")[1]
    except Exception as exc:  # sem configuração legível a impressão vale sem o modelo
        logger.warning("Modelo configurado ilegível: %s", exc)
        return ""


def model_name() -> str:
    return _configured_model(*(os.environ.get(k) or "" for k in ("LLM_BASE_URL", "FCC_BASE_URL", "LLM_MODEL", "FCC_MODEL")))


def impression(system_prompt: str) -> str:
    """Identifica o gerador: o pedido, a versão do código e o modelo."""
    return content_hash([system_prompt, GENERATOR_VERSION, model_name()])


def stale(entry: Optional[Dict[str, Any]], stamp: str) -> bool:
    """Rascunho feito por outro gerador: vale tentar de novo."""
    return bool(entry) and entry.get("status") != "approved" and entry.get("generator") != stamp


def _path(category: str, key: str) -> Path:
    if category not in CATEGORIES:
        raise ValueError(f"categoria desconhecida: {category}")
    return generated_dir() / category / f"{key}.json"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".novo-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _read(path: Path) -> Optional[Dict[str, Any]]:
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        ok = entry["version"] == VERSION and entry["status"] in STATUSES and entry["content_hash"] == content_hash(entry["payload"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not ok:
        logger.warning("Registro ignorado (hash, versão ou status): %s", path.name)
    return entry if ok else None


def get(category: str, name: Any) -> Optional[Dict[str, Any]]:
    key = concept_key(name)
    return _read(_path(category, key)) if key else None


def put(category: str, name: Any, payload: Any, layer: str, license_name: str = GENERATED_LICENSE, status: str = "draft", generator: str = "") -> Dict[str, Any]:
    key = concept_key(name)
    entry = {
        "concept_key": key, "category": category, "layer": layer, "version": VERSION, "content_hash": content_hash(payload),
        "license": license_name, "status": status if status in STATUSES else "draft", "payload": payload,
        **({"generator": generator} if generator else {}),
    }
    try:
        write_json(_path(category, key), entry)
    except OSError as exc:
        logger.warning("Registro não gravado (%s/%s): %s", category, key, exc)
    return entry


def reading(kind: str, text: str, version: str, produce: Callable[[], Optional[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """Resposta do LLM guardada pelo hash do texto e pela versão do pedido; `{}` é resposta e também fica.

    `produce` devolve None quando o LLM falhou: aí nada é gravado e a próxima execução tenta de novo.
    """
    path = generated_dir() / kind / f"{hashlib.sha256(f'{version}|{text}'.encode('utf-8')).hexdigest()[:16]}.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            return saved
    except (OSError, ValueError):
        pass
    answer = produce()
    if answer is not None:
        try:
            write_json(path, answer)
        except OSError as exc:
            logger.warning("Leitura do LLM não guardada: %s", exc)
    return answer


def rejected(concept: str, version: str = VERSION) -> bool:
    """O LLM já respondeu sobre isto e nada passou na validação: não se pergunta de novo."""
    return reading("rejected", concept, version, lambda: None) is not None


def reject(concept: str, version: str = VERSION) -> None:
    reading("rejected", concept, version, lambda: {})


def entries(category: str) -> Dict[str, Dict[str, Any]]:
    """Todas as entradas válidas da categoria; relido só quando a pasta muda."""
    folder = generated_dir() / category
    try:
        files = sorted(folder.glob("*.json"))
        stamp = tuple((f.name, f.stat().st_mtime_ns) for f in files)
    except OSError:
        return {}
    memo = _memo.get(str(folder))
    if not memo or memo[0] != stamp:
        found = {f.stem: entry for f in files for entry in [_read(f)] if entry}
        memo = _memo[str(folder)] = (stamp, found)
    return memo[1]
