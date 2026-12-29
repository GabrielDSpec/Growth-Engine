"""Cliente mínimo da Gemini Files API: envia um vídeo, consulta o modelo e sempre apaga o arquivo.

Usa somente a biblioteca padrão. Fica inativo sem `GEMINI_API_KEY` (ou `GOOGLE_API_KEY`).
"""

import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from core.media_tools import localizar_ferramentas
from core.utils import registrar_log

API_ROOT = "https://generativelanguage.googleapis.com"
# Alias oficial: acompanha a versão estável vigente sem quebrar quando um modelo é descontinuado
DEFAULT_VIDEO_MODEL = "gemini-flash-latest"
_OFF_VALUES = {"0", "false", "off", "nao", "não", "no"}


def flag_enabled(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    return default if raw is None or not raw.strip() else raw.strip().lower() not in _OFF_VALUES


def get_gemini_api_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()


class GeminiFiles:
    """Operações da Files API usadas pela Fábrica (`upload`, `wait_active`, `delete`)."""

    def __init__(self, api_key: str, timeout: int = 300):
        self._key = api_key
        self._timeout = timeout

    def request(self, url: str, data: Optional[bytes] = None, method: str = "GET", headers: Optional[Dict[str, str]] = None) -> Tuple[Dict[str, Any], Any]:
        # A chave vai no cabeçalho, nunca na URL (URLs costumam parar em logs)
        req = urllib.request.Request(url, data=data, method=method, headers={"x-goog-api-key": self._key, **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return (json.loads(raw) if raw.strip() else {}), resp.headers
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Gemini respondeu HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Não foi possível conectar ao Gemini: {exc.reason}") from exc

    def upload(self, path: str, mime_type: str = "video/mp4") -> Dict[str, Any]:
        with open(path, "rb") as fh:
            blob = fh.read()
        _, headers = self.request(
            f"{API_ROOT}/upload/v1beta/files",
            data=json.dumps({"file": {"display_name": "video"}}).encode("utf-8"),
            method="POST",
            headers={
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(blob)),
                "X-Goog-Upload-Header-Content-Type": mime_type,
                "Content-Type": "application/json",
            },
        )
        upload_url = headers.get("x-goog-upload-url")
        if not upload_url:
            raise RuntimeError("Gemini não devolveu o endereço de envio do arquivo.")
        body, _ = self.request(
            upload_url, data=blob, method="POST",
            headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"},
        )
        info = body.get("file") or {}
        if not info.get("name"):
            raise RuntimeError("Gemini não confirmou o arquivo enviado.")
        return info

    def wait_active(self, info: Dict[str, Any], max_wait: float = 180.0, interval: float = 3.0) -> Dict[str, Any]:
        deadline = time.monotonic() + max_wait
        while str(info.get("state") or "").upper() != "ACTIVE":
            if str(info.get("state") or "").upper() == "FAILED":
                raise RuntimeError("Gemini não conseguiu processar o vídeo enviado.")
            if time.monotonic() > deadline:
                raise RuntimeError("Tempo esgotado aguardando o Gemini processar o vídeo.")
            time.sleep(interval)
            info, _ = self.request(f"{API_ROOT}/v1beta/{info['name']}")
        return info

    def delete(self, name: str) -> None:
        self.request(f"{API_ROOT}/v1beta/{name}", method="DELETE")


class GeminiClient:
    """Cliente com a mesma forma usada no código e nos testes: `client.files.*` e `generate_json`."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        key = api_key or get_gemini_api_key()
        if not key:
            raise RuntimeError("GEMINI_API_KEY não configurada.")
        self.model = (model or os.environ.get("GEMINI_VIDEO_MODEL") or DEFAULT_VIDEO_MODEL).strip()
        self.files = GeminiFiles(key)

    def generate_json(self, prompt: str, file_info: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"file_data": {"mime_type": file_info.get("mimeType") or "video/mp4", "file_uri": file_info["uri"]}},
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.15, "responseMimeType": "application/json"},
        }
        body, _ = self.files.request(
            f"{API_ROOT}/v1beta/models/{self.model}:generateContent",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        candidates = body.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise RuntimeError("Gemini não devolveu um JSON válido.") from exc
        if not isinstance(data, dict):
            raise RuntimeError("Gemini devolveu um JSON fora do formato esperado.")
        return data


def make_upload_copy(video_path: str, out_dir: str, timeout: int = 600) -> str:
    """Cópia 480p do vídeo completo, com áudio, para envio rápido."""
    ffmpeg, _ = localizar_ferramentas()
    out = os.path.join(out_dir, "envio_480p.mp4")
    res = subprocess.run(
        [
            ffmpeg, "-y", "-v", "error", "-i", video_path, "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
            "-vf", "scale='if(gt(iw,ih),-2,480)':'if(gt(iw,ih),480,-2)'", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out,
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
    )
    if res.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) <= 0:
        raise RuntimeError(f"Falha ao preparar a cópia 480p: {(res.stderr or '').strip()[-300:]}")
    return out


def analyze_video_native(video_path: str, prompt: str, client: Optional[Any] = None) -> Tuple[Dict[str, Any], str]:
    """Envia o vídeo completo (480p, com áudio), consulta o modelo e apaga o arquivo remoto em qualquer caso."""
    cli = client or GeminiClient()
    remote_name = ""
    with tempfile.TemporaryDirectory(prefix="vf-gemini-") as tmp:
        try:
            info = cli.files.upload(make_upload_copy(video_path, tmp))
            remote_name = str(info.get("name") or "")
            info = cli.files.wait_active(info)
            return cli.generate_json(prompt, info), str(getattr(cli, "model", DEFAULT_VIDEO_MODEL))
        finally:
            if remote_name:
                try:
                    cli.files.delete(remote_name)
                except Exception as exc:  # não mascara o resultado nem o erro original
                    registrar_log(f"[VideoFactory] Aviso: não foi possível apagar o vídeo enviado ao Gemini: {exc}")
