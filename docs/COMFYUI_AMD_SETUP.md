# ComfyUI local (AMD RX 9060 XT) para as texturas do Video Factory

Servidor de imagem opcional, fora do repositório, usado por `core/video_factory/comfy_assets.py` (texturas e sprites) e
`wan_provider.py` (clipes). Sem ele o render segue com `surface_detail` e ícones.

## Estado desta máquina (levantado em 2027-01-01)

| Item | Estado |
|---|---|
| GPU / driver | RX 9060 XT, driver 32.0.23033.1002 |
| Sistema | **Windows 10 Pro 19045** |
| Python | 3.14 (sistema e `.venv`); o ComfyUI para AMD pede 3.13 |
| RAM / disco livre | 31,9 GB / cerca de 108 GiB |
| Ollama | ativo na 11434 |
| ComfyUI | não instalado (`C:\AI` não existe; 8188, 8189 e 7860 livres) |
| Blender | 5.3 em `C:\Program Files\Blender Foundation` |

**Bloqueio:** a documentação oficial do ComfyUI para AMD com ROCm 10 exige **Windows 11**. Nada abaixo foi executado
nesta máquina; no Windows 10 o caminho não é suportado e pode falhar.

## Instalação base

Pré-requisitos: Windows 11, driver AMD Adrenalin atual, Git e Python 3.13 de 64 bits. Não precisa do HIP SDK.

```powershell
New-Item -ItemType Directory -Force C:\AI; Set-Location C:\AI
git clone https://github.com/Comfy-Org/ComfyUI.git; Set-Location C:\AI\ComfyUI
py -3.13 -m venv venv; .\venv\Scripts\Activate.ps1
pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "torch[device-gfx1200]==2.13.0+rocm10.0.0" "torchvision[device-gfx1200]==0.28.0+rocm10.0.0" "torchaudio==2.11.0.2+rocm10.0.0"
pip install -r requirements.txt
python main.py --listen 127.0.0.1 --port 8188 --enable-dynamic-vram
```

As versões do `torch` vêm da [instalação manual oficial](https://docs.comfy.org/installation/manual_install). A VRAM
dinâmica liga sozinha só a partir do ROCm 7.14 ([opções de inicialização](https://docs.comfy.org/development/comfyui-server/startup-flags));
a opção explícita não atrapalha. Confirme no log que a GPU foi reconhecida.

## Modelos (download manual)

1. Checkpoint (~2 GB): [v1-5-pruned-emaonly-fp16.safetensors](https://huggingface.co/Comfy-Org/stable-diffusion-v1-5-archive/resolve/main/v1-5-pruned-emaonly-fp16.safetensors) em `C:\AI\ComfyUI\models\checkpoints\`.
2. Recorte de fundo: [birefnet.safetensors](https://huggingface.co/Comfy-Org/BiRefNet/resolve/main/background_removal/birefnet.safetensors) em `C:\AI\ComfyUI\models\background_removal\`.
3. Suba o servidor e rode a prova abaixo.

O recorte usa os nós nativos `LoadBackgroundRemovalModel` e `RemoveBackground`; não há nó de terceiros para instalar.

## Ligar na fábrica

| Variável | Padrão |
|---|---|
| `VF_COMFY_ASSETS` | desligado; `1` liga |
| `VF_COMFY_URL` | `VF_WAN_COMFY_URL` ou `http://127.0.0.1:8188` |
| `VF_COMFY_MODEL` | `v1-5-pruned-emaonly-fp16.safetensors` |
| `VF_COMFY_BG_MODEL` | `birefnet.safetensors` |
| `VF_COMFY_TIMEOUT_SEC` | `180` |

## Prova isolada

Na raiz do projeto, com o ComfyUI no ar. Gera uma textura, mede o tempo e testa o `POST /free`:

```powershell
$env:VF_COMFY_ASSETS = "1"
.\.venv\Scripts\python.exe -c "import time, shutil, pathlib; from core.video_factory import comfy_assets as c; s = c.request('texture', c.texture_prompt('stars', 'moonlit', 'observatorio', 'stylized_3d'), 'stylized_3d'); k = c.client(); t = time.time(); c.generate(k, s); print(round(time.time() - t, 1), 's; free:', k.free()); o = pathlib.Path(r'C:\VideoFactoryRender\qa-sprint6-5c'); o.mkdir(parents=True, exist_ok=True); shutil.copy(c.textures_dir() / (s['key'] + '.png'), o / 'proof_texture.png')"
```

## Limpeza

`python scripts/clean_generated_assets.py --dry-run` lista; sem `--dry-run` apaga rascunhos e órfãos. Com `--max-mb 300`
apaga só os rascunhos mais antigos até caber. Para preservar um arquivo, troque `status` para `approved` no `.json` dele.
