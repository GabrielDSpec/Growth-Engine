import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request


def _validate_http_endpoint(url: str) -> str:
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    if (parsed.scheme or "").lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Endpoint LLM inválido ou esquema não permitido: '{clean}'. Use HTTP ou HTTPS.")
    return clean
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.video_factory.dna_continuous import continuous_directives
from core.video_factory.llm_resolver import resolve_llm_config
from core.video_factory.script_guard import (
    apply_scene_director_defaults,
    extract_and_repair_json,
    generate_guarded_script,
    regenerate_from_scene,
    validate_script,
)
from core.utils import registrar_log
from core.video_factory.cast_manager import load_cast
from core.video_factory.logic_gate import apply_to_guard_report, run_gate, sanitize_headlines
from core.video_factory.script_planner import DURATION_PROFILES, SCRIPT_STRUCTURES, resolve_profile, rewrite_from, write_story
from core.video_factory.stage_director import direct_batches, direct_scenes
from core.video_factory.semantic_manifest import build_manifest
from core.video_factory.story_bible import BIBLE_SCHEMA, attach_bible, normalize_cast_bible, normalize_key_props
from core.video_factory.style_registry import (
    UNIVERSAL_TEMPLATE_ID,
    apply_style_to_script,
    drop_unspoken_facts,
    resolve_style_id,
    style_prompt_block,
    supports_stage,
    universal_scene_prompt,
)
from core.video_factory.storage import (
    aspect_ratio_for_video_format,
    get_channel_files,
    hash_topic,
    list_topic_history,
    normalize_video_format,
)

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LLM_MODEL = "qwen2.5vl:7b"

TEMPLATES_CATALOG: Dict[str, Dict[str, Any]] = {
    "dna_2d": {
        "id": "dna_2d",
        "composition_id": "DnaMotion2D",
        "nome": "DNA 2D Motion",
        "descricao": "Motion graphics 2D adaptativo com paleta e tipografia do DNA do canal, gráficos animados e legendas cinéticas.",
        "recommended_formats": ["long_16_9", "short_9_16"],
        "recommended_preset": "cyber_dark_tech",
    },
    "pz_3d_isometric": {
        "id": "pz_3d_isometric",
        "composition_id": "ProjectZomboid3D",
        "nome": "Project Zomboid 3D",
        "descricao": "Diorama 3D isométrico (Three.js) com safehouse, chuva atmosférica, gráficos 3D emergindo do chão e HUD tático com Moodles reativos.",
        "recommended_formats": ["long_16_9", "short_9_16"],
        "recommended_preset": "pz_dark_isometric",
    },
    "kinetic_shorts": {
        "id": "kinetic_shorts",
        "composition_id": "KineticShorts",
        "nome": "Kinetic Shorts",
        "descricao": "Punch-in zooms dinâmicos, fundo B-roll/gradiente reativo, badges de impacto e legendas gigantes palavra-por-palavra em safe zone vertical.",
        "recommended_formats": ["short_9_16", "long_16_9"],
        "recommended_preset": "cyber_dark_tech",
    },
    "doc_map_timeline": {
        "id": "doc_map_timeline",
        "composition_id": "DocMapTimeline",
        "nome": "Documentário (Mapa & Timeline)",
        "descricao": "Estilo investigativo/histórico com grade cartográfica SVG animada, rota progressiva, pins pulsantes, dossiê e linha do tempo cronológica.",
        "recommended_formats": ["long_16_9", "short_9_16"],
        "recommended_preset": "noir_investigative",
    },
    "data_ui_explainer": {
        "id": "data_ui_explainer",
        "composition_id": "DataUiExplainer",
        "nome": "Explicador Tech & Dados",
        "descricao": "Painéis estilo janela flutuante limpa, gráficos comparativos animados, contadores numéricos progressivos e lower thirds editoriais.",
        "recommended_formats": ["long_16_9", "short_9_16"],
        "recommended_preset": "clean_apple_minimal",
    },
    "collage_storytelling": {
        "id": "collage_storytelling",
        "composition_id": "CollageStorytelling",
        "nome": "Colagem Editorial",
        "descricao": "Cartões de papel rasgado com sombra de recorte, marca-texto/sublinhado animado e ritmo tátil stop-motion (10–12 fps).",
        "recommended_formats": ["long_16_9", "short_9_16"],
        "recommended_preset": "vox_editorial_collage",
    },
    UNIVERSAL_TEMPLATE_ID: {
        "id": UNIVERSAL_TEMPLATE_ID,
        "composition_id": "UniversalStyleVideo",
        "nome": "Estúdio Multi-Estilo (54 estilos)",
        "descricao": "Um roteiro, 54 estilos: colagem, quadro, personagem 2D, dados e mapas, WebGL e cinema abstrato. Escolha o estilo visual no seletor.",
        "recommended_formats": ["short_9_16", "long_16_9"],
        "recommended_preset": "",
    },
}


def list_templates() -> List[Dict[str, Any]]:
    return list(TEMPLATES_CATALOG.values())


def get_template_info(template_type: str) -> Dict[str, Any]:
    key = str(template_type or "dna_2d").strip().lower()
    if key not in TEMPLATES_CATALOG:
        raise ValueError(
            f"Template '{template_type}' inválido. Opções disponíveis: {', '.join(TEMPLATES_CATALOG.keys())}."
        )
    return TEMPLATES_CATALOG[key]


