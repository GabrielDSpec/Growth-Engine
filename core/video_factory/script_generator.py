import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from core.video_factory.storage import get_channel_files, list_topic_history

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LLM_MODEL = "qwen2.5vl:7b"

TEMPLATES_CATALOG: Dict[str, Dict[str, str]] = {
    "dna_2d": {
        "id": "dna_2d",
        "composition_id": "DnaMotion2D",
        "nome": "DNA 2D Motion",
        "descricao": "Motion graphics 2D adaptativo com paleta e tipografia do DNA do canal, gráficos animados e legendas cinéticas.",
    },
    "pz_3d_isometric": {
        "id": "pz_3d_isometric",
        "composition_id": "ProjectZomboid3D",
        "nome": "Project Zomboid 3D Isométrico",
        "descricao": "Diorama 3D isométrico (Three.js) com safehouse, chuva atmosférica, gráficos 3D emergindo do chão e HUD tático com Moodles reativos.",
    },
}


def list_templates() -> List[Dict[str, str]]:
    return list(TEMPLATES_CATALOG.values())


def get_template_info(template_type: str) -> Dict[str, str]:
    key = str(template_type or "dna_2d").strip().lower()
    if key not in TEMPLATES_CATALOG:
        raise ValueError(
            f"Template '{template_type}' inválido. Opções disponíveis: {', '.join(TEMPLATES_CATALOG.keys())}."
        )
    return TEMPLATES_CATALOG[key]


