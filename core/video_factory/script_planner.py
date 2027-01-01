"""Roteiro de retenção em 4 chamadas estruturadas ao LLM.

1. Blueprint travado (tese, fatos, loop, payoff, elenco e objetos).
2. Todas as falas de uma vez, no mesmo contexto, para o fim pagar o que o meio prometeu.
   Guarda determinística em Python (0 tokens); só a etapa reprovada volta ao LLM.
3 e 4. Direção de cena em dois lotes (`stage_director.direct_batches`).
"""

import logging
import math
import re
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.video_factory.logic_gate import MAX_GATE_RETRIES, describe, evaluate, sanitize_headline, split_sentences, word_floors
from core.video_factory.grounding import story_worlds
from core.video_factory.stage_contract import ALL_WORLDS
from core.video_factory.style_registry import _RADIATION

logger = logging.getLogger(__name__)

#: `llm(mensagens, temperatura, esquema_json) -> texto`
LlmCall = Callable[[List[Dict[str, str]], float, Dict[str, Any]], str]

# Medido no Edge-TTS pt-BR: 359 palavras deram 169s.
WORDS_PER_SEC = 2.15
MAX_STEP_RETRIES = 2
MAX_TOTAL_RETRIES = 6

DURATION_PROFILES: Dict[str, Dict[str, Any]] = {
    "short_punch": {"label": "Short Rápido ~50s", "target_sec": (45, 55), "cap_sec": 58.0, "words": (115, 135)},
    "short_full_8": {"label": "Short/Reel 8 Etapas <= 2m50s", "target_sec": (90, 150), "cap_sec": 170.0, "words": (230, 375)},
    "long_16_9": {"label": "Longo 16:9", "target_sec": (300, 600), "cap_sec": None, "words": (750, 1500)},
}

# (chave, rótulo, peso %, instrução)
_Step = Tuple[str, str, int, str]
STEPS: Dict[str, Tuple[_Step, ...]] = {
    "retention_8_steps": (
        ("gancho", "1. Gancho", 8, "1 ou 2 frases curtas com conflito, curiosidade ou promessa imediata. Proibido cumprimentar ou anunciar o vídeo."),
        ("introducao", "2. Introdução", 10, "um motivo concreto para assistir até o fim."),
        ("valor_1", "3. Primeiro Valor", 16, "a primeira dica ou acontecimento concreto, com um objeto ou ação visível em cena."),
        ("loop", "4. Loop", 10, "abre explicitamente o `open_loop` do blueprint, sem responder."),
        ("objecao", "5. Responde / Objeção", 14, "responde uma dúvida ou comentário real do nicho (ou, numa história, a objeção e a tensão de outro personagem)."),
        ("valor_2", "6. Outro Valor", 18, "um valor mais fundo ou o clímax da história, com mudança de lugar ou de ponto de vista."),
        ("ponte", "7. Abertura do Outro", 10, "ponte suave que retoma o que a etapa 4 abriu. Proibido `então é isso`."),
        ("resultado", "8. Resultado", 14, "entrega exatamente o `payoff` do blueprint e termina com uma pergunta curta e fácil de responder nos comentários."),
    ),
    "narrative_story": (
        ("abertura", "1. Abertura", 12, "abre no meio do conflito, sem cumprimentar."),
        ("contexto", "2. Contexto", 16, "quem, onde e o que está em jogo."),
        ("complicacao", "3. Complicação", 18, "o primeiro problema concreto, com objeto ou ação visível, e abre o `open_loop`."),
        ("virada", "4. Virada", 18, "uma descoberta que muda a leitura dos fatos."),
        ("climax", "5. Clímax", 20, "o confronto ou a decisão."),
        ("desfecho", "6. Desfecho", 16, "entrega exatamente o `payoff` do blueprint e termina com uma pergunta curta nos comentários."),
    ),
}
SCRIPT_STRUCTURES = tuple(STEPS)
MIN_SCENES = {"retention_8_steps": 8, "narrative_story": 5}
_PAYOFF_KEYS = ("resultado", "desfecho")
_LOOP_KEYS = ("loop", "complicacao")
_VISUAL_TYPES = {"gancho": "hook", "abertura": "hook", "loop": "alert", "resultado": "cta", "desfecho": "cta"}
# Etapas que cedem texto quando o áudio passa do limite, na ordem.
_SLACK_KEYS = ("objecao", "valor_2", "virada", "climax", "valor_1", "contexto", "introducao", "ponte")

_DEAD_OPENING = re.compile(
    r"^\W*(ola\b|oi,? (pessoal|gente|galera)|e ai,? (pessoal|galera|gente)|fala,? (pessoal|galera|gente)|bem.?vind|salve,? (pessoal|galera)|"
    r"(no|neste|nesse) video|hoje (eu )?(vou|vamos) (falar|mostrar|ensinar|contar))"
)
_DEAD_CLOSING = re.compile(r"\b(entao e isso|e isso ai|por hoje e so)\b")
# Na fala os objetos vão em português; o id em inglês é só do palco.
_PROP_NAMES = {
    "payphone": "orelhão", "vhs_tape": "fita VHS", "door": "porta", "flashlight": "lanterna", "letter": "carta", "photo": "foto", "radio": "rádio",
    "tv": "televisão", "tape_player": "gravador", "suitcase": "mala", "mirror": "espelho", "bed": "cama", "crate": "caixa", "chair": "cadeira",
    "table": "mesa", "lamp": "abajur",
}


def _props_text(props: Any) -> str:
    return ", ".join(_PROP_NAMES.get(p, p) for p in props or [])


_STOPWORDS = frozenset(
    "para como quando porque pelo pela pelos pelas esse essa isso este esta isto aquele aquela voce voces seus suas dele dela mais menos muito "
    "sobre entre depois antes tambem ainda apenas todo toda todos todas cada quem qual quais onde sera estava estao foram fazer tudo nada mesmo".split()
)


