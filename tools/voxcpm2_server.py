"""Servidor HTTP local isolado para clonagem de voz com VoxCPM2.

Executa desacoplado do .venv principal do Growth Engine (sem exigir PyTorch no app principal).
Suporta modo real (import tardio de `voxcpm`) e modo `--mock` determinístico em WAV 48 kHz mono
para testes automatizados e validação E2E sem consumo de VRAM.
"""

import argparse
import collections
import inspect
import io
import json
import math
import os
import struct
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Deque, Dict, Optional
from urllib.parse import urlparse

MAX_SYNTH_BODY_BYTES = 2 * 1024 * 1024  # 2 MB

_VRAM_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_MODEL_INSTANCE: Any = None
_RECENT_LOGS: Deque[str] = collections.deque(maxlen=40)
_RUNTIME_STATE: Dict[str, Any] = {
    "state": "idle",  # idle | loading_model | synthesizing
    "busy": False,
    "model_loaded": False,
    "device": "",
    "current_text": "",
    "started_at": 0.0,
    "last_duration_sec": 0.0,
    "last_audio_sec": 0.0,
    "last_finished_at": "",
    "total_requests": 0,
    "last_error": "",
}


def _log(message: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] [VoxCPM2] {message}"
    with _STATE_LOCK:
        _RECENT_LOGS.append(line)
    try:
        print(line, flush=True)
    except OSError:
        pass


def _update_state(**kwargs: Any) -> None:
    with _STATE_LOCK:
        _RUNTIME_STATE.update(kwargs)


def _snapshot_state() -> Dict[str, Any]:
    with _STATE_LOCK:
        snap = dict(_RUNTIME_STATE)
        started = float(snap.get("started_at") or 0.0)
        snap["elapsed_sec"] = round(max(0.0, time.monotonic() - started), 2) if snap.get("busy") and started > 0 else 0.0
        snap["recent_logs"] = list(_RECENT_LOGS)
        return snap


def _detect_device_label() -> str:
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            backend = "ROCm/HIP" if getattr(torch.version, "hip", None) else "CUDA"
            return f"{name} ({backend})"
        return "CPU"
    except Exception:
        return "desconhecido"


