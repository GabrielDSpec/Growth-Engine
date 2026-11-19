import json
import requests

from core.cutter import _gerar_resposta_ollama, _texto_bruto_ollama, sanitizar_descricao_llm

PROMPT_VACA_ROXA_BIGODE = """
Você é o estrategista sênior de growth do canal @aquelecaradebigode, operando sob a Teoria da Vaca Roxa (Seth Godin).
O mercado está entupido de "vacas comuns" (conteúdo previsível). O corte só vence se for UMA VACA ROXA: algo que faça o espectador fechar o short e pensar "caramba, preciso mostrar isso para alguém" ou gerar um take-double/curiosidade visceral.

ARQUÉTIPOS VALIDADOS DO CANAL:
1. TECH/PERRENGUE: Risco real, erro caro ou descoberta técnica tensa (ex: "Queimei minha nova RX 9060 XT?").
2. MICRO-AVENTURA: Deslocamento / rota incomum com atrito real (ex: "Fui de SP pra Bertioga de trem e Uber").
3. NATUREZA/DESAFIO: Força bruta vs obstáculo hostil (ex: "Drone vs Vento Forte").
4. TURISMO/SAZONAL: Impacto visual bruto em evento/local (ex: "Chuva de Pétalas na ExpoFlora 2025").

CRITÉRIOS DE FILTRAGEM (VACA ROXA):
- O tema é apenas informativo? REJEITE ouforce o ângulo de conflito/descoberta.
- Promessa clara: O espectador entende o ganho/transformação em 1 segundo? [cite: 1]
- Substância: O corte suporta o título sem clickbait mentiroso (mentir é crime/lixo; chamar atenção para algo real é estratégia) [cite: 1].

REGRAS DE OURO PARA ALTO CTR E RETENÇÃO:
- Título: Máximo de 55 caracteres. Proibido parecer uma manchete de jornal ou portal de notícias.
- O título não deve entregar o final da história ou a resolução. Ele deve apresentar a ameaça, o risco, o desafio absurdo, a curiosidade ou a dor (ex: "Fiz X e quebrei a cara", "A pior rota pra Bertioga?").
- Linguagem nativa da internet: Use o tom de voz coloquial e direto. É permitido usar elipses (...) e gírias de nicho. Proibido jargão corporativo ou clichês de IA (como "Descubra", "Neste vídeo", "A incrível jornada", "Acompanhe").
- Descrição: escreva uma frase factual e neutra, baseada somente no trecho e nas entidades confirmadas. Não use suspense artificial, templates dramáticos, frases como "E tudo ia bem..." ou promessas sobre um final que não aparece no material.
- Preserve nomes próprios e modelos técnicos exatamente como na transcrição original.

TRANSCRIÇÃO / CONTEXTO DO CORTE:
{contexto}

Analise internamente se o corte é uma Vaca Roxa. Se for, gere o JSON puro abaixo (sem markdown fora):
{{
  "vaca_roxa": true,
  "indice_remarkabilidade": "alta/media",
  "pilar": "NOME_DO_PILAR",
  "titulo": "...",
    "descricao": "Descrição curta, engajante e fiel ao conteúdo, em paráfrase e sem copiar a fala.",
    "hashtags": ["#temaDoCorte", "#assuntoRelacionado"],
  "angulo_diferente": "ESCREVA AQUI O MOTIVO REAL DESTE CORTE SER REMARKÁVEL",
  "tags": ["tag1", "tag2", "tag3"]
}}
"""

def _texto_curto(valor, campo, limite):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"Metadado inválido: {campo} precisa ser uma string não vazia.")
    return valor.strip()[:limite]


def _lista_de_strings(valor, campo):
    if not isinstance(valor, list) or any(not isinstance(item, str) or not item.strip() for item in valor):
        raise ValueError(f"Metadado inválido: {campo} precisa ser uma lista de strings.")
    return [item.strip() for item in valor]