def _plain(text: Any) -> str:
    value = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def count_words(text: Any) -> int:
    return len(str(text or "").split())


def resolve_profile(profile: Any, video_format: str) -> str:
    """O formato manda: 16:9 é sempre o longo; 9:16 nunca é o longo."""
    if video_format != "short_9_16":
        return "long_16_9"
    key = str(profile or "").strip().lower()
    return key if key in ("short_punch", "short_full_8") else "short_punch"


def step_budgets(structure: str, profile: str) -> List[Tuple[int, int]]:
    """Palavras mínimas e máximas de cada etapa, proporcionais ao peso dela."""
    steps = STEPS[structure]
    low, high = DURATION_PROFILES[profile]["words"]
    total = sum(s[2] for s in steps)
    return [(max(6, round(low * s[2] / total)), max(9, round(high * s[2] / total))) for s in steps]


# ---------------------------------------------------------------------------
# Guarda determinística
# ---------------------------------------------------------------------------


def _stems(text: Any) -> set:
    return {w[:5] for w in re.findall(r"[a-z0-9]+", _plain(text)) if len(w) > 3 and w not in _STOPWORDS}


def coherence(text: Any, promise: Any) -> float:
    """Fração das palavras de conteúdo da promessa (`open_loop` ou `payoff`) que a fala retoma."""
    wanted = _stems(promise)
    return len(wanted & _stems(text)) / len(wanted) if wanted else 1.0


def is_dead_opening(text: Any) -> bool:
    return bool(_DEAD_OPENING.search(_plain(text)))


def _unknown_numbers(text: str, sources: str) -> List[str]:
    known = set(re.findall(r"\d+", sources))
    return [n for n in re.findall(r"\d+", text) if len(n) > 1 and n not in known]


def drop_invented_numbers(narrations: List[str], structure: str, sources: str) -> List[str]:
    """Frase com número que não está no tema nem no briefing sai da fala, se sobrar o que dizer."""
    fixed = []
    for i, text in enumerate(narrations):
        kept = [s for s in _sentences(text) if not _unknown_numbers(s, sources)]
        if kept and len(kept) < len(_sentences(text)):
            narrations[i] = " ".join(kept)
            fixed.append(f"{STEPS[structure][i][1]}: frase com número sem fonte removida")
    return fixed


def sentence_count(structure: str, profile: str, index: int) -> int:
    """Frases que o esquema exige da etapa: o modelo local ignora contagem de palavras, mas não `minItems`."""
    low, high = step_budgets(structure, profile)[index]
    return max(1, round((low + high) / 2 / 12))


def seal_narrations(narrations: List[str], structure: str, blueprint: Dict[str, Any], floors: Optional[Sequence[int]] = None) -> List[str]:
    """Último recurso, sem LLM: nenhum spoiler antes do fim e nenhum fim vago. Devolve o que foi corrigido.

    Nenhum corte deixa a etapa abaixo do piso de palavras (`floors`): spoiler incomoda, fala vazia quebra o vídeo.
    """
    fixed = []
    floor = lambda i: floors[i] if floors else 2
    for i, text in enumerate(narrations):
        key, label = STEPS[structure][i][:2]
        if key not in _PAYOFF_KEYS:
            kept = [s for s in _sentences(text) if not spoiler_leaks(s, blueprint)]
            # Numa aula, a etapa que só tinha o fato fica com ele: frase de enchimento não ensina nada.
            if not kept and blueprint.get("mode") == "educativo":
                continue
            if len(kept) < len(_sentences(text)):
                trimmed = " ".join(kept) or "Mas a resposta ainda não apareceu."
                if floors and count_words(trimmed) < floor(i):
                    fixed.append(f"{label}: spoiler mantido, sem ele a cena ficaria curta demais")
                    continue
                narrations[i] = trimmed
                fixed.append(f"{label}: frase com spoiler removida")
            continue
        parts = _sentences(text)
        asked = [n for n, s in enumerate(parts) if s.endswith("?")]
        if asked and asked[-1] < len(parts) - 1 and count_words(" ".join(parts[: asked[-1] + 1])) >= floor(i):
            # A pergunta para os comentários fecha o vídeo: o que sobra depois dela sai.
            text = narrations[i] = " ".join(parts[: asked[-1] + 1])
            fixed.append(f"{label}: texto depois da pergunta final removido")
        if is_vague(text) and not delivers_secret(text, blueprint):
            answer = str(blueprint.get("secret_reveal") or blueprint.get("payoff") or "").rstrip(" .") + "."
            kept = [s for s in _sentences(text) if not is_vague(s)]
            question = kept.pop() if kept and kept[-1].endswith("?") else "E você, faria o quê?"
            narrations[i] = " ".join([*kept, answer, question])
            fixed.append(f"{label}: final vago trocado pela resposta do blueprint")
        if "?" not in narrations[i]:
            narrations[i] = f"{narrations[i]} E você, faria o quê?"
            fixed.append(f"{label}: pergunta para os comentários acrescentada")
    return fixed


def _sentence_key(sentence: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _plain(sentence)))


def drop_repeated(narration: str, earlier: Sequence[str]) -> str:
    """Tira da fala as frases que já foram ditas, nela mesma ou numa etapa anterior."""
    said = {_sentence_key(s) for text in earlier for s in _sentences(text)}
    kept = []
    for sentence in _sentences(narration):
        key = _sentence_key(sentence)
        if len(key.split()) > 3:
            if key in said:
                continue
            said.add(key)
        kept.append(sentence)
    return " ".join(kept)


_VAGUE = re.compile(
    r"\b(alguem (do|no) (seu )?passado|(um|o) segredo sombrio|mudou tudo|mudaria tudo|(um|o) (grande )?misterio|ninguem (esperava|imaginava)|algo sinistro|um estranho)\b"
)


def is_vague(text: Any) -> bool:
    return bool(_VAGUE.search(_plain(text)))


