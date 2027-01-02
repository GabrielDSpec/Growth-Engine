"""Fila de downloads persistida, com um trabalhador, retomada por `Range` e verificação de hash."""

import hashlib
import json
import os
import shutil
import threading
import time
import urllib.error
import uuid
import zipfile
from pathlib import Path

from local_modules.pixar_studio.core import model_hub, safety
from local_modules.pixar_studio.core.model_hub import HubError

MARGIN = 2 * 1024**3
CHUNK = 1 << 20
ACTIVE = ("queued", "running")
MAX_UNZIPPED = 4 * 1024**3


class Cancelled(Exception):
    pass


def _existing(path):
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def _digest(path, algorithm):
    digest = hashlib.new(algorithm)
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_unzip(archive, target):
    """Extrai recusando caminhos que saiam da pasta (zip slip) e volumes absurdos."""
    with zipfile.ZipFile(archive) as zipped:
        members = [m for m in zipped.infolist() if not m.is_dir()]
        if sum(m.file_size for m in members) > MAX_UNZIPPED:
            raise HubError("Arquivo compactado grande demais.")
        planned = [(m, model_hub.inside(target, m.filename)) for m in members]
        for member, path in planned:
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(member) as source, open(path, "wb") as out:
                shutil.copyfileobj(source, out)
    return [str(p) for _, p in planned]


