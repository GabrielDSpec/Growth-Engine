"""Biblioteca pública: busca em provedores, destino por tipo, filtros, tokens e `extra_model_paths.yaml`."""

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from local_modules.pixar_studio import MODULE_ROOT
from local_modules.pixar_studio.core import paths, safety

USER_AGENT = "pixar-studio-local/1.0"
ASSETS_3D = MODULE_ROOT / "assets" / "3d"

PROVIDERS = ("huggingface", "civitai", "polyhaven", "sketchfab", "url")
TOKEN_NAMES = {"huggingface": "HF_TOKEN", "civitai": "CIVITAI_API_KEY", "sketchfab": "SKETCHFAB_TOKEN"}
# O token só viaja para o host exato do provedor, sempre por https.
TOKEN_HOSTS = {"huggingface.co": "huggingface", "civitai.com": "civitai", "api.sketchfab.com": "sketchfab"}

# tipo -> subpasta da raiz de modelos do ComfyUI
MODEL_KINDS = {
    "checkpoint": "checkpoints", "diffusion_model": "diffusion_models", "gguf": "diffusion_models",
    "lora_style": "loras/style", "lora_character": "loras/character", "lora_slider": "loras/sliders",
    "lora_motion": "loras/motion", "controlnet": "controlnet", "detector": "ultralytics/bbox",
    "background_removal": "background_removal", "text_encoder": "text_encoders", "vae": "vae",
    "upscale": "upscale_models",
}
# tipo -> subpasta de assets/3d (sempre dentro do módulo, sem escolha de disco)
ASSET_KINDS = {"3d_character": "characters", "3d_prop": "props", "hdri": "environments"}
KINDS = (*MODEL_KINDS, *ASSET_KINDS)

MODEL_SUFFIXES = (".safetensors", ".gguf", ".pt", ".pth", ".bin", ".ckpt", ".onnx")
ASSET_SUFFIXES = (".blend", ".glb", ".gltf", ".fbx", ".bin", ".zip", ".hdr", ".exr", ".jpg", ".jpeg", ".png")
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)
_TOKEN_PARAM = re.compile(r"^(token|api_?key|access_token|authorization)$", re.I)


class HubError(ValueError):
    pass


# ---------------------------------------------------------------- filtros
def _model_text(name, tags):
    return re.sub(r"[_\-./\\]+", " ", " , ".join([str(name or ""), *map(str, tags or ())]))


def is_child_model(name, tags=(), minor=False):
    return bool(minor) or safety.has_minor_terms(_model_text(name, tags))


def blocked_reason(name, tags=(), nsfw=False, poi=False, minor=False):
    """Motivo para recusar um modelo, ou None.

    As travas de `safety` leem texto e referência de rosto; não enxergam o que um LoRA desenha.
    Por isso pessoa real e menor com conteúdo sexual são barrados já no download. Modelo infantil SFW
    baixa normalmente e é restrito na geração (`safety.check_child`).
    """
    if poi:
        return "retrata pessoa real (marcação do provedor)"
    text = _model_text(name, tags)
    sexual = nsfw or "not for all audiences" in text.lower() or safety.has_sexual_terms(text)
    if sexual and (minor or safety.has_minor_terms(text)):
        return "combina menor de idade com conteúdo sexual"
    return None


def ensure_allowed(*args, **kwargs):
    reason = blocked_reason(*args, **kwargs)
    if reason:
        raise safety.SafetyError(f"Bloqueado: o modelo {reason}.")


# ---------------------------------------------------------------- caminhos
def safe_name(name):
    """Um único componente de caminho, sem `..`, separadores, drive ou nome reservado do Windows."""
    name = str(name or "").strip()
    if (not name or name in (".", "..") or ".." in name or name.endswith((".", " "))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or _RESERVED.match(name) or len(name) > 180):
        raise HubError(f"Nome de arquivo inválido: {name!r}")
    return name


def safe_relative(path):
    """Caminho relativo com `/`, validando cada parte."""
    text = str(path or "").replace("\\", "/")
    if text.startswith("/"):
        raise HubError(f"Caminho absoluto não permitido: {text!r}")
    return "/".join(safe_name(part) for part in PurePosixPath(text).parts) if text else safe_name(text)