def _term_in(term: str, sentence: str) -> bool:
    wanted = _stems(term)
    return bool(wanted) and wanted <= _stems(sentence)


# Palavras do segredo que qualquer etapa pode dizer sem entregar nada.
_GENERIC = frozenset("acred conti atrav falar falan ligav ligan ligar ouvir ouvin desco sempr noite alguem pesso queri estar estav pensa sabia saber outro outra".split())


def spoiler_terms(blueprint: Dict[str, Any], tema: str = "") -> List[str]:
    """Termos do segredo que dá para esconder: o que já está no tema, no loop, nos objetos ou no nome do herói não conta."""
    cast = blueprint.get("cast_bible") or []
    hero = next((c for c in cast if c.get("role") == "hero"), cast[0] if cast else {})
    public = _stems(f"{tema} {blueprint.get('open_loop')} {_props_text(blueprint.get('key_props'))} {hero.get('actor_id')} {hero.get('name')}")
    if blueprint.get("mode") == "educativo":
        # O que a aula anuncia que o espectador leva não é segredo.
        public |= _stems(blueprint.get("core_value"))
    secret = _stems(f"{blueprint.get('secret_reveal')} {blueprint.get('payoff')}")
    terms: List[str] = []
    for term in blueprint.get("spoiler_terms") or []:
        term = " ".join(str(term).split())
        # Termo que não está no segredo nunca seria dito: não protege nada.
        if _stems(term) - public and _stems(term) & secret and term not in terms:
            terms.append(term)
    if len(terms) < 2:
        # O modelo escolheu termos públicos: os do próprio segredo servem.
        for word in re.findall(r"\w+", str(blueprint.get("secret_reveal") or "")):
            if len(word) > 4 and _stems(word) - public - _GENERIC and not any(_stems(word) & _stems(t) for t in terms):
                terms.append(word)
    return terms[:5]


def story_props(blueprint: Dict[str, Any], sources: str) -> List[str]:
    """Só o objeto que o tema, o briefing ou o blueprint citam: o resto é o modelo preenchendo o catálogo do palco."""
    from core.video_factory.story_bible import mentioned_props

    told = [blueprint.get(k) for k in ("title", "core_value", "open_loop", "payoff", "secret_reveal")]
    story = " ".join(str(t) for t in (sources, *told, *(blueprint.get("facts_anchor") or [])) if t)
    return mentioned_props(story, blueprint.get("key_props") or [])


def spoiler_leaks(narration: str, blueprint: Dict[str, Any]) -> List[str]:
    """O que a fala entrega antes da hora: um termo proibido, ou a frase que já responde o segredo."""
    secret = _stems(blueprint.get("secret_reveal")) - _stems(blueprint.get("open_loop"))
    leaks = []
    for sentence in _sentences(narration):
        hits = [t for t in blueprint.get("spoiler_terms") or [] if _term_in(t, sentence)]
        if not hits and len(secret) >= 3 and len(secret & _stems(sentence)) / len(secret) >= 0.6:
            hits = ["o segredo inteiro"]
        leaks += [h for h in hits if h not in leaks]
    return leaks


def delivers_secret(narration: str, blueprint: Dict[str, Any]) -> bool:
    terms = blueprint.get("spoiler_terms") or []
    said = sum(1 for t in terms if _term_in(t, narration))
    return bool(terms) and said * 2 >= len(terms) or coherence(narration, blueprint.get("secret_reveal") or blueprint.get("payoff")) >= 0.5


def step_faults(index: int, narration: str, structure: str, profile: str, blueprint: Dict[str, Any], sources: str = "", earlier: Sequence[str] = ()) -> List[str]:
    """Motivos para refazer uma etapa; lista vazia aprova."""
    key = STEPS[structure][index][0]
    low, high = step_budgets(structure, profile)[index]
    words = count_words(narration)
    if words < 2:
        return ["fala vazia"]
    faults = []
    if drop_repeated(narration, earlier) != " ".join(_sentences(narration)):
        faults.append("repetiu frase já dita em outra etapa: escreva só acontecimento novo")
    if words < round(low * 0.7):
        faults.append(f"curta demais: {words} palavras; escreva de {low} a {high}")
    elif words > round(high * 1.35):
        faults.append(f"longa demais: {words} palavras; escreva de {low} a {high}")
    if index == 0 and is_dead_opening(narration):
        faults.append("abertura morta: comece direto pelo conflito, sem cumprimentar nem anunciar o vídeo")
    if _DEAD_CLOSING.search(_plain(narration)):
        faults.append("fecho morto: não use `então é isso`")
    if key == "valor_1" and blueprint.get("key_props"):
        from core.video_factory.story_bible import _MENTIONS, mentioned_props

        checkable = [p for p in blueprint["key_props"] if p in _MENTIONS]
        if checkable and not mentioned_props(narration, checkable):
            faults.append(f"cite um destes objetos, visível em cena: {_props_text(checkable)}")
    if key in _LOOP_KEYS and coherence(narration, blueprint.get("open_loop")) < 0.25:
        faults.append(f"não abre o loop prometido: \"{blueprint.get('open_loop')}\"")
    if key not in _PAYOFF_KEYS:
        leaks = spoiler_leaks(narration, blueprint)
        if leaks:
            faults.append(f"spoiler: revelou {', '.join(leaks)} antes da hora; crie tensão sem dizer quem nem por quê")
    if key in _PAYOFF_KEYS:
        if is_vague(narration) and not delivers_secret(narration, blueprint):
            faults.append(f"final vago: troque o clichê pela resposta concreta, \"{blueprint.get('secret_reveal') or blueprint.get('payoff')}\"")
        if coherence(narration, blueprint.get("payoff")) < 0.35:
            faults.append(f"não entrega o payoff: diga com as mesmas palavras-chave \"{blueprint.get('payoff')}\"")
        if "?" not in narration:
            faults.append("termine com uma pergunta curta para os comentários")
    if sources:
        invented = _unknown_numbers(narration, sources)
        if invented:
            faults.append(f"número sem fonte ({', '.join(invented)}): não invente dado")
    return faults


