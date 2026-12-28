import json
import math
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

WORDS_PER_SEC_PTBR = 2.4
SHORTS_MAX_WORDS = 155

VALID_PZ_MOODLES = {"panic", "hunger", "bleeding", "infected", "exhausted", "heavy_load"}
MOODLE_ALIASES = {
    "panico": "panic",
    "panic": "panic",
    "fome": "hunger",
    "hunger": "hunger",
    "sangramento": "bleeding",
    "sangrando": "bleeding",
    "bleeding": "bleeding",
    "infeccao": "infected",
    "infectado": "infected",
    "infected": "infected",
    "zumbi": "infected",
    "exaustao": "exhausted",
    "exausto": "exhausted",
    "cansado": "exhausted",
    "exhausted": "exhausted",
    "sobrecarga": "heavy_load",
    "peso": "heavy_load",
    "heavy_load": "heavy_load",
    "heavy": "heavy_load",
}

VALID_VISUAL_TYPES = {"hook", "info", "chart", "alert", "gameplay", "cta"}
VALID_CAMERA_PRESETS = {"overview", "orbit", "zoom_in", "pan_left", "pan_right", "dramatic"}

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_UNCLOSED_THINK_RE = re.compile(r"^.*?<think>.*?(?=\{)", flags=re.DOTALL | re.IGNORECASE)
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", flags=re.DOTALL | re.IGNORECASE)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")

_BRACKET_RUBRICA_RE = re.compile(r"\[[^\]]{1,90}\]")
_PAREN_RUBRICA_RE = re.compile(
    r"\((?:[^()]{0,80}(?:pausa|musica|música|som|sfx|efeito|riso|suspiro|tom|voz|corte|zoom|cena|fade|silencio|silêncio|camera|câmera|transicao|transição|suspense|dramatic|dramátic|alerta|sussurr|grit)[^()]{0,80})\)",
    flags=re.IGNORECASE,
)
_SPEAKER_PREFIX_RE = re.compile(
    r"^\s*(?:narrador|locutor|locutora|voz(?:\s+off)?|apresentador|host|roteiro|fala|cena\s*\d+)\s*[:\-–—]\s*",
    flags=re.IGNORECASE,
)
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0F"
    "]+",
    flags=re.UNICODE,
)
_NON_LATIN_GARBAGE_RE = re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF\u0600-\u06FF]{2,}")

_PLACEHOLDER_PATTERNS = (
    re.compile(r"^\s*\.{2,}\s*$"),
    re.compile(r"\b(?:tbd|todo|lorem ipsum|inserir texto|coloque aqui|texto aqui|escreva aqui|placeholder)\b", re.IGNORECASE),
)

_EN_STOPWORDS: Set[str] = {
    "the", "and", "that", "with", "this", "from", "they", "have", "would",
    "there", "their", "what", "about", "which", "when", "your", "into",
    "because", "really", "should", "could", "people", "before", "after",
    "you", "are", "not", "but", "for", "was", "were", "been", "will",
    "here", "how", "why", "where", "then", "than", "very", "just", "know",
    "make", "take", "survival", "zombie", "night", "first", "never", "always",
}
_ES_MARKERS: Set[str] = {
    "pero", "porque", "tambien", "hacia", "donde", "siempre", "nunca",
    "ahora", "entonces", "cuando", "quien", "estos", "estas", "sobrevivir",
    "primero", "noche", "ellos", "nosotros", "usted", "ustedes", "aqui",
}
_PT_MARKERS: Set[str] = {
    "que", "nao", "não", "para", "com", "uma", "como", "mais", "voce", "você",
    "isso", "pelo", "pela", "dos", "das", "nos", "nas", "seu", "sua", "sao",
    "são", "esta", "está", "aqui", "porque", "quando", "sobre", "tambem",
    "também", "entre", "muito", "agora", "tudo", "entao", "então", "mas",
    "por", "um", "os", "as", "da", "do", "na", "no", "voce", "tem", "pode",
    "voce", "voce", "vai", "fazer", "antes", "depois", "primeira", "noite",
    "numero", "numeros", "dados", "canal", "video", "vídeo", "cena",
}


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", str(text or ""))
        if unicodedata.category(ch) != "Mn"
    )


