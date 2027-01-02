"""Cliente HTTP do ComfyUI: fila, download, upload, inventário e liberação de VRAM."""

import time
import uuid

import requests

from local_modules.pixar_studio.core import ollama


class ComfyError(RuntimeError):
    pass


class ComfyClient:
    def __init__(self, settings, session=requests, poll_seconds=1.0, timeout=3600):
        self.settings = settings
        self.url = settings["comfy_url"].rstrip("/")
        self.session = session
        self.poll_seconds = poll_seconds
        self.timeout = timeout

    def _call(self, method, path, **kwargs):
        # a primeira carga de um checkpoint de vários GB num HD USB pode segurar o servidor por minutos
        kwargs.setdefault("timeout", 240)
        try:
            response = getattr(self.session, method)(self.url + path, **kwargs)
        except requests.RequestException as exc:
            raise ComfyError(f"ComfyUI inacessível em {self.url}: {exc}") from exc
        if response.status_code >= 400:
            raise ComfyError(f"ComfyUI {path} respondeu {response.status_code}: {response.text[:600]}")
        return response

    def online(self):
        try:
            self._call("get", "/system_stats", timeout=3)
            return True
        except ComfyError:
            return False

    def choices(self, node_class, input_name):
        """Opções de um combo via `/object_info`. None se offline ou nó ausente."""
        try:
            info = self._call("get", f"/object_info/{node_class}", timeout=15).json()[node_class]["input"]
            spec = {**info.get("required", {}), **info.get("optional", {})}[input_name]
        except (ComfyError, KeyError, ValueError):
            return None
        if isinstance(spec[0], list):
            return spec[0]
        return spec[1].get("options") if len(spec) > 1 else None

    def node_classes(self):
        try:
            return set(self._call("get", "/object_info", timeout=60).json())
        except (ComfyError, ValueError):
            return None

    def free_vram(self):
        self._call("post", "/free", json={"unload_models": True, "free_memory": True})

    def upload(self, path):
        with open(path, "rb") as handle:
            data = self._call("post", "/upload/image", files={"image": (f"{uuid.uuid4().hex}_{path.name}", handle)},
                              data={"overwrite": "true"}, timeout=300).json()
        return f"{data['subfolder']}/{data['name']}" if data.get("subfolder") else data["name"]

    def run(self, graph):
        """Enfileira, espera terminar e devolve `[(nome, bytes)]` dos arquivos de saída."""
        if self.settings.get("unload_ollama_before_generation", True):
            ollama.unload_all(self.settings, self.session)
        prompt_id = self._call("post", "/prompt", json={"prompt": graph, "client_id": uuid.uuid4().hex}).json()["prompt_id"]
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            entry = self._call("get", f"/history/{prompt_id}").json().get(prompt_id)
            if entry:
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    raise ComfyError(f"Execução falhou: {str(status.get('messages'))[-800:]}")
                return self._collect(entry.get("outputs", {}))
            time.sleep(self.poll_seconds)
        raise ComfyError("Tempo esgotado esperando o ComfyUI.")

    def _collect(self, outputs):
        files = []
        for node in outputs.values():
            for value in node.values():
                for item in value if isinstance(value, list) else []:
                    if isinstance(item, dict) and item.get("filename") and item.get("type", "output") == "output":
                        params = {k: item.get(k, "") for k in ("filename", "subfolder", "type")}
                        files.append((item["filename"], self._call("get", "/view", params=params, timeout=600).content))
        if not files:
            raise ComfyError("O ComfyUI terminou sem arquivos de saída.")
        return files
