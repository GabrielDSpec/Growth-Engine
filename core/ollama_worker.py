import json
import sys

from core.cutter import _gerar_resposta_ollama_http


def main():
    linha = sys.stdin.readline(2_000_000)
    if not linha:
        return 1
    try:
        payload = json.loads(linha)
        resultado = _gerar_resposta_ollama_http(
            payload["prompt"],
            timeout=min(float(payload.get("timeout", 90)), 1200.0),
            json_schema=payload.get("json_schema"),
            num_ctx=min(int(payload.get("num_ctx", 2048)), 32768),
            num_predict=-1,  # <-- DESTRAVADO AQUI! LIMITES INFINITOS.
        )
        resposta = {"ok": True, "result": resultado}
    except Exception as error:
        resposta = {"ok": False, "error_type": "timeout" if error.__class__.__name__ == "Timeout" else type(error).__name__, "error": str(error)}
    sys.stdout.write(json.dumps(resposta, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())