def _tokenize_norm(text: str) -> List[str]:
    clean = _strip_accents(text).lower()
    return re.findall(r"[a-z0-9]+", clean)


def _escape_raw_newlines_in_json_strings(text: str) -> str:
    out: List[str] = []
    in_str = False
    escaped = False
    for ch in text:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\":
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            continue
        if in_str and ch == "\n":
            out.append("\\n")
        elif in_str and ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return "".join(out)


def extract_and_repair_json(raw_text: str) -> Dict[str, Any]:
    """Extrai e repara objeto JSON de respostas de LLMs locais (remove <think>, markdown, vírgulas sobrando)."""
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Resposta vazia do modelo LLM.")

    text = _THINK_BLOCK_RE.sub("", text).strip()
    if "<think>" in text.lower() and "{" in text:
        text = _UNCLOSED_THINK_RE.sub("", text).strip()

    fenced = list(_FENCED_JSON_RE.finditer(text))
    if fenced:
        candidate = fenced[-1].group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if 0 <= start < end:
            candidate = text[start:end + 1].strip()
        else:
            raise ValueError("Nenhum objeto JSON encontrado na resposta do modelo LLM.")

    candidate = _CONTROL_CHARS_RE.sub(" ", candidate)
    candidate = _TRAILING_COMMA_RE.sub(r"\1", candidate)

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        repaired = _escape_raw_newlines_in_json_strings(candidate)
        repaired = _TRAILING_COMMA_RE.sub(r"\1", repaired)
        try:
            parsed = json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Não foi possível reparar o JSON retornado pelo LLM: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("O JSON retornado pelo modelo deve ser um objeto na raiz.")
    return parsed