def spoken_cast(cast: Sequence[Dict[str, Any]], narrations: Sequence[str]) -> List[Dict[str, Any]]:
    """Quem a fala nunca cita não sobe no palco. Se ela não nomeia ninguém (apresentador), o elenco fica."""
    said = set(re.findall(r"[a-z0-9]+", _plain(" ".join(narrations))))
    named = [c for c in cast if said & {w for w in re.findall(r"[a-z0-9]+", _plain(f"{c.get('actor_id')} {c.get('name')}")) if len(w) > 2}]
    return named or list(cast)


def _sentences(text: str) -> List[str]:
    # `Dr.`, iniciais e afins não encerram frase.
    return split_sentences(text)


def _shorten(text: str) -> str:
    """Tira a última frase; numa frase só, o último trecho depois de vírgula. Sem corte seguro, devolve igual."""
    parts = _sentences(text)
    if len(parts) > 1:
        # A pergunta final do resultado não é gordura.
        drop = len(parts) - 2 if parts[-1].endswith("?") and len(parts) > 2 else len(parts) - 1
        return " ".join(parts[:drop] + parts[drop + 1:])
    clauses = re.split(r",\s+", str(text or "").strip())
    if len(clauses) > 1 and count_words(", ".join(clauses[:-1])) >= 8:
        return ", ".join(clauses[:-1]).rstrip(".;:") + "."
    return str(text or "")


def condense(scenes: Sequence[Dict[str, Any]], words_to_cut: int, floors: Optional[Sequence[int]] = None) -> Tuple[List[Dict[str, Any]], int]:
    """Corta frases das etapas com folga (5 e 6 primeiro) até tirar `words_to_cut`. Devolve as cenas e o que saiu."""
    out = [dict(s) for s in scenes]
    keys = [(s.get("step") or {}).get("key") for s in out]
    order = [i for key in _SLACK_KEYS for i, k in enumerate(keys) if k == key]
    if not order:
        # Roteiro sem etapas (manual ou antigo): o meio cede primeiro; gancho e fecho ficam.
        order = sorted(range(1, max(1, len(out) - 1)), key=lambda i: -count_words(out[i].get("narration")))
    removed = 0
    for _ in range(12):
        changed = False
        # Uma frase por etapa a cada volta: o corte se espalha em vez de esvaziar uma só.
        for i in order:
            if removed >= words_to_cut:
                return out, removed
            shorter = _shorten(out[i].get("narration", ""))
            gain = count_words(out[i].get("narration")) - count_words(shorter)
            if gain > 0 and count_words(shorter) >= max(8, floors[i] if floors else 0):
                out[i]["narration"] = shorter
                removed += gain
                changed = True
        if not changed:
            break
    return out, removed


def trim_to_duration(script: Dict[str, Any], duration_sec: float, cap_sec: float) -> Tuple[Dict[str, Any], int]:
    """Roteiro condensado para o áudio caber em `cap_sec`, medido pelo ritmo real da voz. 2% de folga."""
    total = sum(count_words(s.get("narration")) for s in script.get("scenes") or [])
    if duration_sec <= cap_sec or not total:
        return script, 0
    pace = total / duration_sec
    excess = math.ceil((duration_sec - cap_sec * 0.98) * pace)
    scenes, removed = condense(script["scenes"], excess, word_floors(script))
    return {**script, "scenes": scenes}, removed


# ---------------------------------------------------------------------------
# Prompts e esquemas
# ---------------------------------------------------------------------------

_SYSTEM = (
    "Você é roteirista sênior de vídeos curtos no Brasil. Escreve em PT-BR falado, concreto e sem enrolação. "
    "Responda EXCLUSIVAMENTE com JSON válido."
)


def _obj(properties: Dict[str, Any], required: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required or properties), "additionalProperties": False}