def inside(root, relative):
    root = Path(root).resolve()
    target = (root / safe_relative(relative)).resolve()
    if not target.is_relative_to(root):
        raise HubError(f"Caminho fora da pasta de destino: {relative}")
    return target


def check_suffix(filename, kind):
    allowed = ASSET_SUFFIXES if kind in ASSET_KINDS else MODEL_SUFFIXES
    if Path(filename).suffix.lower() not in allowed:
        raise HubError(f"Extensão não aceita para {kind}: {filename} (aceitas: {', '.join(allowed)})")


def disk_roots(settings):
    dirs = settings.get("model_dirs") or []
    return {"ssd": Path(dirs[0] if dirs else r"C:\AI\ComfyUI\models"),
            "hd": Path(dirs[1] if len(dirs) > 1 else r"I:\AI\models")}


def hd_mounted(settings):
    return os.path.isdir(settings.get("external_drive", "I:\\"))


def destination(settings, kind, disk="ssd", assets_dir=None):
    """`(pasta, disco_efetivo)`. `hd` sem o HD montado cai para o SSD."""
    if kind in ASSET_KINDS:
        external = paths.require_external(settings)
        root = assets_dir or settings.get("assets_3d_root") or ASSETS_3D
        return Path(root) / ASSET_KINDS[kind], "hd" if external else "modulo"
    if kind not in MODEL_KINDS:
        raise HubError(f"Tipo desconhecido: {kind}")
    if disk not in ("ssd", "hd"):
        raise HubError("Disco deve ser 'ssd' ou 'hd'.")
    if not paths.require_external(settings) and disk == "hd" and not hd_mounted(settings):
        disk = "ssd"
    return disk_roots(settings)[disk] / MODEL_KINDS[kind], disk


def extra_model_paths(settings):
    folders = {
        "checkpoints": "checkpoints", "diffusion_models": "diffusion_models", "unet": "unet", "loras": "loras",
        "controlnet": "controlnet", "vae": "vae", "text_encoders": "text_encoders", "clip": "clip",
        "clip_vision": "clip_vision", "upscale_models": "upscale_models", "embeddings": "embeddings",
        "ipadapter": "ipadapter", "background_removal": "background_removal", "ultralytics": "ultralytics",
        "ultralytics_bbox": "ultralytics/bbox", "ultralytics_segm": "ultralytics/segm",
    }
    lines = ["# Gerado pelo Pixar Studio. Copie para a pasta do ComfyUI (ao lado de main.py)."]
    for name, root in zip(("pixar_studio_ssd", "pixar_studio_hd"), disk_roots(settings).values()):
        lines += [f"{name}:", f"  base_path: {json.dumps(root.as_posix())}"]
        lines += [f"  {key}: {value}/" for key, value in folders.items()]
    return "\n".join(lines) + "\n"


def write_extra_model_paths(settings, config_dir):
    target = Path(config_dir) / "extra_model_paths.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(extra_model_paths(settings), encoding="utf-8")
    return target


# ---------------------------------------------------------------- HTTP
def with_params(url, params):
    if not params:
        return url
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in params]
    for key, value in params.items():
        values = value if isinstance(value, list) else [value]
        query += [(key, str(v).lower() if isinstance(v, bool) else str(v)) for v in values]
    return urlunsplit(parts._replace(query=urlencode(query)))


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """O redirecionamento para a CDN não leva o `Authorization` junto."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urlsplit(newurl).netloc != urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_SafeRedirect)


def open_url(url, headers=None, timeout=60):
    """Ponto único de saída para a rede (os testes trocam este objeto)."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise HubError("Só links http/https.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return _OPENER.open(request, timeout=timeout)