def _resolve_llm_config() -> Tuple[str, str, str]:
    base_url = (
        os.environ.get("LLM_BASE_URL")
        or os.environ.get("FCC_BASE_URL")
        or DEFAULT_LLM_BASE_URL
    ).strip().rstrip("/")
    model = (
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
    return base_url, model, api_key


def _load_channel_dna(channel: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    dna_md = str(channel.get("dna_markdown") or "").strip()
    dna_cfg_raw = channel.get("dna_config_json") or "{}"
    try:
        dna_cfg = json.loads(dna_cfg_raw) if isinstance(dna_cfg_raw, str) else dict(dna_cfg_raw)
    except (TypeError, ValueError):
        dna_cfg = {}

    slug = channel.get("slug") or ""
    if slug:
        files = get_channel_files(slug)
        if not dna_md and os.path.isfile(files["dna_md"]):
            try:
                with open(files["dna_md"], "r", encoding="utf-8", errors="replace") as handle:
                    dna_md = handle.read().strip()
            except OSError:
                pass
        if not dna_cfg and os.path.isfile(files["dna_json"]):
            try:
                with open(files["dna_json"], "r", encoding="utf-8", errors="replace") as handle:
                    loaded = json.load(handle)
                    if isinstance(loaded, dict):
                        dna_cfg = loaded
            except (OSError, ValueError):
                pass
    return dna_md, dna_cfg


def build_demo_script(
    channel: Dict[str, Any],
    tema: str,
    template_type: str = "dna_2d",
) -> Dict[str, Any]:
    """Roteiro determinístico curto (~4–6s em PT-BR) para modo teste rápido sem LLM externo."""
    tpl = get_template_info(template_type)
    tema_limpo = str(tema or "").strip() or "Sobrevivência na Primeira Noite"
    canal_nome = str(channel.get("nome") or "Fábrica de Vídeos").strip()

    if tpl["id"] == "pz_3d_isometric":
        return normalize_script(
            {
                "title": f"{tema_limpo} | Guia Tático",
                "hook": "Um único disparo na noite atrai toda a horda.",
                "description": f"Análise tática rápida sobre {tema_limpo} produzida no estúdio 3D do canal {canal_nome}.",
                "tags": ["project zomboid", "sobrevivencia", "guia tatico"],
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": "Um único alarme na primeira noite já atrai toda a vizinhança.",
                        "visual_type": "hook",
                        "headline": tema_limpo.upper()[:56],
                        "subheadline": "Alerta tático na safehouse",
                        "moodles": ["panic", "bleeding"],
                        "chart_data": [],
                        "camera_preset": "zoom_in",
                        "broll_tag": "",
                    },
                    {
                        "id": "cena_2",
                        "narration": "Compare o raio de som antes de puxar o gatilho.",
                        "visual_type": "chart",
                        "headline": "RAIO DE SOM (TILES)",
                        "subheadline": "Furtividade vs. Alarme vs. Espingarda",
                        "moodles": ["infected", "exhausted"],
                        "chart_data": [
                            {"label": "Passo Furtivo", "value": 8, "max": 100, "color": "#4ADE80", "unit": "t"},
                            {"label": "Alarme Carro", "value": 65, "max": 100, "color": "#F59E0B", "unit": "t"},
                            {"label": "Espingarda", "value": 98, "max": 100, "color": "#EF4444", "unit": "t"},
                        ],
                        "camera_preset": "orbit",
                        "broll_tag": "",
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
        )

    return normalize_script(
        {
            "title": tema_limpo,
            "hook": f"Veja o dado principal sobre {tema_limpo}.",
            "description": f"Resumo visual rápido sobre {tema_limpo} para o canal {canal_nome}.",
            "tags": ["analise", "dados", "growth engine"],
            "scenes": [
                {
                    "id": "cena_1",
                    "narration": f"Entenda em segundos o ponto central sobre {tema_limpo}.",
                    "visual_type": "hook",
                    "headline": tema_limpo[:64],
                    "subheadline": f"Análise visual · {canal_nome}",
                    "moodles": [],
                    "chart_data": [],
                    "camera_preset": "overview",
                    "broll_tag": "",
                },
                {
                    "id": "cena_2",
                    "narration": "Os números mostram a diferença real entre amadores e profissionais.",
                    "visual_type": "chart",
                    "headline": "COMPARATIVO DE IMPACTO",
                    "subheadline": "Índice relativo de retenção",
                    "moodles": [],
                    "chart_data": [
                        {"label": "Padrão Comum", "value": 32, "max": 100, "color": "#94A3B8", "unit": "%"},
                        {"label": "Ritmo Otimizado", "value": 74, "max": 100, "color": "#F59E0B", "unit": "%"},
                        {"label": "Com DNA Visual", "value": 94, "max": 100, "color": "#B7F34D", "unit": "%"},
                    ],
                    "camera_preset": "pan_right",
                    "broll_tag": "",
                },
            ],
        },
        tema=tema_limpo,
        template_type=tpl["id"],
    )


def _normalize_chart_items(items: Any) -> List[Dict[str, Any]]:
    if not isinstance(items, list):
        return []
    result: List[Dict[str, Any]] = []
    for item in items[:6]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        if not label:
            continue
        try:
            value = float(item.get("value", 0))
        except (TypeError, ValueError):
            value = 0.0
        entry: Dict[str, Any] = {"label": label, "value": value}
        if item.get("max") is not None:
            try:
                entry["max"] = float(item["max"])
            except (TypeError, ValueError):
                pass
        if item.get("color"):
            entry["color"] = str(item["color"]).strip()
        if item.get("unit"):
            entry["unit"] = str(item["unit"]).strip()
        result.append(entry)
    return result


def normalize_script(
    raw_script: Any,
    tema: str = "",
    template_type: str = "dna_2d",
) -> Dict[str, Any]:
    if isinstance(raw_script, str):
        raw_script = json.loads(raw_script)
    if not isinstance(raw_script, dict):
        raise ValueError("O roteiro deve ser um objeto JSON válido.")

    raw_scenes = raw_script.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("O roteiro precisa conter ao menos uma cena em 'scenes'.")

    scenes: List[Dict[str, Any]] = []
    for idx, raw_scene in enumerate(raw_scenes, start=1):
        if not isinstance(raw_scene, dict):
            continue
        narration = str(raw_scene.get("narration") or "").strip()
        if not narration:
            raise ValueError(f"A cena {idx} está sem texto de narração ('narration').")
        headline = str(raw_scene.get("headline") or tema or f"Cena {idx}").strip()
        subheadline = str(raw_scene.get("subheadline") or "").strip()
        visual_type = str(raw_scene.get("visual_type") or "info").strip().lower()
        moodles_raw = raw_scene.get("moodles") or []
        moodles = (
            [str(m).strip() for m in moodles_raw if str(m).strip()]
            if isinstance(moodles_raw, list)
            else []
        )
        camera_preset = str(raw_scene.get("camera_preset") or "overview").strip().lower()
        broll_tag = str(raw_scene.get("broll_tag") or "").strip()
        chart_data = _normalize_chart_items(raw_scene.get("chart_data"))

        scenes.append(
            {
                "id": str(raw_scene.get("id") or f"cena_{idx}").strip(),
                "narration": narration,
                "visual_type": visual_type,
                "headline": headline,
                "subheadline": subheadline,
                "moodles": moodles,
                "chart_data": chart_data,
                "camera_preset": camera_preset,
                "broll_tag": broll_tag,
            }
        )

    if not scenes:
        raise ValueError("Nenhuma cena válida encontrada no roteiro.")

    tags_raw = raw_script.get("tags") or []
    tags = (
        [str(t).strip() for t in tags_raw if str(t).strip()]
        if isinstance(tags_raw, list)
        else []
    )
    title = str(raw_script.get("title") or tema or scenes[0]["headline"]).strip()
    hook = str(raw_script.get("hook") or scenes[0]["narration"]).strip()
    description = str(raw_script.get("description") or "").strip()

    return {
        "title": title,
        "hook": hook,
        "description": description,
        "tags": tags,
        "template_type": get_template_info(template_type)["id"],
        "scenes": scenes,
    }


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    text = str(raw_text or "").strip()
    fenced = list(re.finditer(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE))
    if fenced:
        return json.loads(fenced[-1].group(1))
    start = text.find("{")
    end = text.rfind("}")
    if 0 <= start < end:
        return json.loads(text[start:end + 1])
    raise ValueError("O modelo LLM não retornou um JSON válido para o roteiro.")


def generate_script(
    channel: Dict[str, Any],
    tema: str,
    template_type: str = "dna_2d",
) -> Dict[str, Any]:
    """Gera roteiro JSON estruturado via LLM OpenAI-compatible respeitando DNA e histórico de temas."""
    tpl = get_template_info(template_type)
    tema_limpo = str(tema or "").strip()
    if not tema_limpo:
        raise ValueError("Informe um tema para gerar o roteiro.")

    dna_md, dna_cfg = _load_channel_dna(channel)
    recent_topics = [
        item["tema"] for item in list_topic_history(int(channel["id"]), limit=20)
    ]
    target_sec = int(channel.get("duracao_alvo_seg") or 30)
    approx_scenes = max(3, min(8, round(target_sec / 6)))

    base_url, model, api_key = _resolve_llm_config()
    endpoint = f"{base_url}/chat/completions"

    system_prompt = (
        "Você é um roteirista sênior de vídeos curtos e médios para YouTube no Brasil. "
        "Responda EXCLUSIVAMENTE com um objeto JSON válido (sem comentários fora do JSON), em PT-BR."
    )

    extra_pz = ""
    if tpl["id"] == "pz_3d_isometric":
        extra_pz = (
            "Como o template é Project Zomboid 3D Isométrico, inclua `moodles` relevantes "
            "(valores possíveis: panic, hunger, bleeding, infected, exhausted, heavy_load), "
            "`camera_preset` (overview, orbit, zoom_in, pan_left, pan_right, dramatic) e ao menos "
            "uma cena com `chart_data` comparativo (3 a 4 itens com label, value, max, color, unit)."
        )

    user_prompt = (
        f"Canal: {channel.get('nome', '')}\n"
        f"Nicho: {channel.get('nicho', '') or 'geral'}\n"
        f"Público-alvo: {channel.get('publico_alvo', '') or 'público geral'}\n"
        f"Tom de voz: {channel.get('tom_de_voz', '') or 'direto e envolvente'}\n"
        f"Formato: {channel.get('formato', '16:9')} | Duração alvo: {target_sec}s (~{approx_scenes} cenas)\n"
        f"Template visual: {tpl['nome']} ({tpl['id']})\n"
        f"Tema solicitado: {tema_limpo}\n\n"
        f"Temas recentes já publicados (evite repetir abordagem idêntica): {json.dumps(recent_topics, ensure_ascii=False)}\n\n"
        f"Resumo DNA_ANIMACAO.md:\n{dna_md[:2500] or '(ainda não extraído)'}\n\n"
        f"dna_config.json:\n{json.dumps(dna_cfg, ensure_ascii=False)[:1800]}\n\n"
        f"{extra_pz}\n\n"
        "Retorne EXATAMENTE este esquema JSON:\n"
        "{\n"
        '  "title": "Título forte em PT-BR",\n'
        '  "hook": "Frase de gancho dos primeiros 3 segundos",\n'
        '  "description": "Descrição curta para YouTube",\n'
        '  "tags": ["tag1", "tag2", "tag3"],\n'
        '  "scenes": [\n'
        "    {\n"
        '      "id": "cena_1",\n'
        '      "narration": "Texto natural falado na narração desta cena",\n'
        '      "visual_type": "hook | info | chart | alert | gameplay | cta",\n'
        '      "headline": "Manchete curta de alto impacto na tela",\n'
        '      "subheadline": "Complemento curto opcional",\n'
        '      "moodles": [],\n'
        '      "chart_data": [{"label": "Item", "value": 80, "max": 100, "color": "#B7F34D", "unit": "%"}],\n'
        '      "camera_preset": "overview | orbit | zoom_in | pan_left | pan_right | dramatic",\n'
        '      "broll_tag": ""\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )

    payload = {
        "model": model,
        "temperature": 0.5,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Erro HTTP {exc.code} ao gerar roteiro via LLM em {endpoint}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Não foi possível conectar ao LLM em {endpoint}: {exc.reason}") from exc

    parsed_resp = json.loads(raw)
    choices = parsed_resp.get("choices") or []
    content = choices[0].get("message", {}).get("content", "") if choices else ""
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    script_obj = _extract_json_object(str(content))
    return normalize_script(script_obj, tema=tema_limpo, template_type=tpl["id"])