_STR = {"type": "string"}
_HEX = {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"}


def blueprint_schema() -> Dict[str, Any]:
    from core.video_factory.story_bible import _MENTIONS

    cast = _obj({
        "actor_id": _STR, "name": _STR, "role": {"type": "string", "enum": ["hero", "partner", "extra", "short"]},
        "appearance": _obj({
            "build": {"type": "string", "enum": ["slim", "average", "athletic", "heavy"]},
            "hair_style": {"type": "string", "enum": ["bald", "short", "medium", "long", "curly"]},
            "hair_color": _HEX, "top": {"type": "string", "enum": ["jacket", "shirt", "hoodie", "tshirt", "suit"]},
            "top_color": _HEX, "bottom_color": _HEX,
        }),
    })
    return _obj({
        "title": _STR, "description": _STR, "tags": {"type": "array", "items": _STR, "maxItems": 6},
        "mode": {"type": "string", "enum": ["educativo", "historia"]},
        "core_value": _STR, "facts_anchor": {"type": "array", "items": _STR, "maxItems": 6},
        # `quem` e `motivo` antes do `payoff`: obrigam a resposta concreta.
        "open_loop": _STR, "payoff_quem": _STR, "payoff_motivo": _STR, "secret_reveal": _STR,
        "spoiler_terms": {"type": "array", "items": _STR, "minItems": 2, "maxItems": 5}, "payoff": _STR,
        "cast_bible": {"type": "array", "items": cast, "minItems": 1, "maxItems": 3},
        "key_props": {"type": "array", "items": {"type": "string", "enum": sorted(_MENTIONS)}, "maxItems": 3},
        "allowed_worlds": {"type": "array", "items": {"type": "string", "enum": list(ALL_WORLDS)}, "minItems": 1, "maxItems": 3},
        "setting_backdrop": _obj({"needed": {"type": "boolean"}, "prompt": _STR, "floor_color": _HEX, "ambient_color": _HEX, "fog_color": _HEX}),
    })


def step_schema(sentences: int) -> Dict[str, Any]:
    # 55 caracteres são umas 9 palavras: sem o piso, o modelo cumpre `minItems` com frases de 4 palavras.
    sentence = {"type": "string", "minLength": 55, "maxLength": 130}
    spoken = {"type": "array", "items": sentence, "minItems": sentences, "maxItems": sentences + 1}
    return _obj({"frases": spoken, "headline": _STR, "highlight": _STR})


def steps_schema(structure: str, profile: str) -> Dict[str, Any]:
    # Uma propriedade por etapa: o modelo não tem como devolver uma cena só.
    return _obj({f"etapa_{i + 1}": step_schema(sentence_count(structure, profile, i)) for i in range(len(STEPS[structure]))})


# O modelo às vezes escreve os campos do esquema dentro da fala; a voz não pode lê-los.
_FIELD_LEAK = re.compile(r"[\s\-–—|({\[\"']*\b(headline|highlight|manchete|destaque)\b\s*[\"']?\s*:.*$", re.IGNORECASE | re.DOTALL)


def _narration_of(item: Dict[str, Any]) -> str:
    spoken = item.get("frases")
    parts = spoken if isinstance(spoken, list) else [item.get("narration") or ""]
    return " ".join(" ".join(_FIELD_LEAK.sub("", str(s)) for s in parts).split())


def _channel_block(channel: Dict[str, Any], tema: str) -> str:
    return (
        f"Canal: {channel.get('nome', '')} | Nicho: {channel.get('nicho') or 'geral'} | Público: {channel.get('publico_alvo') or 'público geral'} | "
        f"Tom: {channel.get('tom_de_voz') or 'direto e envolvente'}\nTema: {tema}\n"
    )


def _blueprint_prompt(channel: Dict[str, Any], tema: str, briefing: str, recent: Sequence[str]) -> str:
    facts = (
        f"BRIEFING (única fonte de fatos, números e nomes; copie para `facts_anchor` o que usar):\n{briefing}\n"
        if briefing else
        "Não há briefing: `facts_anchor` traz só o que é de conhecimento geral e seguro, SEM números, datas, estudos ou nomes de pessoas reais.\n"
    )
    return (
        f"{_channel_block(channel, tema)}{facts}"
        f"Temas já publicados (não repita a abordagem): {'; '.join(recent[:10]) or 'nenhum'}\n\n"
        "Monte o BLUEPRINT do vídeo antes de escrever qualquer fala:\n"
        "- `mode`: `educativo` (dicas e explicação) ou `historia` (narrativa, suspense).\n"
        "- `core_value`: o que o espectador leva.\n"
        "- `open_loop`: a pergunta ou promessa concreta que será aberta no meio do vídeo.\n"
        "- `payoff_quem` e `payoff_motivo`: QUEM (ou O QUÊ) é a resposta, com nome ou parentesco, e POR QUÊ. Proibido `um estranho`, `alguém`, `um mistério`.\n"
        "- `secret_reveal`: a causa ou o culpado, concreto, dizendo QUEM ou O QUÊ e POR QUÊ.\n"
        "- `spoiler_terms`: 2 a 5 palavras-chave do segredo que só podem ser ditas no final (nunca o tema, o objeto principal ou o nome do protagonista).\n"
        "- `payoff`: uma frase que junta os dois e responde o `open_loop` sem deixar dúvida.\n"
        "- `cast_bible`: `actor_id` é o primeiro nome ou a função em minúsculas (ex.: joao, vigia), nunca `user`. 1 a 3 pessoas que aparecem de corpo presente (num vídeo educativo, o apresentador e quem faz a dúvida).\n"
        "- `key_props`: até 3 objetos que a história manipula.\n"
        "- `allowed_worlds`: 1 a 3 cenários onde a história REALMENTE se passa (street rua, nocturnal_alley beco à noite, dim_corridor corredor de prédio, "
        "retro_bedroom quarto, room sala ou interior, dark_reveal escuridão). Farol, praia, mata ou ilha não têm beco nem prédio.\n"
        "- `setting_backdrop`: cenário pintado ao fundo quando a história se passa num lugar que a lista acima não tem (farol, ilha, mar, barco, floresta, montanha, deserto, caverna, hospital, trem). "
        "`needed` true ou false; `prompt` descreve a paisagem em inglês, curta, sem pessoas nem texto; `floor_color`, `ambient_color` e `fog_color` em #RRGGBB."
    )


_HEADLINE_RULE = (
    "\nA `headline` aparece na tela: conta o que esta fala diz. Nunca use nome de estrutura "
    "(gancho, loop, ponte, entrega, objetivo, clímax, CTA, chamada final, resultado)."
)


def _steps_prompt(channel: Dict[str, Any], tema: str, blueprint: Dict[str, Any], structure: str, profile: str) -> str:
    lines = []
    for i, ((_, label, _, rule), (low, high)) in enumerate(zip(STEPS[structure], step_budgets(structure, profile))):
        lines.append(f"etapa_{i + 1}: {sentence_count(structure, profile, i)} frase(s), {low} a {high} palavras. Deve: {rule}")
    total_low, total_high = DURATION_PROFILES[profile]["words"]
    return (
        f"{_channel_block(channel, tema)}\n{_blueprint_block(blueprint)}\n"
        f"Escreva a narração das {len(lines)} etapas, como UMA conversa contínua: cada etapa continua a anterior e nada se repete.\n"
        + "\n".join(lines)
        + f"\n\nTotal entre {total_low} e {total_high} palavras. Respeite o mínimo de cada etapa: fala curta demais é recusada. "
        "Cite os objetos e personagens do blueprint. Não invente número, data ou estatística.\n"
        "Cada frase conta algo NOVO e tem de 10 a 16 palavras; nenhuma se repete em outra etapa.\n"
        + (
            "É uma AULA: cada item de `Fatos` é dito por inteiro em alguma etapa, com o que fazer; nunca prometa uma dica ou um truque sem dizer qual é.\n"
            if blueprint.get("mode") == "educativo" else ""
        )
        +
        "Em cada etapa: `frases` (a fala, uma frase por item), `headline` (manchete de 2 a 5 palavras) e `highlight` (uma palavra da manchete)."
        + _HEADLINE_RULE
    )


def _blueprint_block(blueprint: Dict[str, Any], reveal: bool = True) -> str:
    cast = ", ".join(f"{c.get('actor_id')} ({c.get('name')})" for c in blueprint.get("cast_bible") or [])
    return (
        f"BLUEPRINT TRAVADO\nTese: {blueprint.get('core_value')}\nFatos: {'; '.join(blueprint.get('facts_anchor') or []) or 'nenhum número'}\n"
        f"Loop (abrir): {blueprint.get('open_loop')}\n"
        + (f"SEGREDO (só na ÚLTIMA etapa): {blueprint.get('secret_reveal')}\nPayoff (entregar no fim): {blueprint.get('payoff')}\n" if reveal else "")
        + f"PROIBIDO dizer antes da última etapa: {', '.join(blueprint.get('spoiler_terms') or []) or 'a resposta'}\n"
        + f"Personagens: {cast}\nObjetos: {_props_text(blueprint.get('key_props')) or 'nenhum'}\n"
    )


def _retry_prompt(channel: Dict[str, Any], tema: str, blueprint: Dict[str, Any], structure: str, profile: str, narrations: Sequence[str], index: int, faults: Sequence[str]) -> str:
    key, label, _, rule = STEPS[structure][index]
    low, high = step_budgets(structure, profile)[index]
    # Quem não é o final nem vê o segredo: nem no blueprint, nem na âncora seguinte.
    final = key in _PAYOFF_KEYS
    before = narrations[index - 1] if index else "(é a primeira fala)"
    after = narrations[index + 1] if index + 1 < len(narrations) else "(é a última fala)"
    if not final and index + 2 == len(STEPS[structure]):
        after = "(o final, que revela o segredo)"
    return (
        f"{_channel_block(channel, tema)}\n{_blueprint_block(blueprint, reveal=final)}\n"
        f"Reescreva SOMENTE a etapa {label}. Ela deve: {rule}\n"
        f"Fala anterior (âncora, não mude): {before}\nFala seguinte (âncora, não mude): {after}\n"
        f"Versão recusada: {narrations[index]}\nMotivo: {'; '.join(faults)}.\n"
        f"Escreva {sentence_count(structure, profile, index)} frase(s) novas, de {low} a {high} palavras no total, com detalhes concretos. Não copie nenhuma frase das âncoras.\n"
        "Retorne `frases` (uma por item), `headline` (2 a 5 palavras) e `highlight`."
        + _HEADLINE_RULE
    )


def _ask(llm: LlmCall, prompt: str, temperature: float, schema: Dict[str, Any]) -> Dict[str, Any]:
    from core.video_factory.script_guard import extract_and_repair_json

    answer = extract_and_repair_json(llm([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt}], temperature, schema))
    return answer if isinstance(answer, dict) else {}


