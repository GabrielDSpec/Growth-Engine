import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from core.app_secrets import SECRETS_PATH, carregar_segredos_no_ambiente


def carregar_env_local(env_path=None):
    """Carrega variáveis de um arquivo .env na raiz sem depender de python-dotenv."""
    path = Path(env_path) if env_path else Path(__file__).resolve().parent / ".env"
    if path.is_file():
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                    value = value[1:-1]
                if key:
                    os.environ.setdefault(key, value)

    default_base_url = os.environ.get("LLM_BASE_URL") or os.environ.get("FCC_BASE_URL") or "http://127.0.0.1:11434/v1"
    default_model = os.environ.get("LLM_MODEL") or os.environ.get("FCC_MODEL") or "qwen2.5vl:7b"
    os.environ.setdefault("LLM_BASE_URL", default_base_url)
    os.environ.setdefault("FCC_BASE_URL", default_base_url)
    os.environ.setdefault("LLM_MODEL", default_model)
    os.environ.setdefault("FCC_MODEL", default_model)
    if os.name == "nt":
        os.environ.setdefault("VF_RENDER_DIR", r"C:\VideoFactoryRender")
    os.environ.setdefault("VF_YT_DAILY_QUOTA_LIMIT", "10000")
    os.environ.setdefault("VF_SCHEDULER_INTERVAL_SEC", "60")
    os.environ.setdefault("VF_SFX_DIR", r"I:\Sound-FX-Videos")
    os.environ.setdefault("VF_SFX_SOURCE_DIR", r"I:\Sound-FX-Videos\Sonniss.com-GDC2026-GameAudioBundle")
    os.environ.setdefault("VF_VOICE_CLONE_URL", "http://127.0.0.1:8095")
    os.environ.setdefault("VF_VOICE_CLONE_CMD", "")
    os.environ.setdefault("VF_VOICE_ALIGN_WHISPER", "0")
    os.environ.setdefault("VF_AUTO_RESUME_ENABLED", "1")
    os.environ.setdefault("VF_AUTO_RESUME_MAX_RETRIES", "3")
    os.environ.setdefault("VF_AUTO_RESUME_BACKOFF_SEC", "15,45,90")
    os.environ.setdefault("VF_PZ_GAME_DIR", r"I:\SteamLibrary\steamapps\common\ProjectZomboid")
    os.environ.setdefault("VF_PZ_ASSETS_CACHE_DIR", r"I:\PZ-Assets-Blender")


def main():
    carregar_env_local()
    carregar_segredos_no_ambiente()
    os.environ.setdefault("GROWTH_ENGINE_ENABLE_OLLAMA_CUTS", "1")
    if not SECRETS_PATH.exists():
        raise SystemExit("Arquivo config.secrets não encontrado. Execute configurar_segredos.py uma vez.")

    from core.job_repository import list_active_jobs
    from core.content_analysis_repository import recover_stale_processing
    active_jobs = list_active_jobs()
    if active_jobs:
        print("ATENÇÃO: existem tarefas pesadas em execução ou na fila:")
        for job in active_jobs:
            print(f"- perfil={job['perfil_id']} tipo={job['tipo']} progresso={job['progresso']}% job={job['job_id']}")
        print("Inicialização: tarefas antigas serão recuperadas como interrompidas.")

    recover_stale_processing()

    from core.web_server import start_server

    threading.Thread(
        target=lambda: (time.sleep(1), webbrowser.open("http://127.0.0.1:4174")),
        daemon=True,
    ).start()
    start_server()


if __name__ == "__main__":
    main()