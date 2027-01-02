"""Chamadas mínimas ao Ollama, sempre liberando a VRAM (`keep_alive: 0`)."""

import requests


def generate(settings, prompt, session=requests):
    response = session.post(
        f"{settings['ollama_url']}/api/generate",
        json={"model": settings["ollama_refine_model"], "prompt": prompt, "stream": False, "keep_alive": 0},
        timeout=180,
    )
    response.raise_for_status()
    return response.json()["response"]


def unload_all(settings, session=requests):
    """Descarrega todo modelo residente. Ollama desligado não é erro."""
    try:
        running = session.get(f"{settings['ollama_url']}/api/ps", timeout=5).json().get("models", [])
        for model in running:
            session.post(f"{settings['ollama_url']}/api/generate",
                         json={"model": model["name"], "keep_alive": 0}, timeout=60)
        return [m["name"] for m in running]
    except (requests.RequestException, ValueError, KeyError):
        return []