def _read_steps(answer: Dict[str, Any], count: int) -> List[Dict[str, str]]:
    """Etapas na ordem; aceita `etapa_N`, `steps` ou `scenes`."""
    listed = answer.get("steps") or answer.get("scenes")
    items = listed if isinstance(listed, list) else [answer.get(f"etapa_{i + 1}") for i in range(count)]
    out = []
    for item in items[:count]:
        if isinstance(item, dict) and _narration_of(item):
            out.append({"narration": _narration_of(item), **{k: " ".join(str(item.get(k) or "").split()) for k in ("headline", "highlight")}})
    return out


def _gate_redo(
    channel: Dict[str, Any], tema: str, head: Dict[str, Any], structure: str, profile: str,
    narrations: List[str], llm: LlmCall, first: int = 0,
) -> Tuple[List[Tuple[int, Dict[str, Any], List[str]]], int]:
    """Trava de lógica: nova redação só da cena reprovada (de `first` em diante), no máximo `MAX_GATE_RETRIES` vezes.

    Altera `narrations` e devolve `([(índice, resposta aceita, motivos)], chamadas feitas)`.
    """
    floors = [round(low * 0.7) for low, _ in step_budgets(structure, profile)][: len(narrations)]

    def findings() -> List[Dict[str, Any]]:
        scenes = [{"id": f"cena_{i + 1}", "narration": n, "step": {"key": STEPS[structure][i][0]}} for i, n in enumerate(narrations)]
        return evaluate({**head, "script_structure": structure, "duration_profile": profile, "scenes": scenes})

    count_of = lambda i: sum(f["index"] == i for f in findings())
    accepted: List[Tuple[int, Dict[str, Any], List[str]]] = []
    calls = 0
    for _ in range(MAX_GATE_RETRIES):
        failed: Dict[int, List[str]] = {}
        for finding in findings():
            if finding["index"] >= first:
                failed.setdefault(finding["index"], []).append(finding["reason"])
        if not failed:
            break
        for index, reasons in failed.items():
            prompt = _retry_prompt(channel, tema, head["blueprint"], structure, profile, narrations, index, reasons)
            fresh = _ask(llm, prompt, 0.65, step_schema(sentence_count(structure, profile, index)))
            calls += 1
            text = drop_repeated(_narration_of(fresh), narrations[:index])
            if not text:
                continue
            before, count = narrations[index], count_of(index)
            sealed = list(narrations)
            sealed[index] = text
            seal_narrations(sealed, structure, head["blueprint"], floors)
            narrations[index] = sealed[index]
            left = count_of(index)
            if left > count or left == count and count_words(narrations[index]) <= count_words(before):
                narrations[index] = before
                continue
            accepted.append((index, fresh, reasons))
    return accepted, calls