def _build_mock_wav_bytes(text: str, sample_rate: int = 48000) -> bytes:
    """Gera WAV PCM 16-bit mono 48 kHz leve e determinístico proporcional ao tamanho do texto."""
    words = [w for w in str(text or "").split() if w]
    duration_sec = max(1.2, min(8.0, len(words) * 0.28 + 0.6))
    total_frames = int(sample_rate * duration_sec)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        # Envelope suave com modulação tipo formante para soar audível e válido no FFmpeg/ffprobe
        for i in range(total_frames):
            t = i / sample_rate
            fade_in = min(1.0, t / 0.05)
            fade_out = min(1.0, max(0.0, (duration_sec - t) / 0.08))
            syllable_env = 0.55 + 0.45 * math.sin(2.0 * math.pi * 4.5 * t)
            freq = 185.0 + 35.0 * math.sin(2.0 * math.pi * 1.3 * t)
            sample = (
                0.22 * math.sin(2.0 * math.pi * freq * t)
                + 0.10 * math.sin(2.0 * math.pi * (freq * 2.0) * t)
            ) * fade_in * fade_out * syllable_env
            val = max(-32767, min(32767, int(sample * 32767)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _load_real_voxcpm_model(model_name: str, lora_path: str = "") -> Any:
    global _MODEL_INSTANCE
    if _MODEL_INSTANCE is not None and not lora_path:
        return _MODEL_INSTANCE
    try:
        from voxcpm import VoxCPM  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Pacote 'voxcpm' não instalado neste ambiente Python. "
            "Siga tools/README_VOXCPM2.md para criar o .venv-tts ou rode com --mock."
        ) from exc

    device_label = _detect_device_label()
    _update_state(state="loading_model", busy=True, device=device_label, started_at=time.monotonic())
    _log(f"[CARREGANDO MODELO] Carregando {model_name} em {device_label} (1ª vez pode levar ~10-20s)...")
    t0 = time.monotonic()
    kwargs: Dict[str, Any] = {}
    if lora_path and os.path.exists(lora_path):
        kwargs["lora_weights_path"] = lora_path
    model = VoxCPM.from_pretrained(model_name, **kwargs)
    elapsed = time.monotonic() - t0
    if not lora_path:
        _MODEL_INSTANCE = model
    _update_state(model_loaded=True, device=device_label)
    _log(f"[MODELO PRONTO] {model_name} carregado na memória em {elapsed:.1f}s ({device_label}).")
    return model


def _synthesize_real_wav_bytes(model_name: str, payload: Dict[str, Any]) -> tuple[bytes, float, int]:
    import numpy as np  # type: ignore

    text = str(payload.get("text") or "").strip()
    ref_audio_path = str(payload.get("ref_audio_path") or "").strip()
    ref_text = str(payload.get("ref_text") or "").strip()
    style_prompt = str(payload.get("style_prompt") or "").strip()
    lora_path = str(payload.get("lora_path") or "").strip()
    cfg_value = float(payload.get("cfg_value", 2.0))
    inference_steps = int(payload.get("inference_steps", 10))

    final_text = f"({style_prompt}) {text}" if style_prompt else text
    snippet = text[:70] + ("..." if len(text) > 70 else "")

    with _VRAM_LOCK:
        req_num = int(_snapshot_state().get("total_requests") or 0) + 1
        _update_state(total_requests=req_num, last_error="")
        model = _load_real_voxcpm_model(model_name, lora_path=lora_path)
        sig_params = set(inspect.signature(model.generate).parameters.keys())
        gen_kwargs: Dict[str, Any] = {
            "text": final_text,
            "cfg_value": cfg_value,
            "inference_timesteps": inference_steps,
            "normalize": True,
            "denoise": False,
        }
        mode_desc = "Sem referência"
        if ref_audio_path and os.path.isfile(ref_audio_path):
            if ref_text:
                # Ultimate Cloning (VoxCPM2): prompt_wav_path + prompt_text (+ reference_wav_path p/ fidelidade máxima)
                gen_kwargs["prompt_wav_path"] = ref_audio_path
                gen_kwargs["prompt_text"] = ref_text
                if "reference_wav_path" in sig_params:
                    gen_kwargs["reference_wav_path"] = ref_audio_path
                mode_desc = "Ultimate Cloning"
            elif "reference_wav_path" in sig_params:
                # Controllable Cloning (VoxCPM2 sem transcrição): usa reference_wav_path
                gen_kwargs["reference_wav_path"] = ref_audio_path
                mode_desc = "Controllable Cloning"
            else:
                gen_kwargs["prompt_wav_path"] = ref_audio_path
                mode_desc = "Prompt Cloning"

        t0 = time.monotonic()
        _update_state(state="synthesizing", busy=True, current_text=snippet, started_at=t0)
        _log(f"[PROCESSANDO #{req_num}] {mode_desc} (steps={inference_steps}, cfg={cfg_value}): \"{snippet}\"")
        try:
            wav_arr = model.generate(**gen_kwargs)
            sr = int(getattr(getattr(model, "tts_model", None), "sample_rate", 48000) or 48000)
        except Exception as exc:
            _update_state(state="idle", busy=False, current_text="", last_error=str(exc))
            _log(f"[ERRO #{req_num}] Falha na síntese: {exc}")
            raise

        elapsed = time.monotonic() - t0
        arr = np.asarray(wav_arr, dtype=np.float32).flatten()
        arr = np.clip(arr, -1.0, 1.0)
        audio_sec = round(len(arr) / float(sr or 48000), 2)
        _update_state(
            state="idle",
            busy=False,
            current_text="",
            last_duration_sec=round(elapsed, 2),
            last_audio_sec=audio_sec,
            last_finished_at=time.strftime("%H:%M:%S"),
        )
        _log(f"[CONCLUÍDO #{req_num}] Áudio pronto! {audio_sec:.2f}s de voz gerados em {elapsed:.2f}s ({sr} Hz).")

    pcm16 = (arr * 32767.0).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16)
    return buf.getvalue(), audio_sec, sr