class DownloadManager:
    def __init__(self, hub, inline=False, assets_dir=None, disk_usage=shutil.disk_usage):
        self.hub, self.inline, self.assets_dir, self.disk_usage = hub, inline, assets_dir, disk_usage
        self.queue_file = hub.config_dir / "download_queue.json"
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.cancelled = set()
        self.jobs = self._load()
        if not inline:
            threading.Thread(target=self._work, daemon=True).start()

    # ------------------------------------------------------------ persistência
    def _load(self):
        try:
            jobs = {j["id"]: j for j in json.loads(self.queue_file.read_text(encoding="utf-8"))}
        except (OSError, ValueError, KeyError, TypeError):
            return {}
        for job in jobs.values():
            if job["status"] == "running":  # o servidor caiu no meio: volta para a fila e retoma o .part
                job.update(status="queued", speed=0, eta=None)
        return jobs

    def _save(self):
        with self.lock:
            temp = self.queue_file.with_suffix(".tmp")
            temp.write_text(json.dumps(list(self.jobs.values()), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, self.queue_file)

    def public(self, job):
        out = {k: v for k, v in job.items() if k != "request"}
        request = job["request"]
        out.update(provider=request["provider"], item=self.hub.mask(request["item_id"]), kind=request["kind"])
        out["error"] = self.hub.mask(job["error"]) if job["error"] else None
        out["percent"] = round(100 * job["done_bytes"] / job["total_bytes"], 1) if job["total_bytes"] else None
        return out

    def list(self):
        with self.lock:
            return [self.public(j) for j in sorted(self.jobs.values(), key=lambda j: j["created"], reverse=True)]

    def get(self, job_id):
        job = self.jobs.get(job_id)
        if not job:
            raise HubError("Download não encontrado.")
        return job

    # ------------------------------------------------------------ comandos
    def add(self, provider, item_id, file="", kind="checkpoint", disk="ssd", sha256="", filename="", label=""):
        if provider not in model_hub.PROVIDERS:
            raise HubError(f"Provedor desconhecido: {provider}")
        model_hub.destination(self.hub.settings, kind, disk, self.assets_dir)  # valida tipo e disco
        if not item_id:
            raise HubError("Informe o item ou a URL.")
        sha256 = str(sha256 or "").strip().lower()
        if sha256 and (len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256)):
            raise HubError("SHA256 deve ter 64 caracteres hexadecimais.")
        if filename:
            model_hub.check_suffix(model_hub.safe_name(filename), kind)
        request = {"provider": provider, "item_id": str(item_id), "file": str(file or ""), "kind": kind, "disk": disk,
                   "sha256": sha256, "filename": filename}
        with self.lock:
            for job in self.jobs.values():
                if job["request"] == request and job["status"] in ACTIVE:
                    return self.public(job)
            job = {"id": uuid.uuid4().hex, "request": request, "status": "queued", "done_bytes": 0, "total_bytes": 0,
                   "speed": 0, "eta": None, "error": None, "files": [], "parts": [], "disk": disk, "warnings": [],
                   "label": self.hub.mask(label or filename or file or item_id), "created": time.time()}
            self.jobs[job["id"]] = job
            self._save()
        self._kick(job)
        return self.public(job)

    def cancel(self, job_id):
        with self.lock:
            job = self.get(job_id)
            if job["status"] == "queued":
                job["status"] = "cancelled"
                self._save()
            elif job["status"] == "running":
                self.cancelled.add(job_id)
        return self.public(job)

    def resume(self, job_id):
        with self.lock:
            job = self.get(job_id)
            if job["status"] not in ("cancelled", "error"):
                return self.public(job)
            self.cancelled.discard(job_id)
            job.update(status="queued", error=None)
            self._save()
        self._kick(job)
        return self.public(job)

    def remove(self, job_id):
        """Tira da fila. O arquivo pronto fica; o `.part` de download inacabado é apagado."""
        with self.lock:
            job = self.get(job_id)
            if job["status"] == "running":
                raise HubError("Cancele antes de remover.")
            if job["status"] != "done":
                for part in job.get("parts", []):
                    if part.endswith(".part"):
                        Path(part).unlink(missing_ok=True)
                        Path(f"{part}.src").unlink(missing_ok=True)
            del self.jobs[job_id]
            self._save()
        return {"ok": True}

    # ------------------------------------------------------------ execução
    def _kick(self, job):
        if self.inline:
            self.run(job)
        else:
            self.wake.set()

    def _work(self):
        while True:
            with self.lock:
                waiting = sorted((j for j in self.jobs.values() if j["status"] == "queued"), key=lambda j: j["created"])
            if waiting:
                self.run(waiting[0])
            else:
                self.wake.wait(2)
                self.wake.clear()

    def run(self, job):
        with self.lock:
            if job["status"] != "queued":
                return
            job.update(status="running", error=None, warnings=[])
        try:
            self._download(job)
            job.update(status="done", speed=0, eta=0)
        except Cancelled:
            job.update(status="cancelled", speed=0, eta=None)
        except urllib.error.HTTPError as exc:
            job.update(status="error", speed=0, error=f"O servidor respondeu {exc.code}. Confira o token do provedor.")
        except Exception as exc:  # o trabalhador não pode morrer
            job.update(status="error", speed=0, error=self.hub.mask(str(exc) or exc.__class__.__name__))
        finally:
            self.cancelled.discard(job["id"])
            if job["id"] in self.jobs:
                self._save()

    def _free_space(self, folder, needed):
        free = self.disk_usage(_existing(folder)).free
        if free - needed < MARGIN:
            raise HubError(f"Espaço insuficiente em {folder}: livre {free / 1024**3:.1f} GB, "
                           f"necessário {needed / 1024**3:.1f} GB + 2 GB de margem.")

    def _download(self, job):
        request = job["request"]
        kind = request["kind"]
        files = self.hub.resolve(request["provider"], request["item_id"], request["file"], kind)
        root, disk = model_hub.destination(self.hub.settings, kind, request["disk"], self.assets_dir)
        job["disk"] = disk
        if disk == "ssd" and request["disk"] == "hd":
            job["warnings"].append("HD externo não montado: baixando para o SSD (C:).")
        if request["filename"] and len(files) == 1:
            files[0]["name"] = request["filename"]
        if request["sha256"]:
            if len(files) != 1:
                raise HubError("SHA256 manual só vale para download de um arquivo.")
            files[0]["sha256"] = request["sha256"]
        targets = []
        for item in files:
            target = model_hub.inside(root, item["name"])
            model_hub.check_suffix(target.name, kind)
            targets.append(target)
        if kind in model_hub.MODEL_KINDS and any(f.get("child") for f in files):
            safety.register_child_models(self.hub.config_dir, [t.name for t in targets])
            job["warnings"].append("Modelo infantil: só pode ser usado em tier_0.")
        job["parts"] = [f"{t}.part" for t in targets]
        job["total_bytes"] = sum(f.get("size") or 0 for f in files)
        self._free_space(root, sum(max(0, (f.get("size") or 0) - self._have(t)) for f, t in zip(files, targets)))
        self._save()

        done = []
        for item, target in zip(files, targets):
            before = sum(Path(p).stat().st_size for p in done)
            self._fetch(job, item, target, before, len(files) == 1)
            done.append(str(target))
        job["files"] = done
        job["done_bytes"] = sum(Path(p).stat().st_size for p in done)
        job["total_bytes"] = job["done_bytes"]
        if targets and targets[0].suffix.lower() == ".zip":
            folder = targets[0].with_suffix("")
            job["files"] = safe_unzip(targets[0], folder)
            targets[0].unlink()
            if kind == "3d_character":
                job["warnings"].append("glTF extraído numa subpasta: a aba 3D só lista arquivos soltos em characters/.")

    def _have(self, target):
        if target.is_file():
            return target.stat().st_size
        part = Path(f"{target}.part")
        return part.stat().st_size if part.is_file() else 0

    def _valid(self, path, item):
        if item.get("sha256"):
            return _digest(path, "sha256") == item["sha256"].lower()
        if item.get("md5"):
            return _digest(path, "md5") == item["md5"].lower()
        return None

    def _fetch(self, job, item, target, before, single):
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            valid = self._valid(target, item)
            exact = item.get("size") and not item.get("approximate") and target.stat().st_size == item["size"]
            if valid or (valid is None and exact):
                return
            raise HubError(f"Já existe um arquivo diferente em {target}; renomeie ou apague antes de baixar.")
        part = Path(f"{target}.part")
        # um .part só é retomado pelo mesmo pedido que o criou
        marker = Path(f"{part}.src")
        origin = hashlib.sha256(json.dumps([job["request"][k] for k in ("provider", "item_id", "file")]
                                           + [target.name]).encode()).hexdigest()
        if part.is_file() and marker.is_file() and marker.read_text(encoding="utf-8") != origin:
            part.unlink()
        marker.write_text(origin, encoding="utf-8")
        offset = part.stat().st_size if part.is_file() else 0
        headers = self.hub.headers_for(item["url"])
        if offset:
            headers["Range"] = f"bytes={offset}-"
        try:
            response = self.hub.opener(item["url"], headers=headers, timeout=120)
        except urllib.error.HTTPError as exc:
            if exc.code != 416 or not offset:
                raise
            if self._valid(part, item) or offset == item.get("size"):
                self._finish(part, target)
                return
            part.unlink()
            return self._fetch(job, item, target, before, single)

        with response:
            if "text/html" in (response.headers.get("Content-Type") or "").lower():
                raise HubError("O servidor devolveu uma página HTML, não o arquivo (falta token ou o link é de página).")
            status = getattr(response, "status", 200)
            content_range = response.headers.get("Content-Range") or ""
            if offset and status == 206:
                if not content_range.startswith(f"bytes {offset}-"):
                    raise HubError(f"Retomada fora de posição: {content_range}")
            else:
                offset = 0  # o servidor ignorou o Range: recomeça
            length = int(response.headers.get("Content-Length") or 0)
            total = offset + length if length else 0
            if total:
                if single:
                    job["total_bytes"] = total
                self._free_space(target.parent, length)
            started, received, last_saved = time.monotonic(), 0, 0.0
            with open(part, "ab" if offset else "wb") as out:
                while True:
                    if job["id"] in self.cancelled:
                        raise Cancelled
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    received += len(chunk)
                    elapsed = max(time.monotonic() - started, 1e-3)
                    job["done_bytes"] = before + offset + received
                    job["speed"] = round(received / elapsed / 1e6, 2)
                    if job["total_bytes"]:
                        remaining = max(0, job["total_bytes"] - job["done_bytes"])
                        job["eta"] = int(remaining / (received / elapsed))
                    if time.monotonic() - last_saved > 2:
                        self._save()
                        last_saved = time.monotonic()
                        if not total:  # tamanho desconhecido: vigia o disco durante o download
                            self._free_space(target.parent, 0)
        if total and part.stat().st_size < total:
            raise HubError("Conexão encerrada antes do fim; use Retomar.")
        if self._valid(part, item) is False:
            part.unlink()
            marker.unlink(missing_ok=True)
            raise HubError("Hash não confere: arquivo corrompido ou diferente do esperado. O .part foi apagado.")
        self._finish(part, target)

    def _finish(self, part, target):
        os.replace(part, target)
        Path(f"{part}.src").unlink(missing_ok=True)