def _validar_metadados_llm(resposta, contexto_corte):
    if not isinstance(resposta, dict):
        raise ValueError("Resposta de metadados inválida: o JSON precisa ser um objeto.")
    titulo = _texto_curto(resposta.get("titulo"), "titulo", 120)
    tags = _lista_de_strings(resposta.get("tags"), "tags")
    resultado = dict(resposta)
    resultado["titulo"] = titulo
    resultado["tags"] = tags
    for campo in ("descricao", "descricao_short", "justificativa", "angulo_diferente", "pilar"):
        if campo in resultado:
            if not isinstance(resultado[campo], str):
                raise ValueError(f"Metadado inválido: {campo} precisa ser texto.")
            resultado[campo] = sanitizar_descricao_llm(resultado[campo], contexto_corte)
    for campo in ("hashtags",):
        if campo in resultado:
            resultado[campo] = _lista_de_strings(resultado[campo], campo)
    return resultado


def _decodificar_metadados_llm(texto, contexto_corte):
    try:
        resposta = json.loads(texto)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("Resposta de metadados do Ollama não é JSON válido.") from error
    return _validar_metadados_llm(resposta, contexto_corte)


def gerar_metadados_blindados(contexto_corte: str) -> dict:
    prompt = PROMPT_VACA_ROXA_BIGODE.format(contexto=contexto_corte)
    try:
        response = _gerar_resposta_ollama(
            prompt,
            timeout=60,
            json_schema="json",
            num_ctx=8192,
            num_predict=2048,
        )
        if response.get("status_code") != 200:
            raise requests.RequestException(f"Ollama HTTP {response.get('status_code')} ao gerar metadados.")
        return _decodificar_metadados_llm(_texto_bruto_ollama(response), contexto_corte)
    except ValueError:
        raise
    except (OSError, requests.RequestException, json.JSONDecodeError, TypeError) as e:
        print(f"⚠️ Erro ao gerar metadata Vaca Roxa: {e}")
        return {}


PROMPT_HORARIO_CORTE = """
Analise este corte de YouTube Shorts e indique quando o público teria maior propensão a assistir organicamente.
Use apenas o tema, a urgência e o comportamento esperado do público descritos no contexto. Não invente dados de analytics.
Responda somente JSON válido:
{{
  "periodo": "manha|almoco|tarde|noite",
  "dias_preferidos": [0, 1, 2, 3, 4, 5, 6],
  "confianca": 0,
  "justificativa": "..."
}}
Os dias usam 0=segunda-feira e 6=domingo. Escolha no máximo três dias e uma confiança de 0 a 1.
Contexto:
__CONTEXTO_CORTE__
"""


def recomendar_horario_corte(contexto_corte: str) -> dict:
    try:
        response = _gerar_resposta_ollama(
            PROMPT_HORARIO_CORTE.replace("__CONTEXTO_CORTE__", contexto_corte),
            timeout=60,
            json_schema="json",
            num_ctx=2048,
            num_predict=512,
        )
        if response.get("status_code") != 200:
            raise requests.RequestException(f"Ollama HTTP {response.get('status_code')} ao recomendar horário.")
        result = json.loads(_texto_bruto_ollama(response) or "{}")
        periodo = result.get("periodo") if result.get("periodo") in {"manha", "almoco", "tarde", "noite"} else "noite"
        dias = [int(dia) for dia in result.get("dias_preferidos", []) if str(dia).isdigit() and 0 <= int(dia) <= 6][:3]
        return {"periodo": periodo, "dias_preferidos": dias, "confianca": max(0, min(1, float(result.get("confianca", 0)))), "justificativa": str(result.get("justificativa", ""))[:500]}
    except (OSError, requests.RequestException, ValueError, TypeError, json.JSONDecodeError):
        return {"periodo": "noite", "dias_preferidos": [], "confianca": 0, "justificativa": "Sem recomendação semântica disponível; usando os sinais do canal."}