class Hub:
    def __init__(self, settings, config_dir, opener=None):
        self.settings = settings
        self.config_dir = Path(config_dir)
        self.opener = opener or open_url

    # ------------------------------------------------------------ tokens e parâmetros
    @property
    def token_file(self):
        return self.config_dir / "tokens.local.json"

    def _stored_tokens(self):
        try:
            return paths.read_json(self.token_file)
        except (OSError, ValueError):
            return {}

    def token(self, provider):
        name = TOKEN_NAMES.get(provider)
        return (self._stored_tokens().get(name) or os.environ.get(name) or "") if name else ""

    def extra_params(self, provider):
        return (self.settings.get("extra_query_params") or {}).get(provider) or {}

    def secrets(self):
        return [v for v in (self.token(p) for p in TOKEN_NAMES) if len(v) >= 4]

    def mask(self, text):
        text = str(text)
        for secret in self.secrets():
            text = text.replace(secret, "***").replace(quote(secret, safe=""), "***")
        return re.sub(r"(?i)([?&][^=&#\s]*(?:token|key|secret|signature|sig|auth)[^=&#\s]*=)[^&#\s\"']+", r"\1***", text)

    def config(self):
        return {
            "tokens": {name: {"set": bool(self.token(p)), "source": "arquivo" if self._stored_tokens().get(name)
                              else ("ambiente" if os.environ.get(name) else "")}
                       for p, name in TOKEN_NAMES.items()},
            "extra_query_params": {p: self.extra_params(p) for p in PROVIDERS if p != "url"},
        }

    def save_config(self, data):
        """`tokens`: só as chaves enviadas; vazio apaga. `extra_query_params`: substitui o objeto inteiro."""
        tokens = data.get("tokens")
        if tokens is not None:
            if not isinstance(tokens, dict) or set(tokens) - set(TOKEN_NAMES.values()):
                raise HubError("tokens: use apenas " + ", ".join(TOKEN_NAMES.values()))
            stored = self._stored_tokens()
            for name, value in tokens.items():
                value = str(value or "").strip()
                if re.search(r"\s", value):
                    raise HubError(f"{name}: token não pode ter espaços.")
                if value:
                    stored[name] = value
                else:
                    stored.pop(name, None)
            self.token_file.write_text(json.dumps(stored, indent=2), encoding="utf-8")
        params = data.get("extra_query_params")
        if params is not None:
            self._save_params(params)
        return self.config()

    def _save_params(self, params):
        scalar = (str, int, float, bool)
        valid = isinstance(params, dict) and set(params) <= set(PROVIDERS) - {"url"} and all(
            isinstance(group, dict) and all(
                isinstance(v, scalar) or (isinstance(v, list) and all(isinstance(i, scalar) for i in v))
                for v in group.values())
            for group in params.values())
        if not valid:
            raise HubError("extra_query_params: objeto {provedor: {chave: texto, número, booleano ou lista}}.")
        if any(_TOKEN_PARAM.match(key) for group in params.values() for key in group):
            raise HubError("Tokens vão nos campos de token, não em extra_query_params.")
        merged = {**(self.settings.get("extra_query_params") or {}), **params}
        target = self.config_dir / "settings.local.json"
        data = paths.read_json(target) if target.is_file() else {}
        data["extra_query_params"] = merged
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.settings["extra_query_params"] = merged

    # ------------------------------------------------------------ requisições
    def headers_for(self, url):
        parts = urlsplit(url)
        provider = TOKEN_HOSTS.get((parts.hostname or "").lower())
        token = self.token(provider) if provider and parts.scheme == "https" else ""
        if not token:
            return {}
        return {"Authorization": f"{'Token' if provider == 'sketchfab' else 'Bearer'} {token}"}

    def get_json(self, provider, url, params=None):
        url = with_params(url, {**(params or {}), **self.extra_params(provider)})
        try:
            with self.opener(url, headers=self.headers_for(url), timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            hint = f" Verifique {TOKEN_NAMES[provider]}." if exc.code in (401, 403) and provider in TOKEN_NAMES else ""
            raise HubError(f"{provider} respondeu {exc.code}.{hint}") from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise HubError(self.mask(f"Falha ao consultar {provider}: {exc}")) from exc

    # ------------------------------------------------------------ busca
    def search(self, provider, query="", kind="checkpoint", limit=20):
        """Resultados `{provider, id, name, tags, size, kind}`; itens barrados entram só na contagem."""
        if kind not in KINDS:
            raise HubError(f"Tipo desconhecido: {kind}")
        finder = getattr(self, f"_search_{provider}", None)
        if finder is None:
            raise HubError(f"Provedor sem busca: {provider}")
        results, blocked = [], 0
        for item in finder(str(query or "").strip(), kind, max(1, min(int(limit), 50))):
            flags = {k: item.pop(k, False) for k in ("nsfw", "poi", "minor")}
            if blocked_reason(item["name"], [item["id"], *item["tags"]], **flags):
                blocked += 1
                continue
            results.append({**item, "provider": provider, "kind": kind})
        return {"results": results, "blocked": blocked}

    def _search_huggingface(self, query, kind, limit):
        hint = {"gguf": "gguf", "controlnet": "controlnet"}.get(kind, "lora" if kind.startswith("lora") else "")
        search = " ".join(x for x in (query, "" if hint in query.lower() else hint) if x)
        data = self.get_json("huggingface", "https://huggingface.co/api/models",
                             {"search": search, "limit": limit, "sort": "downloads", "direction": -1, "full": "true"})
        for model in data:
            yield {"id": model["id"], "name": model["id"], "tags": model.get("tags", [])[:12], "size": None}

    def _search_civitai(self, query, kind, limit):
        types = {"checkpoint": "Checkpoint", "diffusion_model": "Checkpoint", "gguf": "Checkpoint",
                 "controlnet": "Controlnet", "upscale": "Upscaler", "vae": "VAE", "detector": "Detection"}
        model_type = "LORA" if kind.startswith("lora") else types.get(kind)
        if not model_type:
            raise HubError(f"O Civitai não tem o tipo {kind}.")
        data = self.get_json("civitai", "https://civitai.com/api/v1/models",
                             {"query": query, "types": model_type, "limit": limit})
        for model in data.get("items", []):
            versions = model.get("modelVersions") or [{}]
            files = versions[0].get("files") or [{}]
            yield {"id": str(model["id"]), "name": model["name"], "tags": model.get("tags", [])[:12],
                   "size": int(files[0].get("sizeKB", 0) * 1024) or None, "nsfw": bool(model.get("nsfw")),
                   "poi": bool(model.get("poi")), "minor": bool(model.get("minor"))}

    def _polyhaven_type(self, kind):
        if kind == "hdri":
            return "hdris"
        if kind == "3d_prop":
            return "models"
        raise HubError("A Poly Haven só tem hdri e 3d_prop.")

    def _search_polyhaven(self, query, kind, limit):
        data = self.get_json("polyhaven", "https://api.polyhaven.com/assets", {"t": self._polyhaven_type(kind)})
        words = query.lower().split()
        found = 0
        for asset_id, info in data.items():
            haystack = " ".join([asset_id, info.get("name", ""), *info.get("tags", []), *info.get("categories", [])]).lower()
            if all(word in haystack for word in words):
                yield {"id": asset_id, "name": info.get("name") or asset_id, "tags": info.get("tags", [])[:12],
                       "size": None}
                found += 1
                if found >= limit:
                    return

    def _search_sketchfab(self, query, kind, limit):
        if kind not in ("3d_character", "3d_prop"):
            raise HubError("O Sketchfab só tem 3d_character e 3d_prop.")
        data = self.get_json("sketchfab", "https://api.sketchfab.com/v3/search",
                             {"type": "models", "downloadable": "true", "q": query, "count": limit})
        for model in data.get("results", []):
            archive = (model.get("archives") or {}).get("glb") or {}
            yield {"id": model["uid"], "name": model.get("name") or model["uid"],
                   "tags": [t.get("name", "") for t in model.get("tags", [])][:12], "size": archive.get("size"),
                   "nsfw": bool(model.get("isAgeRestricted"))}

    # ------------------------------------------------------------ arquivos
    def files(self, provider, item_id, kind):
        """Arquivos baixáveis: `{file, name, size, sha256}`. `file` volta no pedido de download."""
        if kind not in KINDS:
            raise HubError(f"Tipo desconhecido: {kind}")
        lister = getattr(self, f"_files_{provider}", None)
        if lister is None:
            raise HubError(f"Provedor desconhecido: {provider}")
        return lister(str(item_id), kind)

    def _files_huggingface(self, repo, kind):
        if not re.match(r"^[\w.-]+/[\w.-]+$", repo) or ".." in repo:
            raise HubError("Repositório do Hugging Face deve ser dono/nome.")
        info = self.get_json("huggingface", f"https://huggingface.co/api/models/{repo}")
        ensure_allowed(repo, info.get("tags", []))
        tree = self.get_json("huggingface", f"https://huggingface.co/api/models/{repo}/tree/main", {"recursive": "true"})
        allowed = ASSET_SUFFIXES if kind in ASSET_KINDS else MODEL_SUFFIXES
        return [{"file": e["path"], "name": e["path"], "size": (e.get("lfs") or {}).get("size") or e.get("size"),
                 "sha256": (e.get("lfs") or {}).get("oid"), "child": is_child_model(repo, info.get("tags", []))}
                for e in tree if e.get("type") == "file" and Path(e["path"]).suffix.lower() in allowed]

    def _civitai_model(self, model_id):
        if not str(model_id).isdigit():
            raise HubError("ID do Civitai deve ser numérico.")
        model = self.get_json("civitai", f"https://civitai.com/api/v1/models/{model_id}")
        ensure_allowed(model.get("name"), model.get("tags", []), nsfw=bool(model.get("nsfw")),
                       poi=bool(model.get("poi")), minor=bool(model.get("minor")))
        return model

    def _files_civitai(self, model_id, kind):
        model = self._civitai_model(model_id)
        out = []
        for version in model.get("modelVersions", []):
            for file in version.get("files", []):
                if Path(file.get("name", "")).suffix.lower() not in MODEL_SUFFIXES:
                    continue
                out.append({"file": f"{version['id']}/{file['id']}", "name": f"{version.get('name', '')}: {file['name']}",
                            "size": int(file.get("sizeKB", 0) * 1024) or None,
                            "sha256": (file.get("hashes") or {}).get("SHA256")})
        return out

    def _polyhaven_files(self, asset_id, kind):
        if not re.match(r"^[\w-]+$", asset_id):
            raise HubError("ID da Poly Haven inválido.")
        self._polyhaven_type(kind)
        return self.get_json("polyhaven", f"https://api.polyhaven.com/files/{asset_id}")

    def _files_polyhaven(self, asset_id, kind):
        data = self._polyhaven_files(asset_id, kind)
        out = []
        for resolution, formats in (data.get("hdri" if kind == "hdri" else "blend") or {}).items():
            for fmt, entry in formats.items():
                size = entry.get("size", 0) + sum(i.get("size", 0) for i in (entry.get("include") or {}).values())
                out.append({"file": f"{resolution}/{fmt}", "name": f"{asset_id} {resolution} .{fmt}", "size": size,
                            "sha256": None})
        return sorted(out, key=lambda f: f["size"])

    def _files_sketchfab(self, uid, kind):
        return [{"file": "glb", "name": "GLB (ou glTF .zip se não houver GLB)", "size": None, "sha256": None}]

    # ------------------------------------------------------------ resolução
    def resolve(self, provider, item_id, file, kind):
        """Transforma o pedido em `[{url, name, size, sha256, md5}]` na hora de baixar (links expiram).

        Toda resolução repete os filtros: a fila em disco não serve de atalho.
        """
        if provider == "huggingface":
            entry = next((f for f in self._files_huggingface(item_id, kind) if f["file"] == file), None)
            if not entry:
                raise HubError(f"Arquivo não encontrado no repositório: {file}")
            url = f"https://huggingface.co/{item_id}/resolve/main/{quote(file)}"
            return [{"url": with_params(url, self.extra_params(provider)), "name": Path(file).name,
                     "size": entry["size"], "sha256": entry["sha256"], "child": entry["child"]}]
        if provider == "civitai":
            return [self._resolve_civitai(item_id, file)]
        if provider == "polyhaven":
            return self._resolve_polyhaven(item_id, file, kind)
        if provider == "sketchfab":
            return [self._resolve_sketchfab(item_id)]
        if provider == "url":
            return [self._resolve_url(item_id, file, kind)]
        raise HubError(f"Provedor desconhecido: {provider}")

    def _resolve_civitai(self, model_id, file):
        model = self._civitai_model(model_id)
        version_id, _, file_id = str(file).partition("/")
        for version in model.get("modelVersions", []):
            if str(version["id"]) != version_id:
                continue
            files = version.get("files", [])
            chosen = next((f for f in files if str(f["id"]) == file_id), None) if file_id else next(
                (f for f in files if f.get("primary")), files[0] if files else None)
            if chosen:
                url = chosen.get("downloadUrl") or f"https://civitai.com/api/download/models/{version_id}"
                return {"url": with_params(url, self.extra_params("civitai")), "name": chosen["name"],
                        "size": int(chosen.get("sizeKB", 0) * 1024) or None,
                        "sha256": (chosen.get("hashes") or {}).get("SHA256"), "approximate": True,
                        "child": is_child_model(model.get("name"), model.get("tags", []), model.get("minor"))}
        raise HubError(f"Versão/arquivo não encontrado no Civitai: {file}")

    def _resolve_polyhaven(self, asset_id, file, kind):
        data = self._polyhaven_files(asset_id, kind)
        resolution, _, fmt = str(file).partition("/")
        entry = (data.get("hdri" if kind == "hdri" else "blend") or {}).get(resolution, {}).get(fmt)
        if not entry:
            raise HubError(f"Resolução/formato indisponível na Poly Haven: {file}")
        prefix = "" if kind == "hdri" else f"{safe_name(asset_id)}/"
        out = [{"url": entry["url"], "name": prefix + safe_name(entry["url"].rsplit("/", 1)[1]),
                "size": entry.get("size"), "md5": entry.get("md5")}]
        out += [{"url": extra["url"], "name": prefix + safe_relative(relative), "size": extra.get("size"),
                 "md5": extra.get("md5")} for relative, extra in (entry.get("include") or {}).items()]
        return out

    def _resolve_sketchfab(self, uid):
        if not re.match(r"^[0-9a-fA-F]{16,64}$", uid):
            raise HubError("UID do Sketchfab inválido.")
        model = self.get_json("sketchfab", f"https://api.sketchfab.com/v3/models/{uid}")
        name = model.get("name") or uid
        ensure_allowed(name, [t.get("name", "") for t in model.get("tags", [])], nsfw=bool(model.get("isAgeRestricted")))
        if not self.token("sketchfab"):
            raise HubError("O download do Sketchfab exige SKETCHFAB_TOKEN.")
        data = self.get_json("sketchfab", f"https://api.sketchfab.com/v3/models/{uid}/download")
        stem = f"{paths.slugify(name) or 'modelo'}-{uid[:8]}"
        for key, suffix in (("glb", ".glb"), ("gltf", ".zip")):
            if (data.get(key) or {}).get("url"):
                return {"url": data[key]["url"], "name": stem + suffix, "size": data[key].get("size")}
        raise HubError("O Sketchfab não ofereceu GLB nem glTF para este modelo.")

    def _resolve_url(self, url, filename, kind):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise HubError("URL direta deve começar com http:// ou https://")
        host = (parts.hostname or "").lower()
        child = False
        # links de provedor colados à mão passam pelos mesmos filtros da busca
        if host == "civitai.com" or host.endswith(".civitai.com"):
            version = re.match(r"^/api/download/models/(\d+)", parts.path)
            if not version:
                raise HubError("No Civitai use a busca, ou o link /api/download/models/<id>.")
            info = self.get_json("civitai", f"https://civitai.com/api/v1/model-versions/{version.group(1)}")
            model = self._civitai_model(info.get("modelId"))
            child = is_child_model(model.get("name"), model.get("tags", []), model.get("minor"))
        elif host == "huggingface.co":
            repo = re.match(r"^/([\w.-]+/[\w.-]+)/(?:resolve|blob)/", parts.path)
            if repo:
                info = self.get_json("huggingface", f"https://huggingface.co/api/models/{repo.group(1)}")
                ensure_allowed(repo.group(1), info.get("tags", []))
                child = is_child_model(repo.group(1), info.get("tags", []))
                url = url.replace("/blob/", "/resolve/", 1)
        name = safe_name(filename or parts.path.rstrip("/").rsplit("/", 1)[-1])
        check_suffix(name, kind)
        ensure_allowed(f"{name} {parts.path}")
        return {"url": url, "name": name, "size": None, "child": child or is_child_model(f"{name} {parts.path}")}
