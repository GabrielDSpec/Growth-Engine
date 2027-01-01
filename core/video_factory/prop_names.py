"""Nomes de objetos do roteiro: apelidos em português e inglês, id canônico e termos de busca nos acervos."""

import re
import unicodedata
from typing import Any, List

# Mesmos ids de `remotion_studio/src/styles/stage/props.ts`: estes têm desenho próprio no estúdio, com ou sem rede.
PROP_KINDS = (
    "payphone", "vhs_tape", "tv", "tape_player", "radio", "door", "flashlight", "chair",
    "table", "suitcase", "letter", "photo", "lamp", "mirror", "bed", "crate", "clock", "fire", "comment_card",
    "test_tube", "lab_notebook",
)
_ALIASES = {
    "payphone": "orelhao orelha_publica telefone_publico cabine_telefonica cabine_de_telefone phone_booth phonebooth public_phone telephone_booth pay_phone",
    "vhs_tape": "fita fita_cassete fita_k7 fita_vhs fita_de_video vhs videocassete tape cassette cassette_tape video_tape videotape",
    "tv": "televisao televisor television tv_antiga crt crt_tv monitor_antigo",
    "tape_player": "gravador toca_fitas walkman tape_recorder cassette_player recorder",
    "radio": "radio_antigo radinho old_radio",
    "door": "porta portao doorway gate porta_de_entrada",
    "flashlight": "lanterna torch",
    "chair": "cadeira poltrona armchair banco stool",
    "table": "mesa escrivaninha desk balcao counter",
    "suitcase": "mala maleta briefcase luggage bagagem",
    "letter": "carta bilhete envelope note recado carta_antiga",
    "photo": "foto fotografia retrato photograph picture porta_retrato photo_frame",
    "lamp": "luminaria abajur poste floor_lamp lampada",
    "mirror": "espelho",
    "bed": "cama",
    "crate": "caixa caixote box caixa_de_madeira package pacote",
    # Sem desenho próprio: o nome em inglês é o que os acervos indexam.
    "umbrella": "guarda_chuva sombrinha",
    "bicycle": "bicicleta bike",
    "car": "carro automovel",
    "knife": "faca punhal",
    "key": "chave",
    "keys": "chaves",
    "camera": "camera_fotografica filmadora",
    "camcorder": "camera_de_video",
    "clock": "relogio relogio_de_parede",
    "fire": "fogo fogueira chama chamas lareira campfire fireplace",
    "comment_card": "comentario comentarios comment comment_card balao_de_comentario",
    "watch": "relogio_de_pulso",
    "candle": "vela",
    "lantern": "lampiao candeeiro",
    "gravestone": "tumulo lapide sepultura",
    "coffin": "caixao",
    "doll": "boneca",
    "mask": "mascara",
    "ladder": "escada escada_de_mao",
    "trash_can": "lixeira lata_de_lixo garbage_can",
    "dumpster": "conteiner cacamba container",
    "mailbox": "caixa_de_correio caixa_postal",
    "computer": "computador",
    # Na fala em português "caderno" e "lab notebook" são papel; o computador tem nome próprio.
    "laptop": "computador_portatil notebook_computer",
    "piano": "piano_antigo",
    "guitar": "violao guitarra",
    "backpack": "mochila",
    "barrel": "barril tambor",
    "bench": "banco_de_praca park_bench",
    "fridge": "geladeira refrigerator refrigerador",
    "bookshelf": "estante estante_de_livros",
    "wardrobe": "guarda_roupa armario closet",
    "fountain": "chafariz",
    "tree": "arvore",
    "trophy": "trofeu",
    "bottle": "garrafa",
    "gun": "arma revolver pistola",
    "map": "mapa",
    "diary": "diario journal",
    # Papel de anotar: nunca o computador, nem o diário fechado.
    "lab_notebook": "notebook caderno caderneta bloco_de_notas bloco_de_anotacoes caderno_de_laboratorio caderno_de_anotacoes notebook_paper",
    "test_tube": "tubo_de_ensaio tubos_de_ensaio",
    "microscope": "microscopio",
    "compass": "bussola",
    "magnifying_glass": "lupa magnifying_lens",
    "flask": "frasco erlenmeyer",
    "petri_dish": "placa_de_petri",
    "syringe": "seringa",
    "clipboard": "prancheta",
    "pen": "caneta",
    "pencil": "lapis",
    "typewriter": "maquina_de_escrever",
    "statue": "estatua",
    "sword": "espada",
    "cross": "cruz crucifixo",
    "control_panel": "painel painel_de_controle",
    "map_marker": "pino_de_mapa",
    "boat": "barco canoa bote",
    "book": "livro",
    "hammer": "martelo marreta",
    "chest": "bau arca treasure_chest bau_antigo",
    "flower": "flor flores rosa planta",
    "pocket_watch": "relogio_de_bolso relogio_antigo_de_bolso pocketwatch pocket_watches relogio_de_algibeira",
    "screw": "parafuso screws",
    "gear": "engrenagem cog gears",
    "padlock": "cadeado",
    "axe": "machado",
    "wrench": "chave_inglesa chave_de_boca chave_de_fenda ferramenta",
    "shovel": "pa_de_jardim pa_de_terra enxada",
    "bucket": "balde",
    "cup": "xicara caneca copo mug",
    "plate": "prato",
    "coin": "moeda",
    "crown": "coroa",
    "hat": "chapeu",
    "rope": "corda",
    "brush": "pincel",
    "bone": "osso",
    "apple": "maca",
    "egg": "ovo",
    "ball": "bola",
    "bag": "sacola bolsa",
    "basket": "cesto cesta",
}
_CANON = {alias: kind for kind, names in _ALIASES.items() for alias in (kind, *names.split())}


