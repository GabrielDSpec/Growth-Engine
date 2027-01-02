"""Monta o prompt conforme a família do modelo, sem descartar termos do usuário."""

import requests

from local_modules.pixar_studio.core import ollama

TAG_FAMILIES = ("sdxl_tags",)


def _join_tags(parts):
    seen, out = set(), []
    for part in parts:
        part = str(part or "").strip().strip(",").strip()
        if part and part.lower() not in seen:
            seen.add(part.lower())
            out.append(part)
    return ", ".join(out)


def compose(persona, family, selections=(), user_prompt="", quality_prefix=""):
    """`selections`: itens `{category, tags, prose}` na ordem escolhida."""
    profile = persona.get("visual_profile", "")
    if family in TAG_FAMILIES:
        return _join_tags([quality_prefix, profile, *(s["tags"] for s in selections), user_prompt])
    sentences = []
    for part in [profile, *(
        s.get("prose") or f"{str(s.get('category', 'detail')).replace('_', ' ').capitalize()}: {s['tags']}"
        for s in selections
    ), user_prompt]:
        part = str(part or "").strip().rstrip(".").strip()
        if part:
            sentences.append(part + ".")
    return " ".join(sentences)


def refine(prompt, family, required_terms, settings, session=requests):
    """Reescrita opcional no Ollama. Termos que o modelo perder são recolocados ao final."""
    style = "a comma separated tag list" if family in TAG_FAMILIES else "natural descriptive prose"
    instruction = (f"Rewrite this image prompt as {style}. Keep every original term, weight and LoRA tag "
                   f"verbatim. Do not add new subjects. Reply with the prompt only.\n\n{prompt}")
    try:
        text = ollama.generate(settings, instruction, session=session).strip()
    except (requests.RequestException, ValueError, KeyError):
        return prompt
    if not text:
        return prompt
    missing = [t for t in required_terms if t and t.lower() not in text.lower()]
    return ", ".join([text.rstrip(", "), *missing])
