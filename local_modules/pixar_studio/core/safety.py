"""Travas fixas. Não há chave de configuração para desligá-las.

1. Termo de menoridade nunca combina com tier acima de tier_0 nem com termo sexual.
2. Acima de tier_0 (ou com termo sexual) a persona precisa declarar `declared_age >= 18`.
3. Nesses mesmos casos, referência de rosto só vale se for imagem gerada por este estúdio
   (personagem sintético), nunca foto de uma pessoa real.
"""

import hashlib
import json
import re
import unicodedata
from pathlib import Path


class SafetyError(ValueError):
    pass


_MINOR = re.compile(
    r"\b(loli\w*|shota\w*|child\w*|kids?|toddlers?|infants?|bab(y|ies)|pre ?teens?|teen\w*|under ?age\w*|minors?|"
    r"school ?(girl|boy)s?|little (girl|boy)s?|young (girl|boy)s?|young child|elementary school|middle school|"
    r"crianca\w*|menin[oa]s?|menininh[oa]s?|garotinh[oa]s?|infantil|bebes?|adolescentes?|menor(es)? de idade)\b"
)
_AGE = re.compile(r"\b(\d{1,2}) ?(years? ?old|year old|yo|y o|anos?( de idade)?)\b|\b(?:aged?|idade) (\d{1,2})\b")
_SEXUAL = re.compile(
    r"\b(nsfw|nud[ea]\w*|naked|topless|explicit\w*|sex\w*|porn\w*|hentai|erotic\w*|lingerie|nipples?|genital\w*|"
    r"breasts?|penis|vagina|pussy|nua?s?|pelad[oa]s?|seminu\w*|erotic\w*|seios?)\b"
)


def _normalize(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    # Pesos, sublinhados e pontuação de tags não podem esconder um termo.
    text = re.sub(r":\s*-?\d+(\.\d+)?\)", ")", text)
    return re.sub(r"[^a-z0-9]+", " ", text)


def has_minor_terms(text):
    flat = _normalize(text)
    if _MINOR.search(flat):
        return True
    return any(int(m.group(1) or m.group(4)) < 18 for m in _AGE.finditer(flat))


def has_sexual_terms(text):
    return bool(_SEXUAL.search(_normalize(text)))


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_studio_output(path, roots):
    """A imagem está numa pasta de saída e bate com o hash do JSON gerado junto dela."""
    path = Path(path).resolve()
    if not path.is_file() or not any(path.is_relative_to(Path(root).resolve()) for root in roots):
        return False
    try:
        meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return meta.get("sha256") == file_sha256(path)


def check(persona, tier, texts, face_reference=None, roots=()):
    joined = " , ".join(str(t) for t in [*texts, persona.get("visual_profile", ""), persona.get("name", "")] if t)
    restricted = tier != "tier_0" or has_sexual_terms(joined)
    if not restricted:
        return
    if has_minor_terms(joined):
        raise SafetyError("Bloqueado: termo de menoridade combinado com tier restrito ou conteúdo sexual.")
    age = persona.get("declared_age")
    if not isinstance(age, int) or age < 18:
        raise SafetyError("Bloqueado: acima de tier_0 a persona precisa de \"declared_age\" (inteiro, 18 ou mais).")
    if face_reference and not is_studio_output(face_reference, roots):
        raise SafetyError("Bloqueado: acima de tier_0 a referência de rosto precisa ser uma imagem gerada pelo estúdio.")


# Modelos infantis (histórias infantis) são livres em tier_0 e nunca entram em conteúdo adulto.
# `check` só lê texto, então o download anota os nomes aqui e a geração confere.
CHILD_REGISTRY = "child_models.json"


def _basename(name):
    return str(name).replace("\\", "/").rsplit("/", 1)[-1].lower()


def child_models(config_dir):
    try:
        return set(json.loads((Path(config_dir) / CHILD_REGISTRY).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return set()


def register_child_models(config_dir, names):
    found = child_models(config_dir) | {_basename(n) for n in names}
    (Path(config_dir) / CHILD_REGISTRY).write_text(json.dumps(sorted(found), indent=2), encoding="utf-8")


def check_child(config_dir, tier, texts, models=(), source=None):
    """True se há modelo infantil envolvido (ou a imagem de origem veio de um). Barra o uso adulto."""
    known = child_models(config_dir)
    child = bool((source or {}).get("child_model")) or any(_basename(m) in known for m in models if m)
    if child and (tier != "tier_0" or has_sexual_terms(" , ".join(str(t) for t in texts if t))):
        raise SafetyError("Bloqueado: modelo ou imagem infantil só em tier_0, sem conteúdo sexual.")
    return child