def slug(value: Any, limit: int = 32) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", str(value or "").lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:limit].strip("_")


def _singular(name: str) -> str:
    """`parafusos`, `relogios_de_bolso`, `paes`: o singular só vale quando é um nome conhecido."""
    words = name.split("_")
    head = words[0]
    options = [head[:-1]] if head.endswith("s") else []
    options += [head[:-2]] if head.endswith("es") else []
    options += [head[:-3] + "ao"] if head.endswith(("oes", "aes")) else []
    return next((joined for joined in ("_".join([o, *words[1:]]) for o in options) if joined in _CANON), name)


def canonical_prop(value: Any) -> str:
    """Id em inglês do objeto, ou o próprio nome normalizado quando não há apelido conhecido."""
    name = slug(value)
    found = _CANON.get(name) or _CANON.get(_singular(name))
    if found:
        return found
    # `orelhao_1`, `telefone_publico_velho`: o nome principal ainda manda.
    parts = re.sub(r"_\d+$", "", name).split("_")
    for size in range(len(parts), 0, -1):
        head = "_".join(parts[:size])
        if head in _CANON:
            return _CANON[head]
    return "_".join(parts)


def is_known_prop(value: Any) -> bool:
    return canonical_prop(value) in _ALIASES


def names_of(kind: str) -> List[str]:
    """Todos os nomes de um objeto: servem para achá-lo na narração."""
    return [kind, *_ALIASES.get(kind, "").split()]


# Buscas no acervo 3D, em ordem de preferência; sem linha aqui, vale o próprio id.
_SEARCHES = {
    "payphone": ("payphone stand", "pay phone booth", "telephone booth"),
    "tv": ("crt television", "old television"),
    "door": ("wooden door", "door set"),
    "chair": ("dining chair", "wooden chair", "chair"),
    "table": ("wooden table", "dining table", "side table"),
    "radio": ("vintage radio", "radio set"),
    "lamp": ("floor lamp", "table lamp"),
    "bed": ("single bed", "bed"),
    "crate": ("wooden crate", "crate"),
    "car": ("sedan", "car"),
    "bicycle": ("city bicycle", "parked bicycle", "bicycle"),
    "trash_can": ("trash can", "litter bin"),
    "fridge": ("refrigerator", "fridge"),
    # Peças de cenário: o nome solto traria uma rampa de gado ou um barco-dragão.
    "boat": ("small fishing boat", "rowboat"),
    "dock": ("dock platform",),
    "lab_notebook": ("lab notebook",),
    "microscope": ("research microscope", "microscope"),
    "magnifying_glass": ("magnifying lens",),
    "flask": ("alchemy flask",),
    "petri_dish": ("petri dish",),
    "clipboard": ("waybill clipboard", "clipboard"),
    "pencil": ("graphite pencil",),
    # Âncoras de cenário (`places.json`).
    "lab_bench": ("lab bench",),
    "test_tube_rack": ("sample tube rack",),
    "monitor": ("desk monitor",),
    "filing_cabinet": ("filing cabinet",),
    "kitchen_sink": ("kitchen sink",),
    "bookshelf": ("library shelf run", "bookshelf"),
    "scales": ("balance scale",),
    "stove": ("kitchen stove", "stove"),
    "chest": ("treasure chest",),
    "flower": ("wildflower plant", "flower pot", "flower"),
    "hammer": ("hammer",),
}


def search_terms(kind: str) -> List[str]:
    return list(_SEARCHES.get(kind, (kind.replace("_", " "),)))
