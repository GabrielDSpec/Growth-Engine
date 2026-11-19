import os
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from core.config import DIRETORIO_PROJETO
from core.captions import gerar_ass, gerar_cues_relativos
from core.utils import registrar_log


class MediaToolError(RuntimeError):
    pass


MAX_VIDEO_SECONDS = int(os.getenv("GROWTH_ENGINE_MAX_VIDEO_SECONDS", "10800"))
MAX_DOWNLOAD_BYTES = int(os.getenv("GROWTH_ENGINE_MAX_DOWNLOAD_BYTES", str(2 * 1024 ** 3)))
_YOUTUBE_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def url_youtube_canonica(video_id):
    """Reconstrói a URL somente a partir do ID, descartando parâmetros como list= e index=."""
    video_id = str(video_id or "")
    if not _YOUTUBE_ID_RE.fullmatch(video_id):
        raise MediaToolError("ID de vídeo do YouTube inválido.")
    return f"https://www.youtube.com/watch?v={video_id}"


def aplicar_limites_ytdlp(options):
    """Impõe limites anti-abuso (playlist, tamanho, duração, lives) às opções do yt-dlp."""
    import yt_dlp
    options = dict(options)
    options.update({
        "noplaylist": True,
        "playlist_items": "1",
        "max_filesize": MAX_DOWNLOAD_BYTES,
        "match_filter": yt_dlp.utils.match_filter_func(f"!is_live & duration <= {MAX_VIDEO_SECONDS}"),
        "socket_timeout": options.get("socket_timeout", 30),
    })
    return options


def arquivo_media_valido(caminho):
    try:
        return bool(caminho) and os.path.isfile(caminho) and os.path.getsize(caminho) > 0
    except OSError:
        return False


def nome_seguro_arquivo(nome, fallback="corte", limite=100):
    """Remove caracteres que impedem a criação de arquivos no Windows."""
    valor = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", " ", str(nome or ""))
    valor = re.sub(r"\s+", " ", valor).strip(" .")
    return valor[:limite].rstrip(" .") or fallback


def _resolve_tool(name):
    local = Path(DIRETORIO_PROJETO) / f"{name}.exe"
    return str(local) if local.exists() else shutil.which(name)


def localizar_ferramentas():
    ffmpeg = _resolve_tool("ffmpeg")
    ffprobe = _resolve_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        raise MediaToolError("FFmpeg e FFprobe precisam estar disponíveis.")
    return ffmpeg, ffprobe


def _run(command, timeout):
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise MediaToolError(f"Processo excedeu o timeout de {timeout}s.") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "sem detalhes").strip()[-1000:]
        raise MediaToolError(f"Processo retornou {result.returncode}: {detail}")
    return result


def validar_ferramentas(timeout=10):
    ffmpeg, ffprobe = localizar_ferramentas()
    _run([ffmpeg, "-version"], timeout)
    _run([ffprobe, "-version"], timeout)
    return {"ffmpeg": ffmpeg, "ffprobe": ffprobe}


def obter_duracao(caminho, timeout=30):
    _, ffprobe = localizar_ferramentas()
    if not os.path.isfile(caminho):
        raise MediaToolError("Arquivo de origem não encontrado.")
    result = _run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", caminho], timeout)
    try:
        duration = float(result.stdout.strip())
    except ValueError as error:
        raise MediaToolError("FFprobe não retornou duração válida.") from error
    if duration <= 0:
        raise MediaToolError("Arquivo sem duração válida.")
    return duration


def _filtro_vertical(caminho_origem, inicio, fim):
    try:
        from core.cutter import calcular_corte_com_rosto
        return calcular_corte_com_rosto(caminho_origem, inicio, fim)
    except Exception as error:
        registrar_log(
            f"Smart crop facial indisponível; usando crop central: origem={caminho_origem} "
            f"inicio={inicio:.3f} fim={fim:.3f} erro={type(error).__name__}: {error}"
        )
        return "crop=ih*9/16:ih:(iw-ih*9/16)/2:0"


