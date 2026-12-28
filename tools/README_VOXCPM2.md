# Clonagem de Voz Local com VoxCPM2 (Ambiente Isolado)

A Fábrica de Vídeos do **Growth Engine** integra clonagem de voz local via HTTP (`http://127.0.0.1:8095`) ou CLI externa, **sem instalar PyTorch dentro do `.venv` principal** do aplicativo.

---

## 1. Criar ambiente virtual separado (`.venv-tts`)

Execute no PowerShell na raiz do projeto:

```powershell
cd "C:\Users\gabri\OneDrive\Desktop\scripts\Youtube\Growth Engine"
python -m venv .venv-tts
.\.venv-tts\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

### Opção A — GPU AMD Radeon no Windows (ROCm / DirectML / PyTorch)
Instale a build de PyTorch compatível com sua GPU AMD (ROCm preview Windows ou DirectML conforme sua série RX):

```powershell
# Exemplo CPU estável (funciona em qualquer máquina Windows):
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install voxcpm numpy
```

> Caso prefira inferência C++/Vulkan/ROCm ultraleve sem PyTorch (como `audio.cpp` / binário externo), configure `VF_VOICE_CLONE_CMD` no `.env` e selecione o motor **`voxcpm2_cli`** no canal.

---

## 2. Iniciar o servidor local VoxCPM2

### Modo Real (carrega `openbmb/VoxCPM2` sob demanda):
```powershell
.\.venv-tts\Scripts\python.exe tools\voxcpm2_server.py --port 8095
```

### Modo Mock (teste rápido sem GPU/PyTorch, gera WAV 48 kHz):
```powershell
.\.venv\Scripts\python.exe tools\voxcpm2_server.py --mock --port 8095
```

Verifique se está ativo acessando `http://127.0.0.1:8095/health` ou clicando em **Verificar** na aba **Canais & DNA**.

---

## 3. Como gravar um bom `voice_ref.wav`

- **Duração ideal:** 6 a 15 segundos de fala limpa e natural.
- **Qualidade:** sem música de fundo, sem eco forte e sem cortes bruscos.
- **Conversão automática:** ao subir qualquer `.wav`, `.mp3`, `.ogg` ou `.m4a` na aba **Canais & DNA**, o Growth Engine converte automaticamente via FFmpeg para **WAV PCM 16-bit mono 48 kHz** em `media/video_factory/<slug>/voice/voice_ref.wav`.
- **Transcrição (`ref_text`):** preencha exatamente o que foi dito na amostra de referência para fidelidade máxima de timbre e cadência.

---

## 4. Uso de LoRA customizada e Variáveis no `.env`

Se você treinou uma LoRA própria de voz para um canal específico, informe o caminho completo da pasta/arquivo no campo **`lora_path`** da seção **Voz & Clonagem Local** do canal.

Variáveis suportadas no `.env` da raiz:

```env
VF_VOICE_CLONE_URL=http://127.0.0.1:8095
VF_VOICE_CLONE_CMD=
VF_VOICE_ALIGN_WHISPER=0
```

- Ative `VF_VOICE_ALIGN_WHISPER=1` somente se tiver `faster-whisper` instalado para alinhamento palavra-por-palavra via ASR; caso contrário, o alinhador determinístico por peso silábico/pontuação mantém as legendas cravadas na duração real do `ffprobe`.
