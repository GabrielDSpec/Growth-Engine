import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import local_modules.pixar_studio.web  # noqa: E402,F401 - põe vendor/ no sys.path antes do fastapi dos testes
from local_modules.pixar_studio.core import paths  # noqa: E402
from local_modules.pixar_studio.core.bank_loader import BankLibrary  # noqa: E402
from local_modules.pixar_studio.core.comfy_client import ComfyClient  # noqa: E402
from local_modules.pixar_studio.core.studio import Studio  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfake"
LORAS = ["style\\stylized_3d.safetensors", "sliders/body_build.safetensors", "sliders/stylization_3d.safetensors",
         "sliders/skin_sss.safetensors", "sliders/eye_size.safetensors"]
DETECTORS = ["bbox/face_yolov8m.pt", "bbox/hand_yolov8s.pt"]


class Response:
    def __init__(self, data=None, content=b"", status=200):
        self.data, self.content, self.status_code, self.text = data, content, status, str(data)

    def json(self):
        return self.data

    def raise_for_status(self):
        pass


class FakeServers:
    """Ollama e ComfyUI de mentira, registrando a ordem das chamadas."""

    def __init__(self):
        self.calls, self.graphs, self.uploads = [], [], 0

    def get(self, url, **kwargs):
        self.calls.append(("get", url, kwargs.get("params")))
        if url.endswith("/api/ps"):
            return Response({"models": [{"name": "qwen2.5vl:7b"}]})
        if url.endswith("/object_info/LoraLoader") or url.endswith("/object_info/LoraLoaderModelOnly"):
            name = url.rsplit("/", 1)[1]
            loras = LORAS + ["lightx2v_high_noise.safetensors", "lightx2v_low_noise.safetensors", "spin_h.safetensors",
                             "spin_l.safetensors"]
            return Response({name: {"input": {"required": {"lora_name": [loras]}}}})
        if url.endswith("/object_info/UltralyticsDetectorProvider"):
            return Response({"UltralyticsDetectorProvider": {"input": {"required": {"model_name": [DETECTORS]}}}})
        if url.endswith("/object_info"):
            return Response({"ZenFaceDetailer": {}, "UltralyticsDetectorProvider": {}})
        if "/history/" in url:
            graph = self.graphs[-1]
            ext = "mp4" if any(n["class_type"] == "SaveVideo" for n in graph.values()) else "png"
            item = {"filename": f"out.{ext}", "subfolder": "", "type": "output"}
            return Response({url.rsplit("/", 1)[1]: {"status": {"status_str": "success"}, "outputs": {"save": {"images": [item]}}}})
        if url.endswith("/view"):
            return Response(content=PNG + str(len(self.graphs)).encode())
        return Response({})

    def post(self, url, json=None, **kwargs):
        self.calls.append(("post", url, json))
        if url.endswith("/prompt"):
            self.graphs.append(json["prompt"])
            return Response({"prompt_id": f"p{len(self.graphs)}"})
        if url.endswith("/upload/image"):
            self.uploads += 1
            return Response({"name": f"upload_{self.uploads}.bin", "subfolder": ""})
        return Response({})


@pytest.fixture
def servers():
    return FakeServers()


@pytest.fixture
def settings(tmp_path):
    data = paths.read_json(paths.CONFIG_DIR / "settings.json")  # sem o settings.local.json da máquina
    data.update(max_tier="tier_3", external_drive=str(tmp_path / "hd"), external_output_root=str(tmp_path / "hd" / "out"),
                local_output_root=str(tmp_path / "ssd"))
    return data


@pytest.fixture
def config(tmp_path):
    target = tmp_path / "config"
    shutil.copytree(paths.CONFIG_DIR, target, ignore=shutil.ignore_patterns("external_banks", "*.local.json"))
    (target / "external_banks").mkdir()
    return target


@pytest.fixture
def write():
    def _write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
    return _write


@pytest.fixture
def studio(settings, config, servers):
    client = ComfyClient(settings, session=servers, poll_seconds=0)
    return Studio(settings, BankLibrary(config, settings=settings), client, config / "personas")