def _opcoes_encoder_cpu():
    return ["-c:v", "libx264", "-preset", "faster", "-crf", "20", "-pix_fmt", "yuv420p"]


def _opcoes_encoder_amf():
    return ["-c:v", "h264_amf", "-quality", "quality", "-rc", "vbr_peak", "-pix_fmt", "yuv420p"]


@lru_cache(maxsize=4)
def _encoders_disponiveis(ffmpeg):
    try:
        resultado = _run([ffmpeg, "-hide_banner", "-encoders"], 15)
    except MediaToolError:
        return ""
    return f"{resultado.stdout}\n{resultado.stderr}".lower()


def obter_opcoes_encoder(ffmpeg, encoder=None):
    """Seleciona AMF quando disponível e mantém x264 como fallback explícito."""
    preferencia = (encoder or os.getenv("SHORTS_ENCODER", "auto")).strip().lower()
    if preferencia in {"libx264", "cpu"}:
        return {"name": "libx264", "args": _opcoes_encoder_cpu()}
    if preferencia in {"h264_amf", "amf", "auto"} and "h264_amf" in _encoders_disponiveis(ffmpeg):
        return {"name": "h264_amf", "args": _opcoes_encoder_amf()}
    if preferencia not in {"auto", "amf", "h264_amf", "libx264", "cpu"}:
        raise MediaToolError(f"Encoder de vídeo não suportado: {preferencia}")
    return {"name": "libx264", "args": _opcoes_encoder_cpu()}


def _falha_encoder_hardware(error):
    mensagem = str(error).lower()
    marcadores = (
        "h264_amf", "amf", "d3d", "device", "hardware", "encoder not found",
        "cannot load", "not supported", "no capable", "initialization",
    )
    return any(marcador in mensagem for marcador in marcadores)


def _caminho_legenda_ffmpeg(caminho):
    valor = str(caminho).replace("\\", "/")
    valor = valor.replace(":", r"\:").replace("'", r"\'")
    return f"subtitles='{valor}'"


def _adicionar_legenda_filtro(filtro, caminho_legenda, diretorio_fontes=None):
    filtro_legenda = _caminho_legenda_ffmpeg(caminho_legenda)
    if diretorio_fontes:
        fontes = str(diretorio_fontes).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        filtro_legenda += f":fontsdir='{fontes}'"
    if str(filtro or "").startswith("filter_complex:"):
        grafo = str(filtro)[len("filter_complex:"):]
        if "[outv]" not in grafo:
            raise MediaToolError("Filtro complexo de legenda não possui saída [outv].")
        grafo = grafo.replace("[outv]", "[caption_base]", 1)
        return f"filter_complex:{grafo};[caption_base]{filtro_legenda}[outv]"
    return f"{filtro},{filtro_legenda}" if filtro else filtro_legenda


def _filtro_intervalo(filtro, indice, zoom=False):
    atual = filtro[indice] if isinstance(filtro, (list, tuple)) else filtro
    entrada = f"[{indice}:v]"
    saida = f"[v{indice}]"
    if str(atual or "").startswith("filter_complex:"):
        grafo = str(atual)[len("filter_complex:"):].replace("[0:v]", entrada).replace("[outv]", saida)
    else:
        base = str(atual or "").split(",scale=", 1)[0]
        grafo = f"{entrada}{base},scale=1080:1920:flags=bicubic,format=yuv420p{saida}"
    if zoom:
        grafo = grafo.replace(saida, "[zoomed]")
        grafo += f";[zoomed]scale=1242:2208,crop=1080:1920:(iw-1080)/2:(ih-1920)/2[v{indice}]"
    return grafo


def _valores_intervalo(intervalo):
    if isinstance(intervalo, dict):
        return float(intervalo["inicio"]), float(intervalo["fim"])
    return float(intervalo[0]), float(intervalo[1])


def _normalizar_transicao_sugerida(valor):
    valor = str(valor or "seco").strip().lower()
    return valor if valor in {"seco", "fade", "slide"} else "seco"