def create_server(host: str = "127.0.0.1", port: int = 8095, model_name: str = "openbmb/VoxCPM2", mock: bool = False) -> ThreadingHTTPServer:
    if mock:
        _update_state(device="Mock (WAV 48kHz)", model_loaded=True)

    class VoxCPMHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _safe_write(self, data: bytes) -> None:
            try:
                self.wfile.write(data)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                _log("[AVISO] Cliente fechou a conexão antes de receber a resposta.")

        def _is_allowed_origin(self) -> bool:
            origin = (self.headers.get("Origin") or "").strip()
            if not origin:
                return True
            parsed = urlparse(origin)
            return parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}

        def _send_json(self, data: Dict[str, Any], status: int = 200, close: bool = False) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(raw)))
                if close:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                self.end_headers()
                self._safe_write(raw)
                self.wfile.flush()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                pass

        def do_GET(self) -> None:
            if self.path.rstrip("/") == "/health":
                snap = _snapshot_state()
                self._send_json(
                    {
                        "ok": True,
                        "status": "online",
                        "engine": "voxcpm2",
                        "mock": bool(mock),
                        "model": model_name,
                        "sample_rate": 48000,
                        **snap,
                    }
                )
                return
            self._send_json({"error": "Endpoint não encontrado."}, status=404)

        def do_POST(self) -> None:
            if not self._is_allowed_origin():
                self._send_json({"error": "Origem não autorizada."}, status=403)
                return
            if self.path.rstrip("/") != "/synthesize":
                self._send_json({"error": "Endpoint não encontrado."}, status=404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length < 0 or length > MAX_SYNTH_BODY_BYTES:
                    self._send_json({"error": "Payload excede o limite máximo permitido (2 MB)."}, status=413, close=True)
                    return
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                text = str(payload.get("text") or "").strip()
                if not text:
                    self._send_json({"error": "Campo 'text' é obrigatório."}, status=400)
                    return

                if mock:
                    with _VRAM_LOCK:
                        t0 = time.monotonic()
                        req_num = int(_snapshot_state().get("total_requests") or 0) + 1
                        _update_state(state="synthesizing", busy=True, current_text=text[:70], started_at=t0, total_requests=req_num)
                        wav_bytes = _build_mock_wav_bytes(text, sample_rate=48000)
                        elapsed = time.monotonic() - t0
                        _update_state(
                            state="idle",
                            busy=False,
                            current_text="",
                            last_duration_sec=round(elapsed, 3),
                            last_audio_sec=round(max(0.1, (len(wav_bytes) - 44) / (48000 * 2)), 2),
                            last_finished_at=time.strftime("%H:%M:%S"),
                        )
                else:
                    wav_bytes, _, _ = _synthesize_real_wav_bytes(model_name, payload)

                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Length", str(len(wav_bytes)))
                    self.end_headers()
                    self._safe_write(wav_bytes)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                    _log("[AVISO] Conexão encerrada pelo cliente durante o envio do WAV.")
            except Exception as exc:
                _update_state(state="idle", busy=False, current_text="", last_error=str(exc))
                self._send_json({"error": f"Falha na síntese VoxCPM2: {exc}"}, status=500)

    return ThreadingHTTPServer((host, int(port)), VoxCPMHandler)


def main(argv: Optional[list] = None) -> None:
    parser = argparse.ArgumentParser(description="Servidor HTTP local VoxCPM2 para a Fábrica de Vídeos")
    parser.add_argument("--host", default="127.0.0.1", help="Endereço de bind (padrão: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8095, help="Porta HTTP (padrão: 8095)")
    parser.add_argument("--model", default="openbmb/VoxCPM2", help="ID ou caminho local do modelo VoxCPM2")
    parser.add_argument("--mock", action="store_true", help="Executa em modo mock leve (WAV 48kHz sem PyTorch/GPU)")
    args = parser.parse_args(argv)

    server = create_server(host=args.host, port=args.port, model_name=args.model, mock=args.mock)
    mode_label = "MOCK (WAV 48kHz)" if args.mock else f"REAL ({args.model})"
    _log(f"Servidor ativo em http://{args.host}:{args.port} [{mode_label}] — aguardando requisições...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _log("Encerrando servidor VoxCPM2...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