def sanitize_narration(text: str) -> str:
    """Remove rubricas cênicas ([pausa], (música)), prefixos 'Narrador:', markdown e emojis excessivos."""
    raw = str(text or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    cleaned_lines: List[str] = []
    for line in lines:
        line = _SPEAKER_PREFIX_RE.sub("", line)
        line = _BRACKET_RUBRICA_RE.sub(" ", line)
        line = _PAREN_RUBRICA_RE.sub(" ", line)
        line = re.sub(r"[*_`#]+", "", line)
        line = _EMOJI_RE.sub(" ", line)
        line = re.sub(r"\s+([,.;:!?])", r"\1", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            cleaned_lines.append(line)
    result = " ".join(cleaned_lines)
    result = _SPEAKER_PREFIX_RE.sub("", result)
    return re.sub(r"\s+", " ", result).strip()


def _detect_intra_scene_loop(text: str) -> Optional[str]:
    tokens = _tokenize_norm(text)
    if len(tokens) < 4:
        return None

    # 1. Mesma palavra repetida 4+ vezes consecutivas
    run = 1
    for i in range(1, len(tokens)):
        if tokens[i] == tokens[i - 1]:
            run += 1
            if run >= 4:
                return f"Palavra '{tokens[i]}' repetida {run}x em sequência."
        else:
            run = 1

    # 2. N-grama de 3 a 5 palavras repetido >= 3 vezes na mesma fala
    for n in (5, 4, 3):
        if len(tokens) < n * 3:
            continue
        counts: Dict[Tuple[str, ...], int] = {}
        for i in range(len(tokens) - n + 1):
            gram = tuple(tokens[i:i + n])
            counts[gram] = counts.get(gram, 0) + 1
            if counts[gram] >= 3:
                phrase = " ".join(gram)
                return f"Trecho em loop repetido {counts[gram]}x na mesma cena: '{phrase}'."

    # 3. Frases idênticas repetidas >= 2x dentro da mesma cena (com >= 4 palavras)
    clauses = [c.strip() for c in re.split(r"[.!?;]+", text) if len(_tokenize_norm(c)) >= 4]
    seen_clauses: Set[str] = set()
    for cl in clauses:
        norm_cl = " ".join(_tokenize_norm(cl))
        if norm_cl in seen_clauses:
            return f"Frase duplicada dentro da mesma cena: '{cl[:60]}'."
        seen_clauses.add(norm_cl)

    return None


def _ngrams(tokens: List[str], n: int = 4) -> Set[Tuple[str, ...]]:
    if not tokens:
        return set()
    eff_n = min(n, len(tokens))
    return {tuple(tokens[i:i + eff_n]) for i in range(len(tokens) - eff_n + 1)}


def _detect_language_drift(text: str) -> Optional[str]:
    if _NON_LATIN_GARBAGE_RE.search(text):
        return "Caracteres não-latinos inesperados detectados no meio da narração PT-BR."

    tokens = _tokenize_norm(text)
    if len(tokens) < 5:
        return None

    en_hits = sum(1 for tok in tokens if tok in _EN_STOPWORDS)
    pt_hits = sum(1 for tok in tokens if tok in _PT_MARKERS)
    es_hits = sum(1 for tok in tokens if tok in _ES_MARKERS)

    en_ratio = en_hits / len(tokens)
    if (en_hits >= 3 and en_ratio >= 0.25 and en_hits > pt_hits) or (en_hits >= 4 and pt_hits == 0):
        return f"Fuga de idioma detectada (inglês no roteiro PT-BR: {en_hits} termos EN vs {pt_hits} PT)."

    es_ratio = es_hits / len(tokens)
    if es_hits >= 3 and es_ratio >= 0.25 and pt_hits == 0:
        return "Fuga de idioma detectada (espanhol no roteiro PT-BR)."

    return None


def _normalize_moodle_key(raw: str) -> Optional[str]:
    key = _strip_accents(str(raw or "")).strip().lower()
    if not key:
        return None
    if key in MOODLE_ALIASES:
        return MOODLE_ALIASES[key]
    for alias, canon in MOODLE_ALIASES.items():
        if alias in key:
            return canon
    return None


def _sanitize_chart_data(raw_items: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_items, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw_items[:6]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        if not label:
            continue
        try:
            val = float(item.get("value", 0))
            if not math.isfinite(val):
                val = 0.0
        except (TypeError, ValueError):
            val = 0.0
        entry: Dict[str, Any] = {"label": label[:48], "value": round(val, 2)}
        if item.get("max") is not None:
            try:
                mx = float(item["max"])
                if math.isfinite(mx) and mx > 0:
                    entry["max"] = round(mx, 2)
            except (TypeError, ValueError):
                pass
        if item.get("color") and isinstance(item["color"], str):
            entry["color"] = item["color"].strip()[:24]
        if item.get("unit") and isinstance(item["unit"], str):
            entry["unit"] = item["unit"].strip()[:12]
        out.append(entry)
    return out


def validate_script(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
) -> Dict[str, Any]:
    """Sanitiza e valida cena a cena contra rubricas, loops, repetição inter-cena, fuga de idioma e orçamento de duração."""
    if not isinstance(script_data, dict):
        return {
            "valid": False,
            "first_bad_index": 0,
            "issues": [{"scene_index": 0, "code": "invalid_root", "message": "Roteiro inválido (não é objeto JSON)."}],
            "sanitized_script": {"title": "", "hook": "", "description": "", "tags": [], "scenes": []},
            "estimated_duration_sec": 0.0,
            "total_words": 0,
        }

    raw_scenes = script_data.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        return {
            "valid": False,
            "first_bad_index": 0,
            "issues": [{"scene_index": 0, "code": "no_scenes", "message": "Roteiro sem nenhuma cena em 'scenes'."}],
            "sanitized_script": {**script_data, "scenes": []},
            "estimated_duration_sec": 0.0,
            "total_words": 0,
        }

    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    issues: List[Dict[str, Any]] = []
    sanitized_scenes: List[Dict[str, Any]] = []
    prev_ngrams: List[Tuple[int, str, Set[Tuple[str, ...]]]] = []

    total_words = 0
    overflow_scene_idx: Optional[int] = None
    max_words_budget = (
        SHORTS_MAX_WORDS
        if vfmt == "short_9_16"
        else max(240, int((int(target_duration_sec or 120)) * WORDS_PER_SEC_PTBR * 1.65))
    )

    for idx, raw_scene in enumerate(raw_scenes):
        scene_obj = dict(raw_scene) if isinstance(raw_scene, dict) else {}
        raw_narration = str(scene_obj.get("narration") or "")
        clean_narration = sanitize_narration(raw_narration)
        words = _tokenize_norm(clean_narration)
        total_words += len(words)

        if overflow_scene_idx is None and total_words > max_words_budget:
            overflow_scene_idx = idx

        # 1. Placeholder ou narração vazia
        if len(words) < 2 or any(pat.search(clean_narration) for pat in _PLACEHOLDER_PATTERNS):
            issues.append(
                {
                    "scene_index": idx,
                    "code": "empty_or_placeholder",
                    "message": f"Cena {idx + 1} possui narração vazia ou placeholder inválido.",
                }
            )
        else:
            # 2. Loop intra-cena
            loop_reason = _detect_intra_scene_loop(clean_narration)
            if loop_reason:
                issues.append(
                    {
                        "scene_index": idx,
                        "code": "intra_scene_loop",
                        "message": f"Cena {idx + 1}: {loop_reason}",
                    }
                )

            # 3. Duplicação / similaridade inter-cena (Jaccard 4-grams >= 0.55)
            norm_full = " ".join(words)
            cur_grams = _ngrams(words, n=4)
            for prev_idx, prev_norm, prev_set in prev_ngrams:
                if norm_full == prev_norm:
                    issues.append(
                        {
                            "scene_index": idx,
                            "code": "duplicate_scene",
                            "message": f"Cena {idx + 1} duplicou integralmente a cena {prev_idx + 1}.",
                        }
                    )
                    break
                if cur_grams and prev_set:
                    inter = len(cur_grams & prev_set)
                    union = len(cur_grams | prev_set)
                    jaccard = inter / union if union else 0.0
                    if jaccard >= 0.55:
                        issues.append(
                            {
                                "scene_index": idx,
                                "code": "duplicate_scene",
                                "message": (
                                    f"Cena {idx + 1} repetiu conteúdo muito similar à cena {prev_idx + 1} "
                                    f"(similaridade {jaccard:.0%})."
                                ),
                            }
                        )
                        break
            prev_ngrams.append((idx, norm_full, cur_grams))

            # 4. Guarda de idioma PT-BR
            lang_err = _detect_language_drift(clean_narration)
            if lang_err:
                issues.append(
                    {
                        "scene_index": idx,
                        "code": "language_drift",
                        "message": f"Cena {idx + 1}: {lang_err}",
                    }
                )

        # 5. Sanitização de schema visual
        visual_type = str(scene_obj.get("visual_type") or "info").strip().lower()
        if visual_type not in VALID_VISUAL_TYPES:
            visual_type = "info"
        camera_preset = str(scene_obj.get("camera_preset") or "overview").strip().lower()
        if camera_preset not in VALID_CAMERA_PRESETS:
            camera_preset = "overview"

        raw_moodles = scene_obj.get("moodles") or []
        clean_moodles: List[str] = []
        if isinstance(raw_moodles, list):
            for m in raw_moodles:
                canon = _normalize_moodle_key(str(m))
                if canon and canon in VALID_PZ_MOODLES and canon not in clean_moodles:
                    clean_moodles.append(canon)

        headline = sanitize_narration(str(scene_obj.get("headline") or f"Cena {idx + 1}"))[:80] or f"Cena {idx + 1}"
        subheadline = sanitize_narration(str(scene_obj.get("subheadline") or ""))[:120]

        sanitized_scenes.append(
            {
                "id": str(scene_obj.get("id") or f"cena_{idx + 1}").strip(),
                "narration": clean_narration,
                "visual_type": visual_type,
                "headline": headline,
                "subheadline": subheadline,
                "moodles": clean_moodles,
                "chart_data": _sanitize_chart_data(scene_obj.get("chart_data")),
                "camera_preset": camera_preset,
                "broll_tag": str(scene_obj.get("broll_tag") or "").strip()[:48],
            }
        )

    estimated_duration_sec = round(total_words / WORDS_PER_SEC_PTBR, 2)

    if total_words > max_words_budget:
        bad_idx = overflow_scene_idx if overflow_scene_idx is not None else max(0, len(sanitized_scenes) - 1)
        issues.append(
            {
                "scene_index": bad_idx,
                "code": "duration_overflow",
                "message": (
                    f"Orçamento excedido para {'Shorts 9:16' if vfmt == 'short_9_16' else 'Vídeo Longo 16:9'}: "
                    f"{total_words} palavras (~{estimated_duration_sec:.1f}s), limite {max_words_budget} palavras."
                ),
            }
        )
    elif total_words < 4:
        issues.append(
            {
                "scene_index": 0,
                "code": "too_short",
                "message": f"Roteiro curto demais ({total_words} palavras).",
            }
        )

    first_bad_index: Optional[int] = None
    if issues:
        first_bad_index = min(int(item.get("scene_index", 0)) for item in issues)

    sanitized_script = {
        "title": sanitize_narration(str(script_data.get("title") or sanitized_scenes[0]["headline"]))[:110],
        "hook": sanitize_narration(str(script_data.get("hook") or sanitized_scenes[0]["narration"]))[:220],
        "description": str(script_data.get("description") or "").strip(),
        "tags": [str(t).strip()[:30] for t in (script_data.get("tags") or []) if str(t).strip()][:15],
        "template_type": str(script_data.get("template_type") or template_type).strip().lower(),
        "scenes": sanitized_scenes,
    }

    return {
        "valid": len(issues) == 0,
        "first_bad_index": first_bad_index,
        "issues": issues,
        "sanitized_script": sanitized_script,
        "estimated_duration_sec": estimated_duration_sec,
        "total_words": total_words,
    }


def _dedupe_narration_loops(text: str) -> str:
    """Remove frases/trechos repetidos em loop dentro de uma mesma narração."""
    clauses = [c.strip() for c in re.split(r"(?<=[.!?;])\s+", text) if c.strip()]
    if len(clauses) > 1:
        kept: List[str] = []
        seen: Set[str] = set()
        for cl in clauses:
            norm = " ".join(_tokenize_norm(cl))
            if not norm or norm in seen:
                continue
            seen.add(norm)
            kept.append(cl)
        text = " ".join(kept)

    # Colapsa n-gramas repetidos consecutivamente (ex.: "cuidado na noite cuidado na noite")
    words = text.split()
    out: List[str] = []
    for w in words:
        out.append(w)
        for n in (5, 4, 3, 2, 1):
            if len(out) >= n * 2:
                a = [_strip_accents(x).lower().strip(".,;:!?") for x in out[-n:]]
                b = [_strip_accents(x).lower().strip(".,;:!?") for x in out[-2 * n:-n]]
                if a == b:
                    del out[-n:]
                    break
    return " ".join(out).strip()


def _deterministic_repair_script(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    frozen_count: int = 0,
) -> Tuple[Dict[str, Any], List[str]]:
    """Reparo determinístico local para garantir roteiro válido mesmo após esgotar retries do LLM."""
    warnings: List[str] = []
    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    repaired = json.loads(json.dumps(script_data))
    scenes = repaired.get("scenes") or []
    title = str(repaired.get("title") or "este assunto").strip()

    seen_norms: List[Set[Tuple[str, ...]]] = []
    for idx, sc in enumerate(scenes):
        text = sanitize_narration(sc.get("narration") or "")
        if idx < frozen_count:
            seen_norms.append(_ngrams(_tokenize_norm(text), n=4))
            sc["narration"] = text
            continue

        deduped = _dedupe_narration_loops(text)
        if deduped != text:
            warnings.append(f"Cena {idx + 1}: repetições em loop removidas localmente.")
            text = deduped

        lang_err = _detect_language_drift(text)
        words = _tokenize_norm(text)
        is_placeholder = len(words) < 2 or any(pat.search(text) for pat in _PLACEHOLDER_PATTERNS)

        cur_grams = _ngrams(words, n=4)
        is_dup = False
        for prev_set in seen_norms:
            if cur_grams and prev_set:
                jaccard = len(cur_grams & prev_set) / max(1, len(cur_grams | prev_set))
                if jaccard >= 0.55:
                    is_dup = True
                    break

        if lang_err or is_placeholder or is_dup:
            headline = str(sc.get("headline") or f"Ponto {idx + 1}").strip()
            text = (
                f"No passo {idx + 1}, observe o ponto decisivo sobre {headline.lower()} "
                f"para dominar {title.lower()} sem cometer erros comuns."
            )
            warnings.append(f"Cena {idx + 1}: reconstruída localmente após falha persistente do LLM.")
            words = _tokenize_norm(text)
            cur_grams = _ngrams(words, n=4)

        sc["narration"] = text
        seen_norms.append(cur_grams)

    # Apara excesso se estourar orçamento de palavras (especialmente Shorts 9:16)
    budget = (
        150
        if vfmt == "short_9_16"
        else max(240, int((int(target_duration_sec or 120)) * WORDS_PER_SEC_PTBR * 1.55))
    )
    running_words = 0
    for idx, sc in enumerate(scenes):
        raw_words = str(sc.get("narration") or "").split()
        if running_words + len(raw_words) <= budget:
            running_words += len(raw_words)
            continue
        remaining = max(0, budget - running_words)
        if remaining >= 6:
            trimmed = " ".join(raw_words[:remaining]).rstrip(",;:") + "."
            sc["narration"] = trimmed
            running_words += remaining
            warnings.append(f"Cena {idx + 1}: aparada para respeitar orçamento de duração ({budget} palavras).")
        elif idx >= max(1, frozen_count):
            sc["_drop"] = True
            warnings.append(f"Cena {idx + 1}: removida por ultrapassar o teto de duração.")

    repaired["scenes"] = [sc for sc in scenes if not sc.get("_drop")]
    if not repaired["scenes"]:
        repaired["scenes"] = [
            {
                "id": "cena_1",
                "narration": f"Entenda os pontos principais sobre {title} de forma direta e prática.",
                "visual_type": "hook",
                "headline": title[:60],
                "subheadline": "",
                "moodles": [],
                "chart_data": [],
                "camera_preset": "overview",
                "broll_tag": "",
            }
        ]
    for sc in repaired["scenes"]:
        sc.pop("_drop", None)

    final_check = validate_script(
        repaired,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    return final_check["sanitized_script"], warnings


def regenerate_from_scene(
    channel: Dict[str, Any],
    base_script: Dict[str, Any],
    scene_index: int,
    llm_caller: Callable[..., str],
    issues: Optional[List[Dict[str, Any]]] = None,
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Congela cenas 0..scene_index-1 e regenera cirurgicamente apenas da cena scene_index em diante."""
    raw_scenes = list(base_script.get("scenes") or [])
    idx = max(0, min(int(scene_index), len(raw_scenes)))
    frozen_scenes = raw_scenes[:idx]
    target_total = max(len(raw_scenes), idx + 1)
    needed_tail_count = max(1, target_total - idx)

    frozen_summary = [
        {
            "cena": i + 1,
            "id": sc.get("id") or f"cena_{i + 1}",
            "headline": sc.get("headline") or "",
            "narration": sc.get("narration") or "",
        }
        for i, sc in enumerate(frozen_scenes)
    ]

    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    current_issues = list(issues or [])
    issues_resolved: List[str] = [str(it.get("message") or it) for it in current_issues]
    warnings: List[str] = []
    attempts = 0
    best_script = json.loads(json.dumps(base_script))

    for attempt in range(1, max(1, int(max_retries)) + 1):
        attempts = attempt
        repeat_penalty = round(1.12 + (attempt - 1) * 0.1, 2)
        frequency_penalty = round(0.25 + (attempt - 1) * 0.25, 2)

        issues_text = "\n".join(f"- {it.get('message') if isinstance(it, dict) else it}" for it in current_issues) or (
            f"- Reescreva a partir da cena {idx + 1} com progressão inédita, ritmo forte e 100% em PT-BR."
        )
        budget_note = (
            f"FORMATO CURTO 9:16: o roteiro INTEIRO (incluindo as cenas congeladas) deve ficar abaixo de {SHORTS_MAX_WORDS} palavras."
            if vfmt == "short_9_16"
            else f"FORMATO LONGO 16:9: mantenha progressão clara e duração alvo próxima de {target_duration_sec or 90}s."
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "Você é um roteirista sênior brasileiro. Responda EXCLUSIVAMENTE com um JSON válido em PT-BR, "
                    "sem <think>, sem markdown e sem rubricas cênicas entre colchetes na narração."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Canal: {channel.get('nome', '')} | Nicho: {channel.get('nicho', '') or 'geral'}\n"
                    f"Título do vídeo: {base_script.get('title', '')}\n"
                    f"Template: {template_type} | {budget_note}\n\n"
                    f"CENAS JÁ CONGELADAS E APROVADAS (NÃO reescreva nem repita o conteúdo delas):\n"
                    f"{json.dumps(frozen_summary, ensure_ascii=False, indent=2)}\n\n"
                    f"PROBLEMAS DETECTADOS A CORRIGIR:\n{issues_text}\n\n"
                    f"Reescreva SOMENTE as {needed_tail_count} cena(s) a partir da cena {idx + 1} até o final.\n"
                    'Retorne EXATAMENTE o JSON: {"scenes": [{"id": "cena_X", "narration": "...", "visual_type": "info", '
                    '"headline": "...", "subheadline": "", "moodles": [], "chart_data": [], "camera_preset": "overview", "broll_tag": ""}]}'
                ),
            },
        ]

        try:
            raw_reply = llm_caller(
                messages,
                attempt=attempt,
                repeat_penalty=repeat_penalty,
                frequency_penalty=frequency_penalty,
            )
            parsed = extract_and_repair_json(raw_reply)
            tail_scenes = parsed.get("scenes")
            if not isinstance(tail_scenes, list) or not tail_scenes:
                raise ValueError("LLM não retornou lista 'scenes' na regeneração parcial.")

            # Se o LLM devolveu o roteiro inteiro por engano, recorta só a cauda
            if len(tail_scenes) >= len(frozen_scenes) + 1 and frozen_scenes:
                first_frozen_norm = " ".join(_tokenize_norm(frozen_scenes[0].get("narration") or ""))
                first_ret_norm = " ".join(_tokenize_norm(str((tail_scenes[0] or {}).get("narration") or "")))
                if first_frozen_norm and first_frozen_norm == first_ret_norm:
                    tail_scenes = tail_scenes[len(frozen_scenes):]

            merged = {
                **base_script,
                "scenes": [*frozen_scenes, *tail_scenes],
            }
            check = validate_script(
                merged,
                video_format=vfmt,
                target_duration_sec=target_duration_sec,
                template_type=template_type,
            )
            best_script = check["sanitized_script"]
            if check["valid"]:
                return best_script, {
                    "status": "corrigido",
                    "valid": True,
                    "attempts": attempts,
                    "frozen_count": len(frozen_scenes),
                    "fixed_from_scene": idx + 1,
                    "issues_resolved": issues_resolved,
                    "warnings": warnings,
                    "repaired_locally": False,
                    "estimated_duration_sec": check["estimated_duration_sec"],
                }
            current_issues = check["issues"]
        except Exception as exc:
            warnings.append(f"Tentativa {attempt} de regeneração parcial falhou: {exc}")

    repaired_script, repair_warnings = _deterministic_repair_script(
        best_script,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
        frozen_count=len(frozen_scenes),
    )
    warnings.extend(repair_warnings)
    final_check = validate_script(
        repaired_script,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    return final_check["sanitized_script"], {
        "status": "reparado_localmente",
        "valid": final_check["valid"],
        "attempts": attempts,
        "frozen_count": len(frozen_scenes),
        "fixed_from_scene": idx + 1,
        "issues_resolved": issues_resolved,
        "warnings": warnings,
        "repaired_locally": True,
        "estimated_duration_sec": final_check["estimated_duration_sec"],
    }


def generate_guarded_script(
    channel: Dict[str, Any],
    initial_messages: List[Dict[str, str]],
    llm_caller: Callable[..., str],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Executa geração inicial via LLM, valida cena a cena e aplica regeneração cirúrgica se houver loop/alucinação."""
    raw_initial = llm_caller(
        initial_messages,
        attempt=0,
        repeat_penalty=1.08,
        frequency_penalty=0.15,
    )
    parsed_initial = extract_and_repair_json(raw_initial)
    check = validate_script(
        parsed_initial,
        video_format=video_format,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    if check["valid"]:
        return check["sanitized_script"], {
            "status": "validado",
            "valid": True,
            "attempts": 1,
            "frozen_count": len(check["sanitized_script"].get("scenes") or []),
            "fixed_from_scene": None,
            "issues_resolved": [],
            "warnings": [],
            "repaired_locally": False,
            "estimated_duration_sec": check["estimated_duration_sec"],
        }

    bad_idx = int(check["first_bad_index"] or 0)
    fixed_script, report = regenerate_from_scene(
        channel=channel,
        base_script=check["sanitized_script"],
        scene_index=bad_idx,
        llm_caller=llm_caller,
        issues=check["issues"],
        video_format=video_format,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
        max_retries=max_retries,
    )
    report["attempts"] = int(report.get("attempts", 0)) + 1
    return fixed_script, report