def _transicao_dos_intervalos(intervalos):
    for intervalo in intervalos or []:
        if isinstance(intervalo, dict) and intervalo.get("transicao_sugerida"):
            return _normalizar_transicao_sugerida(intervalo["transicao_sugerida"])
    return "seco"


def montar_comando_render(
    ffmpeg,
    caminho_origem,
    caminho_saida,
    inicio_render,
    fim_render,
    filtro=None,
    encoder=None,
    caminho_legenda=None,
    diretorio_fontes=None,
    intervalos=None,
    jump_cut=None,
    transicao_sugerida=None,
):
    intervalos = list(intervalos or [])
    if len(intervalos) > 1:
        normalizados = [_valores_intervalo(intervalo) for intervalo in intervalos]
        transicao = _normalizar_transicao_sugerida(transicao_sugerida or _transicao_dos_intervalos(intervalos))
        usar_jump_cut = (transicao == "seco" and len(normalizados) > 1) if jump_cut is None else bool(jump_cut) and transicao == "seco"
        comando = [ffmpeg, "-y"]
        grafo = []
        duracoes = []
        for indice, (inicio, fim) in enumerate(normalizados):
            duracao = max(0.001, fim - inicio)
            duracoes.append(duracao)
            comando.extend(["-ss", f"{inicio:.3f}", "-t", f"{duracao:.3f}", "-i", caminho_origem])
            grafo.append(_filtro_intervalo(filtro, indice, zoom=usar_jump_cut and indice > 0))
            grafo.append(f"[{indice}:a:0]aresample=async=1:first_pts=0[a{indice}]")
        if transicao == "seco":
            entradas = "".join(f"[v{indice}][a{indice}]" for indice in range(len(normalizados)))
            grafo.append(entradas + f"concat=n={len(normalizados)}:v=1:a=1[basev][outa]")
            grafo_final = ";".join(grafo).replace("[basev]", "[outv]", 1)
        else:
            duracao_transicao = max(0.001, min(0.5, min(duracoes)))
            nome_transicao = "fade" if transicao == "fade" else "slideleft"
            video_atual, audio_atual = "[v0]", "[a0]"
            duracao_acumulada = duracoes[0]
            for indice in range(1, len(normalizados)):
                offset = max(0.0, duracao_acumulada - duracao_transicao)
                video_saida, audio_saida = f"[vx{indice}]", f"[ax{indice}]"
                grafo.append(f"{video_atual}[v{indice}]xfade=transition={nome_transicao}:duration={duracao_transicao:.3f}:offset={offset:.3f}{video_saida}")
                grafo.append(f"{audio_atual}[a{indice}]acrossfade=d={duracao_transicao:.3f}:c1=tri:c2=tri{audio_saida}")
                video_atual, audio_atual = video_saida, audio_saida
                duracao_acumulada += duracoes[indice] - duracao_transicao
            grafo_final = ";".join(grafo) + f";{video_atual}null[outv];{audio_atual}anull[outa]"
        if caminho_legenda:
            grafo_final = _adicionar_legenda_filtro(f"filter_complex:{grafo_final}", caminho_legenda, diretorio_fontes)[len("filter_complex:"):]
        opcoes_encoder = obter_opcoes_encoder(ffmpeg, encoder)
        comando.extend([
            "-filter_complex", grafo_final,
            "-map", "[outv]", "-map", "[outa]",
            "-avoid_negative_ts", "make_zero",
            *opcoes_encoder["args"], "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", caminho_saida,
        ])
        return comando
    duracao_render = max(0.001, float(fim_render) - float(inicio_render))
    opcoes_encoder = obter_opcoes_encoder(ffmpeg, encoder)
    comando = [
        ffmpeg, "-y", "-i", caminho_origem, "-ss", f"{float(inicio_render):.3f}",
        "-t", f"{duracao_render:.3f}",
    ]
    filtro = _adicionar_legenda_filtro(filtro, caminho_legenda, diretorio_fontes) if caminho_legenda else filtro
    usa_filtro_complexo = str(filtro or "").startswith("filter_complex:")
    if filtro:
        if usa_filtro_complexo:
            comando.extend(["-filter_complex", str(filtro)[len("filter_complex:"):]])
        else:
            filtro_base = str(filtro).split(",scale=", 1)[0]
            filtro_final = f"{filtro_base},scale=1080:1920:flags=bicubic,format=yuv420p"
            comando.extend(["-vf", filtro_final])
    comando.extend([
        "-avoid_negative_ts", "make_zero",
        "-map", "[outv]" if usa_filtro_complexo else "0:v:0", "-map", "0:a?",
        *opcoes_encoder["args"],
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", caminho_saida,
    ])
    return comando