# ---------------------------------------------------------------------------
# Falas (chamadas 1 e 2 + guarda)
# ---------------------------------------------------------------------------


def write_story(
    channel: Dict[str, Any], tema: str, structure: str, profile: str, llm: LlmCall,
    briefing: str = "", recent: Sequence[str] = (),
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """`(roteiro sem direção, relatório)`. Recusa história com menos etapas que o mínimo."""
    started = time.monotonic()
    briefing = str(briefing or "").strip()[:4000]
    blueprint = _ask(llm, _blueprint_prompt(channel, tema, briefing, recent), 0.2, blueprint_schema())
    if not blueprint.get("payoff") or not blueprint.get("open_loop"):
        raise ValueError("O blueprint veio sem `open_loop` ou `payoff`; tente gerar de novo.")
    count, minimum = len(STEPS[structure]), MIN_SCENES[structure]
    calls = 1
    if is_vague(blueprint.get("secret_reveal")) or is_vague(blueprint.get("payoff")):
        again = _blueprint_prompt(channel, tema, briefing, recent) + "\n\nSua resposta anterior foi vaga. Diga um culpado ou uma causa com nome, e o motivo."
        blueprint = {**blueprint, **{k: v for k, v in _ask(llm, again, 0.2, blueprint_schema()).items() if v}}
        calls += 1
    blueprint["key_props"] = story_props(blueprint, f"{tema} {briefing}")
    blueprint["spoiler_terms"] = spoiler_terms(blueprint, tema)
    steps: List[Dict[str, str]] = []
    for _ in range(3):
        steps = _read_steps(_ask(llm, _steps_prompt(channel, tema, blueprint, structure, profile), 0.65, steps_schema(structure, profile)), count)
        calls += 1
        if len(steps) >= minimum:
            break
        logger.warning("Roteiro recusado: %s cena(s), mínimo %s.", len(steps), minimum)
    if len(steps) < minimum:
        raise ValueError(f"O LLM devolveu {len(steps)} cena(s); o roteiro precisa de ao menos {minimum}.")

    # Só confere números quando há de onde eles venham.
    sources = f"{tema} {briefing} {' '.join(str(f) for f in (blueprint.get('facts_anchor') or []) if briefing)}"
    narrations = [s["narration"] for s in steps]
    faults_of = lambda i: step_faults(i, narrations[i], structure, profile, blueprint, sources, narrations[:i])
    retries: Dict[int, int] = {}
    resolved: List[str] = []

    def redo(index: int, faults: List[str]) -> None:
        nonlocal calls
        retries[index] = retries.get(index, 0) + 1
        fresh = _ask(llm, _retry_prompt(channel, tema, blueprint, structure, profile, narrations, index, faults), 0.65, step_schema(sentence_count(structure, profile, index)))
        calls += 1
        text = drop_repeated(_narration_of(fresh), narrations[:index])
        if not text:
            return
        low = step_budgets(structure, profile)[index][0]
        new_faults = step_faults(index, text, structure, profile, blueprint, sources, narrations[:index])
        better = len(new_faults) < len(faults) or len(new_faults) == len(faults) and abs(count_words(text) - low) < abs(count_words(narrations[index]) - low)
        if better:
            narrations[index] = text
            steps[index] = {**steps[index], **{k: str(fresh[k]) for k in ("headline", "highlight") if fresh.get(k)}, "narration": text}
            resolved.append(f"{STEPS[structure][index][1]}: {'; '.join(faults)}")

    used = lambda: sum(retries.values())
    # Primeiro o que quebra a promessa (abertura, loop, payoff); tamanho vem depois.
    for only_serious in (True, False):
        for index in range(len(steps)):
            while used() < MAX_TOTAL_RETRIES and retries.get(index, 0) < MAX_STEP_RETRIES:
                faults = faults_of(index)
                if not faults or only_serious and all("curta demais" in f or "longa demais" in f for f in faults):
                    break
                redo(index, faults)
    total_low, total_high = DURATION_PROFILES[profile]["words"]
    budgets = step_budgets(structure, profile)
    while sum(map(count_words, narrations)) < total_low and used() < MAX_TOTAL_RETRIES:
        open_steps = [i for i in range(len(steps)) if retries.get(i, 0) < MAX_STEP_RETRIES and count_words(narrations[i]) < budgets[i][1]]
        if not open_steps:
            break
        index = min(open_steps, key=lambda i: count_words(narrations[i]) / budgets[i][1])
        redo(index, [f"o vídeo está curto: esta etapa precisa de perto de {budgets[index][1]} palavras"])

    # Frase repetida que sobreviveu aos retries: sai, desde que sobre fala na etapa.
    for index in range(1, len(narrations)):
        unique = drop_repeated(narrations[index], narrations[:index])
        if count_words(unique) >= round(step_budgets(structure, profile)[index][0] * 0.7):
            narrations[index] = unique

    resolved += drop_invented_numbers(narrations, structure, sources)
    floors = [round(low * 0.7) for low, _ in step_budgets(structure, profile)][: len(narrations)]
    resolved += seal_narrations(narrations, structure, blueprint, floors)

    # Abertura morta que sobreviveu: a frase sai.
    if is_dead_opening(narrations[0]) and len(_sentences(narrations[0])) > 1:
        narrations[0] = " ".join(_sentences(narrations[0])[1:])

    head = {"title": str(blueprint.get("title") or tema), "blueprint": blueprint, "cast_bible": blueprint.get("cast_bible")}
    redone, gate_calls = _gate_redo(channel, tema, head, structure, profile, narrations, llm)
    calls += gate_calls
    for index, fresh, reasons in redone:
        steps[index] = {**steps[index], **{k: str(fresh[k]) for k in ("headline", "highlight") if fresh.get(k)}, "narration": narrations[index]}
        resolved.append(f"{STEPS[structure][index][1]}: {'; '.join(reasons)}")

    scenes = []
    for index, (step, text) in enumerate(zip(steps, narrations)):
        key, label = STEPS[structure][index][:2]
        raw = step.get("headline") or label[3:]
        headline = sanitize_headline(raw, text, str(blueprint.get("title") or tema))
        if headline != raw:
            resolved.append(f"{label}: manchete interna trocada")
            step = {**step, "highlight": ""}
        scenes.append({
            "id": f"cena_{index + 1}", "narration": text, "visual_type": _VISUAL_TYPES.get(key, "info"), "headline": headline,
            "step": {"index": index + 1, "key": key, "label": label},
            "visual_elements": {"headline": headline, "highlight_words": [step["highlight"]] if step.get("highlight") else []},
        })
    total = sum(map(count_words, narrations))
    if total > total_high:
        scenes, removed = condense(scenes, total - total_high, floors)
        total -= removed
    if is_dead_opening(scenes[0]["narration"]):
        raise ValueError("O gancho continua sendo uma saudação; tente gerar de novo.")

    warnings = [f"{STEPS[structure][i][1]}: {f}" for i in range(len(scenes)) for f in step_faults(i, scenes[i]["narration"], structure, profile, blueprint, sources)]
    if not total_low <= total <= total_high:
        warnings.append(f"total de {total} palavras fora do orçamento {total_low}-{total_high}")
    place = f"{tema} {briefing} " + " ".join(narrations)
    blueprint["allowed_worlds"] = story_worlds(str(blueprint.get("mode") or ""), blueprint.get("allowed_worlds"), place, ALL_WORLDS, bool(_RADIATION.search(_plain(place))))
    by_key = {s["step"]["key"]: s["narration"] for s in scenes}
    script = {
        "tema": str(tema or ""), "title": str(blueprint.get("title") or tema), "hook": scenes[0]["narration"], "description": str(blueprint.get("description") or ""),
        "tags": blueprint.get("tags") or [], "scenes": scenes, "script_structure": structure, "duration_profile": profile,
        "blueprint": {k: blueprint.get(k) for k in ("mode", "core_value", "facts_anchor", "open_loop", "payoff", "secret_reveal", "spoiler_terms", "allowed_worlds", "setting_backdrop")},
        "cast_bible": spoken_cast(blueprint.get("cast_bible") or [], [s["narration"] for s in scenes]), "key_props": blueprint.get("key_props") or [],
    }
    blocks = evaluate(script)
    warnings += [f"Trava de lógica — {describe([b])}" for b in blocks]
    report = {
        "status": "bloqueado" if blocks else "validado" if not warnings else "aviso", "valid": not blocks, "gate_blocks": blocks, "attempts": 1 + used(), "llm_calls": calls,
        "story_sec": round(time.monotonic() - started, 1), "total_words": total, "estimated_duration_sec": round(total / WORDS_PER_SEC, 1),
        "issues_resolved": resolved, "warnings": warnings, "frozen_count": len(scenes), "fixed_from_scene": None, "repaired_locally": False,
        "coherence": {
            "open_loop": round(max(coherence(by_key.get(k), blueprint.get("open_loop")) for k in _LOOP_KEYS), 2),
            "payoff": round(max(coherence(by_key.get(k), blueprint.get("payoff")) for k in _PAYOFF_KEYS), 2),
        },
    }
    return script, report


def rewrite_from(channel: Dict[str, Any], script: Dict[str, Any], index: int, llm: LlmCall) -> Dict[str, Any]:
    """Refaz as etapas de `index` em diante, uma por vez, com o blueprint travado e a mesma guarda da geração."""
    structure, profile = script["script_structure"], script["duration_profile"]
    blueprint = {**(script.get("blueprint") or {}), "cast_bible": script.get("cast_bible"), "key_props": script.get("key_props")}
    scenes = [dict(s) for s in script["scenes"]]
    narrations = [s["narration"] for s in scenes]
    end = min(len(scenes), len(STEPS[structure]))
    for i in range(index, end):
        faults = ["pedido de nova versão"]
        for attempt in range(1 + MAX_STEP_RETRIES):
            fresh = _ask(llm, _retry_prompt(channel, script.get("title") or "", blueprint, structure, profile, narrations, i, faults), 0.65, step_schema(sentence_count(structure, profile, i)))
            text = drop_repeated(_narration_of(fresh), narrations[:i])
            if not text:
                continue
            narrations[i] = text
            headline = sanitize_headline(fresh.get("headline") or scenes[i].get("headline"), text, script.get("title"))
            visual = {**(scenes[i].get("visual_elements") or {}), "headline": headline, "highlight_words": []}
            scenes[i] = {**scenes[i], "headline": headline, "visual_elements": visual}
            faults = [f for f in step_faults(i, text, structure, profile, blueprint, earlier=narrations[:i]) if "curta demais" not in f and "longa demais" not in f]
            if not faults:
                break
    sealed = narrations[:end]
    seal_narrations(sealed, structure, blueprint, [round(low * 0.7) for low, _ in step_budgets(structure, profile)][:end])
    # As etapas congeladas não mudam, mesmo que a guarda nova não goste delas.
    narrations[index:end] = sealed[index:]
    head = {"title": script.get("title"), "blueprint": blueprint, "cast_bible": script.get("cast_bible")}
    checked = narrations[:end]
    redone, _ = _gate_redo(channel, str(script.get("title") or ""), head, structure, profile, checked, llm, first=index)
    narrations[:end] = checked
    for i, fresh, _reasons in redone:
        headline = sanitize_headline(fresh.get("headline") or scenes[i].get("headline"), narrations[i], script.get("title"))
        visual = {**(scenes[i].get("visual_elements") or {}), "headline": headline, "highlight_words": []}
        scenes[i] = {**scenes[i], "headline": headline, "visual_elements": visual}
    scenes = [{**s, "narration": n} for s, n in zip(scenes, narrations)]
    return {**script, "scenes": scenes, "hook": narrations[0]}
