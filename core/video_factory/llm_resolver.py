"""Resolução resiliente de modelos LLM (texto e visão) para endpoints OpenAI-compatible / Ollama.

Quando o endpoint configurado aponta para o Ollama local (ex.: http://127.0.0.1:11434/v1) e o modelo
padrão/configurado não está instalado (ou não suporta visão para extração de DNA), detecta
automaticamente o melhor modelo compatível instalado via `/api/tags` e `/api/show`.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Optional, Tuple

from core.utils import registrar_log

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LLM_MODEL = "qwen2.5vl:7b"

_VISION_NAME_HINTS = (
    "qwen3.5",
    "qwen2.5vl",
    "qwen2-vl",
    "qwen-vl",
    "gemma3",
    "llama3.2-vision",
    "llava",
    "minicpm-v",
    "moondream",
    "bakllava",
    "internvl",
    "pixtral",
    "vision",
    "-vl",
)


def _ollama_root_from_base_url(base_url: str) -> Optional[str]:
    clean = str(base_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(clean)
    host = (parsed.hostname or "").lower()
    port = parsed.port
    is_local_ollama = host in {"127.0.0.1", "localhost", "0.0.0.0"} and (port == 11434 or clean.endswith(":11434/v1"))
    if not is_local_ollama:
        return None
    if clean.endswith("/v1"):
        return clean[:-3]
    return clean


def _fetch_ollama_models(ollama_root: str, timeout: float = 2.0) -> List[str]:
    try:
        req = urllib.request.Request(f"{ollama_root}/api/tags", headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
        models = data.get("models") or []
        return [str(m.get("name") or "").strip() for m in models if isinstance(m, dict) and m.get("name")]
    except Exception:
        return []


def _ollama_model_supports_vision(ollama_root: str, model_name: str, timeout: float = 2.0) -> bool:
    try:
        body = json.dumps({"name": model_name}).encode("utf-8")
        req = urllib.request.Request(
            f"{ollama_root}/api/show",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
        caps = [str(c).lower() for c in (data.get("capabilities") or [])]
        if "vision" in caps:
            return True
        model_info = data.get("model_info") or {}
        if any("vision" in str(k).lower() for k in model_info.keys()):
            return True
    except Exception:
        pass
    low = model_name.lower()
    return any(hint in low for hint in _VISION_NAME_HINTS)


def _pick_best_vision_model(ollama_root: str, installed: List[str]) -> Optional[str]:
    vision_candidates: List[str] = []
    for name in installed:
        if _ollama_model_supports_vision(ollama_root, name):
            vision_candidates.append(name)
    if not vision_candidates:
        return None

    def _score(name: str) -> Tuple[int, int]:
        low = name.lower()
        for idx, hint in enumerate(_VISION_NAME_HINTS):
            if hint in low:
                return (0, idx)
        return (1, 0)

    vision_candidates.sort(key=_score)
    return vision_candidates[0]


def _pick_best_text_model(installed: List[str]) -> Optional[str]:
    if not installed:
        return None

    def _score(name: str) -> Tuple[int, int]:
        low = name.lower()
        is_coder = 1 if "coder" in low else 0
        if "qwen2.5:" in low and not is_coder:
            return (0, 0)
        if "qwen3.5" in low or "qwen3:" in low:
            return (0, 1)
        if "qwen" in low and not is_coder:
            return (0, 2)
        if "llama" in low or "gemma" in low or "mistral" in low:
            return (0, 3)
        return (1 + is_coder, 0)

    ranked = sorted(installed, key=_score)
    return ranked[0]


def resolve_llm_config(task: str = "text") -> Tuple[str, str, str]:
    """Resolve (base_url, model, api_key) com auto-detecção segura para Ollama local.

    `task`: `"text"` (roteiros/SEO/SFX) ou `"vision"` (extração de DNA com imagens).
    """
    base_url = (
        os.environ.get("LLM_BASE_URL")
        or os.environ.get("FCC_BASE_URL")
        or DEFAULT_LLM_BASE_URL
    ).strip().rstrip("/")

    if task == "vision":
        requested_model = (
            os.environ.get("LLM_VISION_MODEL")
            or os.environ.get("VF_VISION_MODEL")
            or os.environ.get("LLM_MODEL")
            or os.environ.get("FCC_MODEL")
            or DEFAULT_LLM_MODEL
        ).strip()
    else:
        requested_model = (
            os.environ.get("LLM_MODEL")
            or os.environ.get("FCC_MODEL")
            or DEFAULT_LLM_MODEL
        ).strip()

    api_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("FCC_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()

    ollama_root = _ollama_root_from_base_url(base_url)
    if not ollama_root:
        return base_url, requested_model, api_key

    installed = _fetch_ollama_models(ollama_root)
    if not installed:
        return base_url, requested_model, api_key

    installed_map = {m.lower(): m for m in installed}
    exact = installed_map.get(requested_model.lower())

    if task == "vision":
        if exact and _ollama_model_supports_vision(ollama_root, exact):
            return base_url, exact, api_key
        best_vision = _pick_best_vision_model(ollama_root, installed)
        if best_vision:
            if best_vision.lower() != requested_model.lower():
                registrar_log(
                    f"[VideoFactory] Modelo de visão '{requested_model}' indisponível/sem visão no Ollama; "
                    f"usando automaticamente '{best_vision}'."
                )
            return base_url, best_vision, api_key
        raise RuntimeError(
            f"Nenhum modelo com suporte a visão foi encontrado no Ollama ({ollama_root}). "
            f"Modelos instalados: {', '.join(installed)}. "
            "Instale um modelo de visão (ex.: `ollama pull qwen3.5:4b` ou `ollama pull qwen2.5vl:7b`) "
            "ou defina LLM_VISION_MODEL no .env."
        )

    # task == "text"
    if exact:
        return base_url, exact, api_key
    best_text = _pick_best_text_model(installed)
    if best_text:
        registrar_log(
            f"[VideoFactory] Modelo '{requested_model}' não encontrado no Ollama; "
            f"usando automaticamente '{best_text}'."
        )
        return base_url, best_text, api_key
    return base_url, requested_model, api_key


def release_local_llm(wait_sec: float = 10.0) -> List[str]:
    """Pede ao Ollama local que tire os modelos da memória da GPU. Devolve os que foram soltos.

    O modelo do roteiro continua residente por minutos; com ele lá, o navegador do render não
    consegue um contexto WebGL e a produção cai no render por software (ou falha).
    """
    base_url = resolve_llm_config(task="text")[0]
    parsed = urllib.parse.urlparse(base_url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        return []
    root = f"{parsed.scheme}://{parsed.netloc}"

    def loaded() -> List[str]:
        with urllib.request.urlopen(f"{root}/api/ps", timeout=3) as response:
            return [str(m.get("name") or "") for m in json.load(response).get("models") or []]

    try:
        names = [n for n in loaded() if n]
        for name in names:
            body = json.dumps({"model": name, "keep_alive": 0}).encode("utf-8")
            request = urllib.request.Request(f"{root}/api/generate", data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=30) as response:
                response.read()
        deadline = time.monotonic() + wait_sec
        while names and time.monotonic() < deadline and loaded():
            time.sleep(0.5)
    except (OSError, ValueError, AttributeError):
        # Servidor que não é o Ollama (LM Studio etc.) ou desligado: não há o que soltar.
        return []
    return names