def _executar_render_com_fallback(
    ffmpeg, caminho_origem, caminho_saida, inicio_render, fim_render, filtro, timeout, caminho_legenda=None, diretorio_fontes=None, intervalos=None, jump_cut=None, transicao_sugerida=None
):
    comando = montar_comando_render(
        ffmpeg, caminho_origem, caminho_saida, inicio_render, fim_render, filtro,
        caminho_legenda=caminho_legenda, diretorio_fontes=diretorio_fontes,
        intervalos=intervalos, jump_cut=jump_cut, transicao_sugerida=transicao_sugerida,
    )
    try:
        _run(comando, timeout)
    except MediaToolError as error:
        if "h264_amf" not in comando or not _falha_encoder_hardware(error):
            raise
        registrar_log(f"Falha no AMF, caindo para CPU: {error}")
        if os.path.exists(caminho_saida):
            os.remove(caminho_saida)
        comando_cpu = montar_comando_render(
            ffmpeg,
            caminho_origem,
            caminho_saida,
            inicio_render,
            fim_render,
            filtro,
            encoder="libx264",
            caminho_legenda=caminho_legenda,
            diretorio_fontes=diretorio_fontes,
            intervalos=intervalos,
            jump_cut=jump_cut,
            transicao_sugerida=transicao_sugerida,
        )
        _run(comando_cpu, timeout)


def _cues_para_montagem(legenda_segmentos, intervalos, incluir_palavras=False):
    cues = []
    deslocamento = 0.0
    for inicio, fim in intervalos:
        trecho = gerar_cues_relativos(legenda_segmentos, inicio, fim, incluir_palavras=incluir_palavras)
        for cue in trecho:
            ajustado = dict(cue)
            ajustado["inicio"] = round(float(cue["inicio"]) + deslocamento, 3)
            ajustado["fim"] = round(float(cue["fim"]) + deslocamento, 3)
            if cue.get("palavras"):
                ajustado["palavras"] = [
                    {**palavra, "inicio": round(float(palavra["inicio"]) + deslocamento, 3), "fim": round(float(palavra["fim"]) + deslocamento, 3)}
                    for palavra in cue["palavras"]
                ]
            cues.append(ajustado)
        deslocamento += fim - inicio
    return cues