def _resolve_llm_config() -> Tuple[str, str, str]:
    return resolve_llm_config(task="text")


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
    video_format: Optional[str] = None,
) -> Dict[str, Any]:
    """Roteiro determinístico curto (~4–6s em PT-BR) para modo teste rápido sem LLM externo."""
    tpl = get_template_info(template_type)
    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    tema_limpo = str(tema or "").strip() or "Sobrevivência na Primeira Noite"
    canal_nome = str(channel.get("nome") or "Fábrica de Vídeos").strip()

    if tpl["id"] == UNIVERSAL_TEMPLATE_ID:
        return normalize_script(
            {
                "title": tema_limpo,
                "hook": "Este é um teste rápido do estilo visual.",
                "description": f"Teste rápido de estilo do canal {canal_nome}.",
                "tags": ["teste"],
                "video_format": vfmt,
                "style_id": channel.get("style_id"),
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": f"Este é um teste rápido de estilo visual sobre {tema_limpo}.",
                        "visual_type": "hook",
                        "headline": tema_limpo,
                        "visual_elements": {"character_pose": "point", "icon": "rocket", "callout": "Teste rápido de estilo"},
                    },
                    {
                        "id": "cena_2",
                        "narration": "O roteiro tem duas cenas, seis famílias de estilo e cinquenta e duas opções para escolher.",
                        "visual_type": "chart",
                        "headline": "Um roteiro, muitos estilos",
                        "visual_elements": {
                            "chart_points": [
                                {"label": "Cenas", "value": 2},
                                {"label": "Famílias", "value": 6},
                                {"label": "Estilos", "value": 52},
                            ],
                            "character_pose": "explain",
                            "expression": "happy",
                            "highlight_words": ["estilos"],
                        },
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    if tpl["id"] == "pz_3d_isometric":
        return normalize_script(
            {
                "title": f"{tema_limpo} | Guia Tático",
                "hook": "Um único disparo na noite atrai toda a horda.",
                "description": f"Análise tática rápida sobre {tema_limpo} produzida no estúdio 3D do canal {canal_nome}.",
                "tags": ["project zomboid", "sobrevivencia", "guia tatico"],
                "video_format": vfmt,
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": "Um único alarme na primeira noite gera pânico e atrai toda a vizinhança.",
                        "visual_type": "hook",
                        "headline": tema_limpo.upper()[:46 if vfmt == "short_9_16" else 56],
                        "subheadline": "Alerta tático na safehouse",
                        "moodles": ["panic"],
                        "chart_data": [],
                        "camera_preset": "zoom_in",
                        "broll_tag": "",
                        "layout_variant": "hero_text",
                        "scene_mood": "urgent",
                        "environment": "city_street",
                        "highlight_words": ["alarme", "pânico"],
                        "chapter_title": "CAPÍTULO 01 · ALERTA" if vfmt == "long_16_9" else "",
                        "director": {
                            "room_id": "city_street_01",
                            "environment": "city_street",
                            "time_of_day": "night",
                            "lighting": "night_street",
                            "camera_framing": "wide_establishing",
                            "character_action": "idle_alert",
                            "character_facing": "camera_3_4",
                            "hand_item": "flashlight",
                            "focal_object": "car",
                            "hazard_state": "none",
                            "weather": "rain_night",
                            "props_tags": ["car", "stop_sign"],
                            "visual_beats": "Sobrevivente em alerta na rua escura com chuva fina.",
                        },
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
                        "layout_variant": "big_stat",
                        "scene_mood": "tense",
                        "environment": "city_street",
                        "highlight_words": ["som", "gatilho"],
                        "stat_callout": {"value": "98t", "label": "Raio da espingarda"},
                        "chapter_title": "CAPÍTULO 02 · COMPARATIVO" if vfmt == "long_16_9" else "",
                        "director": {
                            "room_id": "city_street_01",
                            "environment": "city_street",
                            "time_of_day": "night",
                            "lighting": "night_street",
                            "camera_framing": "medium_action",
                            "character_action": "walk",
                            "character_facing": "camera_3_4",
                            "hand_item": "flashlight",
                            "focal_object": "car",
                            "hazard_state": "none",
                            "weather": "rain_night",
                            "props_tags": ["car", "stop_sign"],
                            "visual_beats": "Mesma rua com enquadramento aproximado exibindo comparativo de som.",
                        },
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    if tpl["id"] == "kinetic_shorts":
        return normalize_script(
            {
                "title": f"{tema_limpo} em 60 Segundos",
                "hook": f"Ninguém te contou isso sobre {tema_limpo}.",
                "description": f"Corte rápido de alta retenção sobre {tema_limpo} no canal {canal_nome}.",
                "tags": ["shorts", "reels", "retencao", "viral"],
                "video_format": vfmt,
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": f"Pare tudo agora e veja o detalhe oculto sobre {tema_limpo}.",
                        "visual_type": "hook",
                        "headline": tema_limpo.upper()[:46],
                        "subheadline": "GANCHO EM 2 SEGUNDOS",
                        "moodles": [],
                        "chart_data": [],
                        "camera_preset": "zoom_in",
                        "broll_tag": "",
                        "layout_variant": "hero_text",
                        "scene_mood": "urgent",
                        "environment": "auto",
                        "highlight_words": ["detalhe", "oculto"],
                        "chapter_title": "CAPÍTULO 01 · GANCHO" if vfmt == "long_16_9" else "",
                    },
                    {
                        "id": "cena_2",
                        "narration": "Quem ajusta o ritmo nos primeiros segundos dobra a retenção final.",
                        "visual_type": "cta",
                        "headline": "DOBRE A RETENÇÃO INICIAL",
                        "subheadline": f"Siga {canal_nome}",
                        "moodles": [],
                        "chart_data": [],
                        "camera_preset": "dramatic",
                        "broll_tag": "",
                        "layout_variant": "big_stat",
                        "scene_mood": "revelation",
                        "environment": "auto",
                        "highlight_words": ["ritmo", "retenção"],
                        "stat_callout": {"value": "2x", "label": "Mais retenção inicial"},
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    if tpl["id"] == "doc_map_timeline":
        return normalize_script(
            {
                "title": f"Dossiê: {tema_limpo}",
                "hook": f"A linha do tempo real por trás de {tema_limpo}.",
                "description": f"Documentário investigativo com mapa e linha do tempo sobre {tema_limpo}.",
                "tags": ["documentario", "investigacao", "historia", "dossie"],
                "video_format": vfmt,
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": f"Os arquivos revelam onde tudo começou em {tema_limpo}.",
                        "visual_type": "hook",
                        "headline": f"ARQUIVO 01: {tema_limpo[:34]}",
                        "subheadline": "Coordenadas e ponto de origem",
                        "moodles": [],
                        "chart_data": [],
                        "camera_preset": "overview",
                        "broll_tag": "",
                        "layout_variant": "dossier_card",
                        "scene_mood": "tense",
                        "environment": "auto",
                        "highlight_words": ["arquivos", "começou"],
                        "chapter_title": "CAPÍTULO 01 · ORIGEM" if vfmt == "long_16_9" else "",
                    },
                    {
                        "id": "cena_2",
                        "narration": "A rota traçada no mapa explica o desfecho que poucos perceberam.",
                        "visual_type": "info",
                        "headline": "A VIRADA NA LINHA DO TEMPO",
                        "subheadline": "Comparativo de impacto histórico",
                        "moodles": [],
                        "chart_data": [
                            {"label": "Fase Inicial", "value": 24, "max": 100, "color": "#94A3B8", "unit": "pts"},
                            {"label": "Ponto Crítico", "value": 88, "max": 100, "color": "#DC2626", "unit": "pts"},
                        ],
                        "camera_preset": "pan_right",
                        "broll_tag": "",
                        "layout_variant": "timeline_step",
                        "scene_mood": "revelation",
                        "environment": "auto",
                        "highlight_words": ["rota", "desfecho"],
                        "chapter_title": "CAPÍTULO 02 · VIRADA" if vfmt == "long_16_9" else "",
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    if tpl["id"] == "data_ui_explainer":
        return normalize_script(
            {
                "title": f"{tema_limpo}: Os Números Explicados",
                "hook": f"Os 3 indicadores decisivos sobre {tema_limpo}.",
                "description": f"Explicação visual com gráficos e métricas sobre {tema_limpo}.",
                "tags": ["dados", "financas", "tecnologia", "explainer"],
                "video_format": vfmt,
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": f"Veja os números que realmente definem {tema_limpo}.",
                        "visual_type": "hook",
                        "headline": tema_limpo[:46 if vfmt == "short_9_16" else 54],
                        "subheadline": "Painel de indicadores principais",
                        "moodles": [],
                        "chart_data": [
                            {"label": "Eficiência", "value": 86, "max": 100, "color": "#38BDF8", "unit": "%"},
                            {"label": "Custo Relativo", "value": 28, "max": 100, "color": "#4ADE80", "unit": "%"},
                        ],
                        "camera_preset": "overview",
                        "broll_tag": "",
                        "layout_variant": "split_compare",
                        "scene_mood": "revelation",
                        "environment": "auto",
                        "highlight_words": ["números", "definem"],
                        "chapter_title": "CAPÍTULO 01 · PANORAMA" if vfmt == "long_16_9" else "",
                    },
                    {
                        "id": "cena_2",
                        "narration": "Comparando as três métricas fica claro onde está o maior retorno.",
                        "visual_type": "chart",
                        "headline": "COMPARATIVO DE RETORNO",
                        "subheadline": "Benchmark atualizado",
                        "moodles": [],
                        "chart_data": [
                            {"label": "Base", "value": 34, "max": 100, "color": "#64748B", "unit": "%"},
                            {"label": "Otimizado", "value": 72, "max": 100, "color": "#38BDF8", "unit": "%"},
                            {"label": "Escala Total", "value": 95, "max": 100, "color": "#22D3EE", "unit": "%"},
                        ],
                        "camera_preset": "zoom_in",
                        "broll_tag": "",
                        "layout_variant": "big_stat",
                        "scene_mood": "calm",
                        "environment": "auto",
                        "highlight_words": ["métricas", "retorno"],
                        "stat_callout": {"value": "95%", "label": "Escala otimizada"},
                        "chapter_title": "CAPÍTULO 02 · RESULTADOS" if vfmt == "long_16_9" else "",
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    if tpl["id"] == "collage_storytelling":
        return normalize_script(
            {
                "title": f"Por Que {tema_limpo} Muda Tudo",
                "hook": f"Uma história visual sobre {tema_limpo}.",
                "description": f"Storytelling editorial estilo colagem sobre {tema_limpo}.",
                "tags": ["editorial", "storytelling", "curiosidades"],
                "video_format": vfmt,
                "scenes": [
                    {
                        "id": "cena_1",
                        "narration": f"Existe um detalhe curioso escondido por trás de {tema_limpo}.",
                        "visual_type": "hook",
                        "headline": tema_limpo[:46 if vfmt == "short_9_16" else 54],
                        "subheadline": "Recorte editorial especial",
                        "moodles": [],
                        "chart_data": [],
                        "camera_preset": "overview",
                        "broll_tag": "",
                        "layout_variant": "dossier_card",
                        "scene_mood": "revelation",
                        "environment": "auto",
                        "highlight_words": ["detalhe", "escondido"],
                        "chapter_title": "CAPÍTULO 01 · CONTEXTO" if vfmt == "long_16_9" else "",
                    },
                    {
                        "id": "cena_2",
                        "narration": "Quando colocamos as evidências lado a lado, o padrão salta aos olhos.",
                        "visual_type": "chart",
                        "headline": "AS EVIDÊNCIAS NA MESA",
                        "subheadline": "Contraste visual",
                        "moodles": [],
                        "chart_data": [
                            {"label": "Antes", "value": 29, "max": 100, "color": "#78716C", "unit": "%"},
                            {"label": "Depois", "value": 91, "max": 100, "color": "#EAB308", "unit": "%"},
                        ],
                        "camera_preset": "pan_left",
                        "broll_tag": "",
                        "layout_variant": "split_compare",
                        "scene_mood": "calm",
                        "environment": "auto",
                        "highlight_words": ["evidências", "padrão"],
                    },
                ],
            },
            tema=tema_limpo,
            template_type=tpl["id"],
            video_format=vfmt,
        )

    return normalize_script(
        {
            "title": tema_limpo,
            "hook": f"Veja o dado principal sobre {tema_limpo}.",
            "description": f"Resumo visual rápido sobre {tema_limpo} para o canal {canal_nome}.",
            "tags": ["analise", "dados", "growth engine"],
            "video_format": vfmt,
            "scenes": [
                {
                    "id": "cena_1",
                    "narration": f"Entenda em segundos o ponto central sobre {tema_limpo}.",
                    "visual_type": "hook",
                    "headline": tema_limpo[:48 if vfmt == "short_9_16" else 64],
                    "subheadline": f"Análise visual · {canal_nome}",
                    "moodles": [],
                    "chart_data": [],
                    "camera_preset": "overview",
                    "broll_tag": "",
                    "layout_variant": "hero_text",
                    "scene_mood": "urgent",
                    "environment": "auto",
                    "highlight_words": ["segundos", "central"],
                    "chapter_title": "CAPÍTULO 01 · ABERTURA" if vfmt == "long_16_9" else "",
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
                    "layout_variant": "big_stat",
                    "scene_mood": "revelation",
                    "environment": "auto",
                    "highlight_words": ["números", "diferença"],
                    "stat_callout": {"value": "94%", "label": "Com DNA visual"},
                    "chapter_title": "CAPÍTULO 02 · DADOS" if vfmt == "long_16_9" else "",
                },
            ],
        },
        tema=tema_limpo,
        template_type=tpl["id"],
        video_format=vfmt,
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
    video_format: Optional[str] = None,
) -> Dict[str, Any]:
    if isinstance(raw_script, str):
        raw_script = json.loads(raw_script)
    if not isinstance(raw_script, dict):
        raise ValueError("O roteiro deve ser um objeto JSON válido.")

    raw_scenes = raw_script.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("O roteiro precisa conter ao menos uma cena em 'scenes'.")

    vfmt = normalize_video_format(video_format or raw_script.get("video_format"))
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

        sc_entry: Dict[str, Any] = {
            "id": str(raw_scene.get("id") or f"cena_{idx}").strip(),
            "narration": narration,
            "visual_type": visual_type,
            "headline": headline,
            "subheadline": subheadline,
            "moodles": moodles,
            "chart_data": chart_data,
            "camera_preset": camera_preset,
            "broll_tag": broll_tag,
            "layout_variant": str(raw_scene.get("layout_variant") or "").strip().lower(),
            "scene_mood": str(raw_scene.get("scene_mood") or "").strip().lower(),
            "environment": str(raw_scene.get("environment") or "").strip().lower(),
            "highlight_words": raw_scene.get("highlight_words"),
            "stat_callout": raw_scene.get("stat_callout"),
            "chapter_title": str(raw_scene.get("chapter_title") or "").strip(),
        }
        if isinstance(raw_scene.get("director"), dict):
            sc_entry["director"] = dict(raw_scene["director"])
        if isinstance(raw_scene.get("visual_elements"), dict):
            sc_entry["visual_elements"] = dict(raw_scene["visual_elements"])
        if isinstance(raw_scene.get("step"), dict):
            sc_entry["step"] = dict(raw_scene["step"])
        scenes.append(sc_entry)

    if not scenes:
        raise ValueError("Nenhuma cena válida encontrada no roteiro.")

    scenes = apply_scene_director_defaults(scenes, video_format=vfmt)

    tags_raw = raw_script.get("tags") or []
    tags = (
        [str(t).strip() for t in tags_raw if str(t).strip()]
        if isinstance(tags_raw, list)
        else []
    )
    title = str(raw_script.get("title") or tema or scenes[0]["headline"]).strip()
    hook = str(raw_script.get("hook") or scenes[0]["narration"]).strip()
    description = str(raw_script.get("description") or "").strip()

    normalized = {
        "title": title,
        "hook": hook,
        "description": description,
        "tags": tags,
        "template_type": get_template_info(template_type)["id"],
        "video_format": vfmt,
        "scenes": scenes,
    }
    for key in ("cast_bible", "key_props"):
        if isinstance(raw_script.get(key), list) and raw_script[key]:
            normalized[key] = raw_script[key]
    for key in ("script_structure", "duration_profile", "blueprint"):
        if raw_script.get(key):
            normalized[key] = raw_script[key]
    # O tema declara gênero, idade e espécie do protagonista; o título gerado pode não repetir.
    theme = str(raw_script.get("tema") or tema or "").strip()
    if theme:
        normalized["tema"] = theme
    if normalized["template_type"] == UNIVERSAL_TEMPLATE_ID:
        return apply_style_to_script(normalized, resolve_style_id(raw_script.get("style_id")))
    return normalized


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    return extract_and_repair_json(raw_text)


def call_llm_chat(
    messages: List[Dict[str, str]],
    temperature: float = 0.5,
    repeat_penalty: Optional[float] = None,
    frequency_penalty: Optional[float] = None,
    timeout: Optional[int] = None,
    response_schema: Optional[Dict[str, Any]] = None,
    model_override: str = "",
) -> str:
    """Chama endpoint OpenAI-compatible com fallback seguro caso parâmetros extras anti-loop sejam recusados."""
    # Um modelo de 14B local leva de 1 a 4 minutos num roteiro com palco.
    timeout = timeout or int(os.environ.get("VF_LLM_TIMEOUT_SEC") or 600)
    base_url, model, api_key = _resolve_llm_config()
    model = model_override or model
    endpoint = _validate_http_endpoint(f"{base_url}/chat/completions")

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    base_payload: Dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "messages": messages,
    }
    full_payload = dict(base_payload)
    if frequency_penalty is not None:
        full_payload["frequency_penalty"] = float(frequency_penalty)
    if repeat_penalty is not None:
        full_payload["repeat_penalty"] = float(repeat_penalty)

    if response_schema:
        # Saída estruturada (Ollama e OpenAI): o modelo não consegue pular etapa nem inventar id.
        full_payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "saida", "strict": True, "schema": response_schema}}

    def _send(body: Dict[str, Any]) -> str:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
        parsed_resp = json.loads(raw)
        choices = parsed_resp.get("choices") or []
        content = choices[0].get("message", {}).get("content", "") if choices else ""
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        return str(content)

    try:
        return _send(full_payload)
    except urllib.error.HTTPError as exc:
        if exc.code in {400, 422} and full_payload != base_payload:
            dropped = ", ".join(sorted(set(full_payload) - set(base_payload)))
            registrar_log(f"[VideoFactory] LLM recusou o pedido (HTTP {exc.code}); repetindo sem esquema/extras: {dropped}.")
            try:
                return _send(base_payload)
            except urllib.error.HTTPError as exc2:
                detail2 = exc2.read().decode("utf-8", errors="replace")[:400]
                raise RuntimeError(f"Erro HTTP {exc2.code} ao gerar roteiro via LLM em {endpoint}: {detail2}") from exc2
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Erro HTTP {exc.code} ao gerar roteiro via LLM em {endpoint}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Não foi possível conectar ao LLM em {endpoint}: {exc.reason}") from exc


def _format_dna_style_directive(dna_cfg: Dict[str, Any]) -> str:
    """Resume exclusivamente diretrizes de FORMA do DNA refinado (sem conteúdo literal)."""
    if not isinstance(dna_cfg, dict) or not dna_cfg:
        return "(sem DNA de estilo configurado)"
    parts: List[str] = []
    pc = dna_cfg.get("pacing") if isinstance(dna_cfg.get("pacing"), dict) else {}
    if pc:
        parts.append(
            f"Ritmo={pc.get('rhythm_label', 'medium')} ({pc.get('cuts_per_min', '—')} cortes/min, "
            f"gancho={pc.get('hook_cut_density_label', '—')}, ASL corpo={pc.get('body_asl_sec', '—')}s)"
        )
    an = dna_cfg.get("animation_style") if isinstance(dna_cfg.get("animation_style"), dict) else {}
    if an:
        parts.append(
            f"Câmera={an.get('camera_motion', 'slow_ken_burns')} | Energia={an.get('motion_energy', 'medium')} | Corte={an.get('cut_style', 'hard_cut')}"
        )
    tr = dna_cfg.get("transitions") if isinstance(dna_cfg.get("transitions"), dict) else {}
    if tr:
        parts.append(f"Transição={tr.get('primary', 'hard_cut')} ({tr.get('duration_ms', 0)}ms)")
    cp = dna_cfg.get("captions") if isinstance(dna_cfg.get("captions"), dict) else {}
    if cp:
        parts.append(
            f"Legendas={cp.get('emphasis_style', 'keyword_color')}/{cp.get('position', 'bottom_safe')} (máx {cp.get('max_words_per_line', 3)} palavras/linha)"
        )
    fo = dna_cfg.get("framing_and_overlays") if isinstance(dna_cfg.get("framing_and_overlays"), dict) else {}
    if fo:
        parts.append("Overlays=apenas contextuais (HUD fixo proibido)")
    cc = dna_cfg.get("color_and_contrast") if isinstance(dna_cfg.get("color_and_contrast"), dict) else {}
    if cc:
        parts.append(f"Grade={cc.get('grade_mood', 'dark_cinematic')}")
    parts.extend(continuous_directives(dna_cfg))
    return " · ".join(parts) if parts else "(sem blocos de estilo estruturados)"


def lengthen_narrations(script: Dict[str, Any], target_sec: int, llm_caller: Any) -> Dict[str, Any]:
    """Falas curtas demais para a duração pedida voltam uma vez ao LLM; só entra a versão que cabe e não estoura o tempo."""
    scenes = script["scenes"]
    count = lambda text: len(str(text or "").split())
    wanted = round(target_sec * 2.4)
    total = sum(count(s["narration"]) for s in scenes)
    if total >= wanted * 0.8:
        return script
    # O modelo local entrega cerca de um terço a menos do que se pede.
    low = max(8, round(wanted * 1.35 / len(scenes)) - 2)
    story = "\n".join(f"{s['id']}: {s['narration']}" for s in scenes)
    prompt = (
        f"Esta narração de vídeo tem {total} palavras e precisa de cerca de {round(wanted * 1.35)}. Reescreva cada fala com {low} a {low + 6} palavras em PT-BR falado, "
        "mantendo a ordem e os acontecimentos, com detalhes concretos de lugar, som e ação. Não use frases vagas, não repita falas e não invente estatística. "
        f"A última fala entrega a resposta da história: diga exatamente quem, o quê ou por quê; é proibido terminar em 'segredo' ou 'mistério' sem explicá-lo.\n\n{story}\n\n"
        'Retorne {"scenes": [{"id": "cena_1", "narration": "..."}]} com todas as cenas.'
    )
    try:
        answer = extract_and_repair_json(llm_caller([{"role": "system", "content": "Você é roteirista. Responda EXCLUSIVAMENTE com JSON válido."}, {"role": "user", "content": prompt}]))
    except (ValueError, RuntimeError, OSError):
        return script
    items = answer.get("scenes") if isinstance(answer, dict) and isinstance(answer.get("scenes"), list) else []
    longer = {str(i.get("id")): str(i.get("narration") or "").strip() for i in items if isinstance(i, dict)}
    result = {**script, "scenes": [{**s, "narration": longer.get(s["id"]) or s["narration"]} for s in scenes]}
    check = validate_script(result, video_format=script["video_format"], target_duration_sec=target_sec, template_type=script["template_type"])
    if not check["valid"] or sum(count(s["narration"]) for s in result["scenes"]) <= total:
        return script
    report = {**(script.get("guard_report") or {}), "estimated_duration_sec": check["estimated_duration_sec"]}
    return {**result, "guard_report": report, **({"hook": result["scenes"][0]["narration"]} if script.get("hook") == scenes[0]["narration"] else {})}


def generate_script(
    channel: Dict[str, Any],
    tema: str,
    template_type: str = "dna_2d",
    video_format: Optional[str] = None,
    duracao_alvo_seg: Optional[int] = None,
    anti_hallucination: bool = True,
    style_id: Optional[str] = None,
    script_structure: Optional[str] = None,
    duration_profile: Optional[str] = None,
    briefing: str = "",
) -> Dict[str, Any]:
    """Gera roteiro JSON estruturado via LLM OpenAI-compatible com guarda anti-alucinação/loop."""
    tpl = get_template_info(template_type)
    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    aspect = aspect_ratio_for_video_format(vfmt)
    tema_limpo = str(tema or "").strip()
    if not tema_limpo:
        raise ValueError("Informe um tema para gerar o roteiro.")

    dna_md, dna_cfg = _load_channel_dna(channel)
    recent_topics = [
        item["tema"] for item in list_topic_history(int(channel["id"]), limit=20)
    ]
    if tpl["id"] == UNIVERSAL_TEMPLATE_ID and script_structure in SCRIPT_STRUCTURES:
        return _plan_script(
            channel, tema_limpo, vfmt, resolve_style_id(style_id, channel.get("style_id"), dna_cfg.get("style_id")),
            script_structure, resolve_profile(duration_profile, vfmt), briefing, recent_topics,
        )
    if duracao_alvo_seg is not None and int(duracao_alvo_seg) >= 5:
        target_sec = int(duracao_alvo_seg)
    elif vfmt == "short_9_16":
        target_sec = min(58, max(15, int(channel.get("duracao_alvo_seg") or 45)))
    else:
        target_sec = max(30, int(channel.get("duracao_alvo_seg") or 120))
    approx_scenes = max(3, min(12 if vfmt == "long_16_9" else 7, round(target_sec / (8 if vfmt == "long_16_9" else 6))))

    system_prompt = (
        "Você é um roteirista sênior de vídeos para YouTube, Reels, TikTok e Kwai no Brasil. "
        "Responda EXCLUSIVAMENTE com um objeto JSON válido (sem comentários fora do JSON e sem rubricas entre colchetes), em PT-BR."
    )

    format_rules = (
        "FORMATO CURTO VERTICAL (9:16 — Shorts/Reels/TikTok/Kwai, <= 58s e <= 145 palavras no total): "
        "Cenas curtas de 3–6s, gancho explosivo nos primeiros 2 segundos, 1 foco visual por cena, "
        "`headline` <= 48 chars, `scene_mood` preferencialmente 'urgent' ou 'tense', sem repetir o mesmo `layout_variant` em cenas seguidas."
        if vfmt == "short_9_16"
        else "FORMATO LONGO HORIZONTAL (16:9 — YouTube/Facebook): "
        "Cenas de 8–16s, variação obrigatória de `layout_variant` (NUNCA repita dois seguidos para evitar fadiga visual), "
        "`headline` <= 64 chars e `chapter_title` curto nas viradas de bloco/capítulo."
    )

    extra_tpl = ""
    if tpl["id"] == "pz_3d_isometric":
        dossier_block = ""
        try:
            from core.video_factory.pz_dossier import get_contextual_dossier_prompt

            dossier_block = get_contextual_dossier_prompt(tema_limpo, max_chars=900)
        except Exception:
            dossier_block = ""
        extra_tpl = (
            "Como o template é Project Zomboid 3D Isométrico, escolha o ambiente que REALMENTE combina com o tema "
            "(mato/floresta, horta, fazenda, bunker, militar, prédio, mercado, hospital, posto, rua ou casa — NUNCA force casa quando o tema for floresta, horta ou bunker!). "
            "Mantenha `narration` curta e natural para TTS, sem rubricas visuais, e preencha `director` COMPLETO em TODAS as cenas (13 campos obrigatórios). "
            "Repita exatamente o mesmo `director.room_id` em cenas consecutivas que ocorram no mesmo local para manter continuidade visual. "
            "Coerência de ação e item: em negações (ex.: 'sem extintor', 'abandone a base'), use `hand_item: \"none\"` e `character_action: \"run\"` ou `\"idle_alert\"` (NUNCA equipe pé de cabra ou machado sem citar a arma). Em `house_exterior` com fogo, NUNCA use `climb_window` (use `run` afastando-se da casa). "
            "Quando a cena mostrar um processo em etapas (ex.: colocar lata -> faíscas -> fogo + recuo), preencha opcionalmente `director.beats` com 2 a 3 passos (`at` em 0.0..0.95, `action`, `facing`, `hazard`, `hand_item`). "
            "Retorne `moodles: []` sempre que a cena NÃO mencionar explicitamente um estado/sintoma na fala (máximo 2 por cena; valores: panic, hunger, thirst, bleeding, pain, infected, exhausted, heavy_load). "
            "Inclua `camera_preset` (overview, orbit, zoom_in, pan_left, pan_right, dramatic) e ao menos "
            "uma cena com `chart_data` comparativo (2 a 4 itens com label, value, max, color, unit)."
        )
        if dossier_block:
            extra_tpl = f"{dossier_block}\n\n{extra_tpl}"
    elif tpl["id"] in {"data_ui_explainer", "doc_map_timeline", "collage_storytelling"}:
        extra_tpl = (
            "Inclua manchetes curtas e fortes (`headline`), subtítulos contextuais (`subheadline`) e ao menos "
            "uma cena com `chart_data` estruturado (2 a 4 métricas com label, value, max, unit)."
        )

    universal = tpl["id"] == UNIVERSAL_TEMPLATE_ID
    if universal:
        style_id = resolve_style_id(style_id, channel.get("style_id"), dna_cfg.get("style_id"))
        scene_example, scene_rules = universal_scene_prompt(style_id, staged=False)
        extra_tpl = f"{style_prompt_block(style_id)}\n{scene_rules}"
        # A voz lê cerca de 2,4 palavras por segundo.
        spoken = max(8, round(target_sec * 2.4 / approx_scenes) - 3)
        # O modelo imita o tamanho do texto de exemplo, não o número pedido nas regras.
        scene_example = scene_example.replace(
            "Texto natural falado nesta cena",
            f"Fala natural de {spoken} a {spoken + 6} palavras, com um fato concreto da história e um motivo para querer ouvir a próxima cena",
        )
        format_rules = (
            f"FORMATO CURTO VERTICAL (9:16): no máximo 58s e 145 palavras no total, {approx_scenes} cenas com `narration` de {spoken} a {spoken + 6} palavras cada, "
            "gancho forte na primeira frase, 1 ideia por cena."
            if vfmt == "short_9_16"
            else "FORMATO LONGO HORIZONTAL (16:9): cenas de 8–16s e `chapter_title` curto nas viradas de bloco."
        )

    user_prompt = (
        f"Canal: {channel.get('nome', '')}\n"
        f"Nicho: {channel.get('nicho', '') or 'geral'}\n"
        f"Público-alvo: {channel.get('publico_alvo', '') or 'público geral'}\n"
        f"Tom de voz: {channel.get('tom_de_voz', '') or 'direto e envolvente'}\n"
        f"Formato: {vfmt} ({aspect}) | Duração alvo: {target_sec}s (~{approx_scenes} cenas)\n"
        f"Template visual: {tpl['nome']} ({tpl['id']})\n"
        f"Tema solicitado: {tema_limpo}\n\n"
        f"{format_rules}\n"
        f"Temas recentes já publicados (evite repetir abordagem idêntica): {json.dumps(recent_topics, ensure_ascii=False)}\n\n"
        f"Diretriz de FORMA do canal (aplique ritmo, câmera, transições e legendas; nunca copie tema de referência):\n{_format_dna_style_directive(dna_cfg)}\n\n"
        f"{extra_tpl}\n\n"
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
        '      "broll_tag": "",\n'
        '      "layout_variant": "hero_text | split_compare | big_stat | timeline_step | dossier_card | clean_broll",\n'
        '      "scene_mood": "tense | calm | urgent | revelation",\n'
        '      "environment": "safehouse_kitchen | safehouse_living | safehouse_bedroom | corridor_interior | city_street | alley_urban | apartment_building | store_supermarket | hospital_clinic | gas_station | house_exterior | bunker_basement | military_outpost | forest_woods | farm_barn | vegetable_garden",\n'
        '      "highlight_words": ["1 a 3 palavras exatas da narration"],\n'
        '      "stat_callout": {"value": "-95%", "label": "Dano corpo a corpo"},\n'
        '      "chapter_title": "Opcional em 16:9",\n'
        '      "director": {\n'
        '        "room_id": "identificador_unico_do_local (ex.: garden_01, forest_01, bunker_01, kitchen_01)",\n'
        '        "environment": "um dos 16 ambientes acima (coerente com o tema real da cena)",\n'
        '        "time_of_day": "day | dusk | night",\n'
        '        "lighting": "daylight | overcast_outdoor | warm_indoor | fire_glow | flashlight_dark | night_street",\n'
        '        "camera_framing": "wide_establishing | medium_action | closeup_focal | low_tension",\n'
        '        "character_action": "idle_alert | loot_mid | loot_low | walk | run | sneak | climb_window | open_door | shove | melee_swing | firearm_aim | firearm_shoot | reload | bandage | cook | eat_drink | carpentry_build | farm_dig | chop_tree | panic",\n'
        '        "character_facing": "camera_3_4 | focal_object | window",\n'
        '        "hand_item": "none | canned_soup | extinguisher | crowbar | axe | water_bottle | pan | flashlight | bandage | handgun | hammer | shovel",\n'
        '        "focal_object": "none | microwave | stove | fridge | counter | window | door | wall_wood | crops | campfire | crates | car",\n'
        '        "hazard_state": "none | sparks | fire_small | fire_spreading | smoke_only",\n'
        '        "weather": "none | rain_day | rain_night",\n'
        '        "props_tags": ["ate 4 tags curtas ex.: crops, wooden_fence, crates, generator, trees, campfire"],\n'
        '        "scene_fx": ["opcional, 0 a 2 efeitos: smoke | dust_puff | muzzle_flash | blood_splat"],\n'
        '        "visual_beats": "Frase curta de direção visual em PT-BR (não entra na narration)",\n'
        '        "beats": [{"at": 0.0, "action": "idle_alert", "facing": "focal_object", "hazard": "none", "hand_item": "none"}]\n'
        '      }\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )

    if universal:
        # Mesmo cabeçalho do prompt, com o esquema enxuto que a composição universal usa.
        head = user_prompt.split("Retorne EXATAMENTE este esquema JSON:")[0]
        user_prompt = (
            f"{head}Retorne EXATAMENTE este esquema JSON:\n"
            '{"title": "Título forte em PT-BR", "hook": "Frase de gancho dos primeiros 3 segundos", '
            '"description": "Descrição curta para YouTube", "tags": ["tag1", "tag2"], '
            f'{BIBLE_SCHEMA + ", " if supports_stage(style_id) else ""}"scenes": [{scene_example}]}}\n'
        )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    # Última resposta da etapa da história: a guarda devolve só os campos que conhece, e o elenco vem dela.
    draft: Dict[str, Any] = {}

    def _finish(script: Dict[str, Any]) -> Dict[str, Any]:
        if not universal:
            return script
        script = lengthen_narrations(script, target_sec, lambda msgs: call_llm_chat(msgs, temperature=0.6))
        script["tema"] = tema_limpo
        if supports_stage(style_id):
            script = attach_bible(script, draft, lambda msgs: call_llm_chat(msgs, temperature=0.3), load_cast(channel.get("slug")))
            script = direct_scenes(script, lambda msgs: call_llm_chat(msgs, temperature=0.6))
        script["semantic_manifest"] = build_manifest(script, lambda msgs: call_llm_chat(msgs, temperature=0.1))
        return _universal_finish(script, style_id)

    def _caller(msgs, attempt=0, repeat_penalty=None, frequency_penalty=None):
        content = call_llm_chat(
            msgs,
            temperature=0.5,
            repeat_penalty=repeat_penalty,
            frequency_penalty=frequency_penalty,
        )
        if universal and "cast_bible" in content:
            try:
                found = extract_and_repair_json(content)
            except ValueError:
                found = None
            if isinstance(found, dict):
                draft.update({k: found[k] for k in ("cast_bible", "key_props") if found.get(k)})
        return content

    if anti_hallucination:
        guarded_script, guard_report = generate_guarded_script(
            channel=channel,
            initial_messages=messages,
            llm_caller=_caller,
            video_format=vfmt,
            target_duration_sec=target_sec,
            template_type=tpl["id"],
            max_retries=3,
        )
        normalized = normalize_script(guarded_script, tema=tema_limpo, template_type=tpl["id"], video_format=vfmt)
        normalized["guard_report"] = guard_report
        return _finish(normalized)

    raw_content = _caller(messages)
    script_obj = extract_and_repair_json(raw_content)
    normalized = normalize_script(script_obj, tema=tema_limpo, template_type=tpl["id"], video_format=vfmt)
    check = validate_script(normalized, video_format=vfmt, target_duration_sec=target_sec, template_type=tpl["id"])
    normalized = normalize_script(check["sanitized_script"], tema=tema_limpo, template_type=tpl["id"], video_format=vfmt)
    normalized["guard_report"] = {
        "status": "validado" if check["valid"] else "aviso",
        "valid": check["valid"],
        "attempts": 1,
        "frozen_count": len(normalized["scenes"]),
        "fixed_from_scene": None,
        "issues_resolved": [],
        "warnings": [it["message"] for it in check["issues"]],
        "repaired_locally": False,
        "estimated_duration_sec": check["estimated_duration_sec"],
    }
    return _finish(normalized)


def _structured_llm(messages: List[Dict[str, str]], temperature: float, schema: Dict[str, Any]) -> str:
    return call_llm_chat(messages, temperature=temperature, response_schema=schema)


def _director_llm() -> Callable[[List[Dict[str, str]], float, Dict[str, Any]], str]:
    """Direção é só JSON: `VF_DIRECTOR_LLM_MODEL` deixa um modelo menor cuidar dela. Se falhar, o principal assume."""
    model = (os.environ.get("VF_DIRECTOR_LLM_MODEL") or "").strip()

    def call(messages: List[Dict[str, str]], temperature: float, schema: Dict[str, Any]) -> str:
        nonlocal model
        if model:
            try:
                return call_llm_chat(messages, temperature=temperature, response_schema=schema, model_override=model)
            except (RuntimeError, OSError, ValueError) as exc:
                registrar_log(f"[VideoFactory] Modelo de direção '{model}' indisponível ({str(exc)[:160]}); usando o modelo principal.")
                model = ""
        return _structured_llm(messages, temperature, schema)

    return call


def _plan_script(
    channel: Dict[str, Any], tema: str, vfmt: str, style_id: str, structure: str, profile: str, briefing: str, recent: List[str],
) -> Dict[str, Any]:
    """Blueprint, falas e direção em 4 chamadas (`script_planner`)."""
    story, report = write_story(channel, tema, structure, profile, _structured_llm, briefing=briefing, recent=recent)
    spoken = "\n".join(s["narration"] for s in story["scenes"])
    story["cast_bible"] = normalize_cast_bible(story.pop("cast_bible"), spoken, load_cast(channel.get("slug")), tema)
    story["key_props"] = normalize_key_props(story.pop("key_props"), spoken)
    started = time.monotonic()
    script = normalize_script({**story, "style_id": style_id}, tema=tema, template_type=UNIVERSAL_TEMPLATE_ID, video_format=vfmt)
    if supports_stage(style_id):
        calls: List[int] = []
        llm = _director_llm()

        def counted(messages: List[Dict[str, str]], temperature: float, schema: Dict[str, Any]) -> str:
            calls.append(1)
            return llm(messages, temperature, schema)

        script = direct_batches(script, counted)
        report["llm_calls"] += len(calls)
    report["direction_sec"] = round(time.monotonic() - started, 1)
    script = _universal_finish(script, style_id)
    script["guard_report"] = report
    return script


def _universal_finish(script: Dict[str, Any], style_id: str) -> Dict[str, Any]:
    # Rótulo interno nunca vira manchete, venha de onde vier.
    script = sanitize_headlines(drop_unspoken_facts(apply_style_to_script(script, style_id)))[0]
    # Direção pobre e itens fora do contrato aparecem juntos, por cena, para quem revisa o roteiro.
    for key, faults in script.pop("direction_issues", {}).items():
        script["stage_issues"] = {**(script.get("stage_issues") or {}), key: [*faults, *(script.get("stage_issues") or {}).get(key, [])]}
    return script


def regenerate_script_tail(
    channel: Dict[str, Any],
    base_script: Dict[str, Any],
    scene_index: int,
    video_format: Optional[str] = None,
    duracao_alvo_seg: Optional[int] = None,
    template_type: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Regenera cirurgicamente as cenas a partir de scene_index usando o LLM configurado e script_guard."""
    tpl_id = str(template_type or base_script.get("template_type") or "dna_2d").strip().lower()
    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    target_sec = int(duracao_alvo_seg or channel.get("duracao_alvo_seg") or (45 if vfmt == "short_9_16" else 120))

    def _caller(msgs, attempt=0, repeat_penalty=None, frequency_penalty=None):
        return call_llm_chat(
            msgs,
            temperature=0.55,
            repeat_penalty=repeat_penalty,
            frequency_penalty=frequency_penalty,
        )

    if base_script.get("script_structure") in SCRIPT_STRUCTURES and base_script.get("duration_profile") in DURATION_PROFILES:
        index = int(scene_index)
        rewritten = rewrite_from(channel, base_script, index, _structured_llm)
        style_id = resolve_style_id(base_script.get("style_id"), channel.get("style_id"))
        if supports_stage(style_id):
            # Só as cenas refeitas perdem o palco antigo.
            rewritten = direct_batches(rewritten, _director_llm(), start=index)
            rewritten.pop("direction_issues", None)
        normalized = _universal_finish(normalize_script(rewritten, tema=base_script.get("title") or "", template_type=tpl_id, video_format=vfmt), style_id)
        normalized, gate = run_gate(normalized)
        normalized["guard_report"] = apply_to_guard_report(
            {"status": "validado", "valid": True, "attempts": 1, "warnings": [], "fixed_from_scene": index}, gate
        )
        return normalized, normalized["guard_report"]

    fixed_script, guard_report = regenerate_from_scene(
        channel=channel,
        base_script=base_script,
        scene_index=int(scene_index),
        llm_caller=_caller,
        video_format=vfmt,
        target_duration_sec=target_sec,
        template_type=tpl_id,
        max_retries=3,
    )
    normalized = normalize_script(fixed_script, tema=base_script.get("title") or "", template_type=tpl_id, video_format=vfmt)
    normalized["guard_report"] = guard_report
    return normalized, guard_report


def _normalize_topic_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _is_topic_duplicate(candidate: str, used_topics: List[str], used_hashes: set) -> bool:
    cand_clean = str(candidate or "").strip()
    if not cand_clean:
        return True
    if hash_topic(cand_clean) in used_hashes:
        return True
    cand_norm = _normalize_topic_key(cand_clean)
    if not cand_norm:
        return True
    cand_tokens = set(cand_norm.split())
    for prev in used_topics:
        prev_norm = _normalize_topic_key(prev)
        if prev_norm == cand_norm:
            return True
        prev_tokens = set(prev_norm.split())
        if cand_tokens and prev_tokens:
            overlap = len(cand_tokens & prev_tokens) / max(len(cand_tokens), len(prev_tokens))
            if overlap >= 0.8:
                return True
    return False


def suggest_next_topic(channel: Dict[str, Any], allow_llm: bool = True) -> str:
    """Sugere um tema inédito para o canal evitando repetições em vf_topics_history."""
    channel_id = int(channel["id"])
    history = list_topic_history(channel_id, limit=50)
    used_topics = [str(item.get("tema") or "") for item in history if item.get("tema")]
    used_hashes = {str(item.get("hash_tema") or "") for item in history if item.get("hash_tema")}

    nicho = str(channel.get("nicho") or "").strip() or "Estratégia e Sobrevivência"
    publico = str(channel.get("publico_alvo") or "").strip() or "público geral"
    tom = str(channel.get("tom_de_voz") or "").strip() or "direto e envolvente"
    default_tpl = str(channel.get("default_template") or "dna_2d").strip().lower()

    if allow_llm:
        base_url, model, api_key = _resolve_llm_config()
        endpoint = _validate_http_endpoint(f"{base_url}/chat/completions")
        prompt = (
            f"Gere EXATAMENTE 1 tema inédito e chamativo (em PT-BR, até 70 caracteres) para um vídeo do canal '{channel.get('nome', '')}'.\n"
            f"Nicho: {nicho} | Público: {publico} | Tom: {tom} | Template: {default_tpl}.\n"
            f"NÃO repita nem reformule nenhum destes temas já usados: {json.dumps(used_topics[:25], ensure_ascii=False)}.\n"
            'Retorne apenas JSON: {"tema": "..."}'
        )
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(
                {
                    "model": model,
                    "temperature": 0.75,
                    "messages": [
                        {"role": "system", "content": "Responda somente com JSON válido contendo a chave 'tema'."},
                        {"role": "user", "content": prompt},
                    ],
                },
                ensure_ascii=False,
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            content = (parsed.get("choices") or [{}])[0].get("message", {}).get("content", "")
            obj = _extract_json_object(str(content))
            candidate = str(obj.get("tema") or "").strip()
            if candidate and not _is_topic_duplicate(candidate, used_topics, used_hashes):
                return candidate[:90]
        except Exception:
            pass

    # Fallback determinístico local garantidamente inédito
    if default_tpl == "pz_3d_isometric" or "zomboid" in nicho.lower():
        pool = [
            "Os 3 erros fatais na primeira noite em Knox County",
            "Raio de som das armas: quando atirar vira sentença",
            "Como montar uma safehouse impenetrável em 48 horas",
            "Sinais silenciosos de infecção e exaustão que matam veteranos",
            "Sobrecarga vs. mobilidade: o peso ideal da mochila tática",
            "A regra da água e energia antes do apagão total",
            "Por que alarmes de carro destroem sua rota de fuga",
            "Checklist de sobrevivência para enfrentar o inverno rigoroso",
        ]
    else:
        pool = [
            f"O erro invisível que trava iniciantes em {nicho}",
            f"3 padrões reais que multiplicam resultados em {nicho}",
            f"O que ninguém te conta sobre começar certo em {nicho}",
            f"Comparativo prático: amador vs. avançado em {nicho}",
            f"Guia direto dos 5 fundamentos essenciais de {nicho}",
            f"Os bastidores dos números que realmente importam em {nicho}",
            f"Como evitar as armadilhas mais comuns em {nicho}",
            f"Estratégia prática para evoluir rápido em {nicho}",
        ]

    for candidate in pool:
        if not _is_topic_duplicate(candidate, used_topics, used_hashes):
            return candidate

    counter = len(used_topics) + 1
    while True:
        fallback = f"Episódio #{counter}: Guia prático de {nicho}"
        if not _is_topic_duplicate(fallback, used_topics, used_hashes):
            return fallback
        counter += 1


def _truncate_seo_title(title: str, limit: int = 95) -> str:
    clean = re.sub(r"\s+", " ", str(title or "")).strip()
    if len(clean) <= limit:
        return clean
    cut = clean[: max(1, limit - 3)].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0].rstrip()
    return f"{cut}..."


def _build_hashtags(tags: List[str], nicho: str) -> List[str]:
    result: List[str] = []
    seen = set()
    candidates = list(tags) + ([nicho] if nicho else [])
    for raw in candidates:
        word = re.sub(r"[^A-Za-z0-9À-ÿ]+", "", str(raw or "").strip())
        if len(word) < 3:
            continue
        tag = f"#{word[:28]}"
        low = tag.casefold()
        if low in seen:
            continue
        seen.add(low)
        result.append(tag)
        if len(result) >= 4:
            break
    return result


def generate_youtube_metadata(
    channel: Dict[str, Any],
    script_data: Dict[str, Any],
    scenes_timing: Optional[List[Dict[str, Any]]] = None,
    use_llm: bool = False,
) -> Dict[str, Any]:
    """Gera metadados SEO otimizados (yt_title <= 95 chars, yt_description com capítulos/hashtags, yt_tags[])."""
    nicho = str(channel.get("nicho") or "").strip()
    canal_nome = str(channel.get("nome") or "Canal").strip()
    raw_title = str(script_data.get("title") or script_data.get("hook") or f"Vídeo {canal_nome}").strip()
    yt_title = _truncate_seo_title(raw_title, limit=95)

    scenes = script_data.get("scenes") or []
    summary = str(script_data.get("description") or "").strip()
    if not summary:
        hook = str(script_data.get("hook") or "").strip()
        summary = hook or f"Análise completa produzida para o canal {canal_nome}."

    chapters_lines: List[str] = []
    if scenes_timing and len(scenes_timing) >= 2:
        for idx, timing in enumerate(scenes_timing):
            sec = max(0, int(round(float(timing.get("start_sec", 0)))))
            mm, ss = divmod(sec, 60)
            label = (
                str(scenes[idx].get("headline") or f"Parte {idx + 1}").strip()
                if idx < len(scenes)
                else f"Parte {idx + 1}"
            )
            chapters_lines.append(f"{mm:02d}:{ss:02d} {label[:60]}")

    raw_tags = list(script_data.get("tags") or [])
    if nicho:
        raw_tags.append(nicho)
    if canal_nome:
        raw_tags.append(canal_nome)
    if str(script_data.get("template_type") or "") == "pz_3d_isometric":
        raw_tags.extend(["project zomboid", "sobrevivencia", "dicas"])

    yt_tags: List[str] = []
    seen_tags = set()
    for t in raw_tags:
        clean_t = re.sub(r"\s+", " ", str(t or "").strip())[:30]
        if not clean_t or clean_t.casefold() in seen_tags:
            continue
        seen_tags.add(clean_t.casefold())
        yt_tags.append(clean_t)
        if len(yt_tags) >= 15:
            break

    hashtags = _build_hashtags(yt_tags, nicho)
    desc_parts = [summary]
    if chapters_lines:
        desc_parts.append("Capítulos:\n" + "\n".join(chapters_lines))
    if hashtags:
        desc_parts.append(" ".join(hashtags))
    yt_description = "\n\n".join(part for part in desc_parts if part).strip()

    if use_llm:
        try:
            base_url, model, api_key = _resolve_llm_config()
            endpoint = _validate_http_endpoint(f"{base_url}/chat/completions")
            headers = {"Content-Type": "application/json", "Accept": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(
                    {
                        "model": model,
                        "temperature": 0.4,
                        "messages": [
                            {"role": "system", "content": "Retorne somente JSON válido em PT-BR para SEO de YouTube."},
                            {
                                "role": "user",
                                "content": (
                                    f"Otimize para CTR em PT-BR o vídeo do canal '{canal_nome}' (nicho: {nicho}).\n"
                                    f"Título base: {yt_title}\nResumo: {summary}\n"
                                    'Retorne JSON: {"yt_title": "<=95 chars", "yt_description": "...", "yt_tags": ["..."]}'
                                ),
                            },
                        ],
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            content = (parsed.get("choices") or [{}])[0].get("message", {}).get("content", "")
            llm_meta = _extract_json_object(str(content))
            if llm_meta.get("yt_title"):
                yt_title = _truncate_seo_title(str(llm_meta["yt_title"]), limit=95)
            if llm_meta.get("yt_description"):
                yt_description = str(llm_meta["yt_description"]).strip()
            if isinstance(llm_meta.get("yt_tags"), list) and llm_meta["yt_tags"]:
                yt_tags = [str(x).strip()[:30] for x in llm_meta["yt_tags"] if str(x).strip()][:15]
        except Exception:
            pass

    return {
        "yt_title": yt_title,
        "yt_description": yt_description,
        "yt_tags": yt_tags,
    }


def _short_ctr_headline(raw_title: str, max_words: int = 6) -> str:
    clean = re.sub(r"[|:\-–—]+", " ", str(raw_title or "").strip())
    words = [w for w in clean.split() if w]
    if not words:
        return "DESTAQUE DO DIA"
    return " ".join(words[:max_words]).upper()[:54]


def generate_multiplatform_metadata(
    channel: Dict[str, Any],
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    scenes_timing: Optional[List[Dict[str, Any]]] = None,
    use_llm: bool = False,
) -> Dict[str, Any]:
    """Gera metadados SEO adaptados para YouTube, Instagram, Facebook, TikTok e Kwai em PT-BR."""
    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    yt_meta = generate_youtube_metadata(
        channel=channel,
        script_data=script_data,
        scenes_timing=scenes_timing,
        use_llm=use_llm,
    )
    yt_title = yt_meta["yt_title"]
    yt_description = yt_meta["yt_description"]
    yt_tags = yt_meta["yt_tags"]

    nicho = str(channel.get("nicho") or "").strip()
    hook = str(script_data.get("hook") or yt_title).strip()
    hashtags = _build_hashtags(yt_tags, nicho)
    if vfmt == "short_9_16":
        short_tags = list(dict.fromkeys(hashtags + ["#Shorts", "#Reels", "#Viral"]))[:6]
        if "#Shorts" not in yt_description and "#shorts" not in yt_description.lower():
            yt_description = f"{yt_description}\n\n#Shorts".strip()
    else:
        short_tags = list(dict.fromkeys(hashtags + ["#YouTube", "#Analise"]))[:5]

    tags_line = " ".join(short_tags)
    ig_caption = f"{yt_title}\n\n{hook}\n\nSalve este vídeo e comente o que você achou!\n\n{tags_line}".strip()
    fb_caption = (
        f"{yt_title}\n\n{hook}\n\nAcompanhe a análise completa e compartilhe com quem precisa ver isso.\n\n{tags_line}"
        if vfmt == "long_16_9"
        else f"{yt_title}\n\n{hook}\n\n{tags_line}"
    ).strip()
    tiktok_caption = f"{yt_title} — {hook} {tags_line}".strip()[:220]
    kwai_tags = " ".join(list(dict.fromkeys(hashtags + ["#Kwai", "#Dicas", "#Viral"]))[:6])
    kwai_caption = f"{yt_title}\n{hook}\n{kwai_tags}".strip()

    return {
        "video_format": vfmt,
        "yt_title": yt_title,
        "yt_description": yt_description,
        "yt_tags": yt_tags,
        "ig_caption": ig_caption,
        "fb_caption": fb_caption,
        "tiktok_caption": tiktok_caption,
        "kwai_caption": kwai_caption,
        "thumbnail_headline": _short_ctr_headline(yt_title, max_words=6),
    }