def renderizar_corte(
    caminho_origem,
    caminho_saida,
    inicio,
    fim,
    filtro=None,
    timeout=600,
    intervalos=None,
    vertical=False,
    legenda_segmentos=None,
    legenda_estilo=None,
    legenda_titulo=None,
    legenda_fonte=None,
    legenda_tamanho=None,
    legenda_posicao=None,
    legenda_stroke_cor=None,
    legenda_stroke_tamanho=None,
    legenda_cor_texto=None,
    legenda_cor_destaque=None,
    legenda_cor_fundo=None,
    legenda_opacidade_fundo=None,
    legenda_posicao_y=None,
    legenda_posicao_x=None,
    legenda_uma_linha=False,
    legenda_animacao=None,
    legenda_diretorio_fontes=None,
    legenda_fontes_permitidas=None,
    transicao_sugerida=None,
):
    ffmpeg, _ = localizar_ferramentas()
    duration = obter_duracao(caminho_origem)
    if not 0 <= float(inicio) < float(fim) <= duration:
        raise MediaToolError("Timestamps do corte estão fora da duração do arquivo.")
    os.makedirs(os.path.dirname(caminho_saida), exist_ok=True)
    intervalos = intervalos or []
    transicao_sugerida = _normalizar_transicao_sugerida(transicao_sugerida or _transicao_dos_intervalos(intervalos))
    gerar_legenda = bool(legenda_segmentos and legenda_estilo)
    if intervalos:
        normalizados = []
        for intervalo in intervalos:
            trecho_inicio, trecho_fim = _valores_intervalo(intervalo)
            if not 0 <= trecho_inicio < trecho_fim <= duration:
                raise MediaToolError("Intervalo de montagem fora da duração do arquivo.")
            normalizados.append((trecho_inicio, trecho_fim))
        filtros = [_filtro_vertical(caminho_origem, inicio_trecho, fim_trecho) if vertical else filtro for inicio_trecho, fim_trecho in normalizados]
        pasta_legenda = None
        caminho_legenda = None
        if gerar_legenda:
            pasta_legenda = tempfile.TemporaryDirectory(prefix="growth-caption-")
            caminho_legenda = os.path.join(pasta_legenda.name, "captions.ass")
            cues = _cues_para_montagem(legenda_segmentos, normalizados, incluir_palavras=legenda_animacao == "karaoke")
            with open(caminho_legenda, "w", encoding="utf-8-sig") as arquivo_legenda:
                arquivo_legenda.write(gerar_ass(cues, legenda_estilo, legenda_titulo, legenda_fonte, legenda_tamanho, legenda_posicao, legenda_stroke_cor, legenda_stroke_tamanho, legenda_cor_texto, legenda_cor_destaque, legenda_cor_fundo, legenda_opacidade_fundo, legenda_posicao_y, legenda_posicao_x, legenda_animacao, legenda_fontes_permitidas, legenda_uma_linha))
        try:
            _executar_render_com_fallback(
                ffmpeg,
                caminho_origem,
                caminho_saida,
                normalizados[0][0],
                normalizados[-1][1],
                filtros,
                timeout,
                caminho_legenda=caminho_legenda,
                diretorio_fontes=legenda_diretorio_fontes,
                intervalos=normalizados,
                jump_cut=True,
                transicao_sugerida=transicao_sugerida,
            )
        finally:
            if pasta_legenda:
                pasta_legenda.cleanup()
        if not arquivo_media_valido(caminho_saida):
            raise MediaToolError("FFmpeg não produziu um arquivo composto válido.")
        return caminho_saida
    filtro_final = _filtro_vertical(caminho_origem, float(inicio), float(fim)) if vertical else filtro
    caminho_legenda = None
    pasta_legenda = None
    if gerar_legenda:
        pasta_legenda = tempfile.TemporaryDirectory(prefix="growth-caption-")
        caminho_legenda = os.path.join(pasta_legenda.name, "captions.ass")
        cues = gerar_cues_relativos(legenda_segmentos, float(inicio), float(fim), incluir_palavras=legenda_animacao == "karaoke")
        with open(caminho_legenda, "w", encoding="utf-8-sig") as arquivo_legenda:
            arquivo_legenda.write(gerar_ass(cues, legenda_estilo, legenda_titulo, legenda_fonte, legenda_tamanho, legenda_posicao, legenda_stroke_cor, legenda_stroke_tamanho, legenda_cor_texto, legenda_cor_destaque, legenda_cor_fundo, legenda_opacidade_fundo, legenda_posicao_y, legenda_posicao_x, legenda_animacao, legenda_fontes_permitidas, legenda_uma_linha))
    try:
        _executar_render_com_fallback(
            ffmpeg,
            caminho_origem,
            caminho_saida,
            inicio,
            fim,
            filtro_final,
            timeout,
            caminho_legenda=caminho_legenda,
            diretorio_fontes=legenda_diretorio_fontes,
        )
    except Exception:
        if os.path.exists(caminho_saida):
            os.remove(caminho_saida)
        raise
    finally:
        if pasta_legenda:
            pasta_legenda.cleanup()
    if not arquivo_media_valido(caminho_saida):
        raise MediaToolError("FFmpeg não produziu um arquivo final válido.")
    return caminho_saida
