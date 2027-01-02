# Setup: Pixar Studio na RX 9060 XT (estado real desta máquina)

Windows 10 Pro 19045, RX 9060 XT 16 GB, ComfyUI portátil para AMD com ROCm 7.2.1.

## 1. Onde está cada coisa

| O quê | Caminho |
|---|---|
| ComfyUI portátil 0.50.0 (Python 3.12.10, `torch 2.9.1+rocm7.2.1`) | `C:\AI\ComfyUI_windows_portable_amd\` |
| Atalho de inicialização | `C:\AI\subir_comfyui_amd.bat` |
| Modelos | `I:\AI\models\` |
| Marcador do HD externo | `I:\AI\.estudio_hd` |
| Cache (`TEMP`, Hugging Face, Torch, pip, Ultralytics) | `I:\AI\cache\` |
| Entrada, saída e temporários do ComfyUI | `I:\AI\ComfyUI_input\`, `ComfyUI_output\`, `ComfyUI_temp\` |
| Personagens 3D | `I:\AI\assets_3d\` |
| Saídas e renders do estúdio | `I:\VideoFactoryRender\pixar-studio\` |

Não atualize o `torch` do `python_embeded`. Antes de instalar um custom node, faça `pip install --dry-run`
das dependências dele e recuse o que trocar `torch`, `torchvision` ou `torchaudio`.

## 2. Subir

1. **ComfyUI:** `C:\AI\subir_comfyui_amd.bat` (porta 8188). Sem o `I:`, ele não inicia.
2. **Estúdio:** `iniciar_growth_engine.bat`. O estúdio é servido pelo próprio Growth Engine em
   **`http://127.0.0.1:4174/pixar-studio/`**; não há outra porta nem outro processo.

O estúdio só é carregado no primeiro acesso à rota. Sem `vendor\`, a rota responde 503 com a instrução de
instalação e o resto do Growth Engine funciona normalmente.

`launch_studio.py` é opcional: sobe só o estúdio em `http://127.0.0.1:8190/`, para depuração.

### Dependências do estúdio

Na raiz do Growth Engine, com o `.venv` (Python 3.14). Nada é instalado no `.venv`:

```powershell
.\.venv\Scripts\python.exe -m pip install --no-deps --target local_modules\pixar_studio\vendor -r local_modules\pixar_studio\requirements-studio.txt
```

`vendor\` entra na frente do `sys.path` quando o estúdio carrega: o `opentelemetry` do `.venv` é antigo e
quebra o import do FastAPI.

## 3. `config\settings.local.json`

Fica fora do Git e sobrepõe o `settings.json` chave a chave. Nesta máquina:

```json
{
  "max_tier": "tier_0",
  "external_drive": "I:\\",
  "require_external": true,
  "external_marker": "I:\\AI\\.estudio_hd",
  "assets_3d_root": "I:\\AI\\assets_3d",
  "external_output_root": "I:\\VideoFactoryRender\\pixar-studio\\outputs",
  "local_output_root": "I:\\VideoFactoryRender\\pixar-studio\\outputs",
  "model_dirs": ["I:\\AI\\models", "I:\\AI\\models"],
  "detailer_backend": "facedetailer",
  "blender": {
    "external_root": "I:\\VideoFactoryRender\\pixar-studio",
    "local_root": "I:\\VideoFactoryRender\\pixar-studio"
  }
}
```

- `max_tier` limita o que o servidor aceita. A interface não o altera: edite este arquivo e reinicie o
  Growth Engine.
- `require_external`: sem o marcador no `I:`, nada é gravado (não há fallback para o `C:`).

## 4. Modelos

O ComfyUI lê o `I:\AI\models\` pelo `extra_model_paths.yaml`. O estúdio gera o arquivo em
`config\extra_model_paths.yaml`; copie-o para `C:\AI\ComfyUI_windows_portable_amd\ComfyUI\`.

| Instalado | Pasta |
|---|---|
| `DreamShaperXL_Turbo_V2-SFW.safetensors`, `v1-5-pruned-emaonly-fp16.safetensors` | `checkpoints\` |
| `sdxl_depth.safetensors` | `controlnet\` |
| `face_yolov8m.pt`, `hand_yolov8s.pt` | `ultralytics\bbox\` |
| BiRefNet | `background_removal\` |

Os demais nomes do `settings.json` (LoRAs, sliders, Wan 2.2, LTX) são exemplos: baixe pela aba Biblioteca
ou troque pelos seus.

## 5. Custom nodes (`ComfyUI\custom_nodes\`)

| Node | Commit | Para quê |
|---|---|---|
| `ComfyUI-Impact-Pack` | `6a3d0b4` | `FaceDetailer` (backend `facedetailer`) |
| `ComfyUI-Impact-Subpack` | `b4bf952` | detector Ultralytics |
| `ComfyUI-Blender` 4.5.1 | `80b3801` | workflows dirigidos pelo Blender |
| `ComfyUI-Manager` | do pacote portátil | gestão de nodes |

O `.bat` define `YOLO_OFFLINE=true` e `YOLO_AUTOINSTALL=false`, para o Ultralytics não baixar nem instalar nada.

## 6. Blender 5.3 e 3D

O estúdio acha o Blender 5.x em `Program Files` (ou use `blender.executable` / `PIXAR_BLENDER`).
Para o híbrido, os ControlNet vão em `models\controlnet\` (`hybrid.controlnet` no `settings.json`).

O add-on `comfyui_blender` registra no Blender 5.3.1, mas não foi instalado nas preferências. Para usá-lo,
compacte a pasta `comfyui_blender\` do custom node, instale por *Edit > Preferences > Add-ons > Install from
Disk* e veja `BLENDER_LIVE_BRIDGE.md`.

Manequim de prova (não é versionado):

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --factory-startup --python local_modules\pixar_studio\blender\create_test_mannequin.py
```

Ele é criado em `assets\3d\characters\`; nesta máquina está em `I:\AI\assets_3d\characters\`.

## 7. Tempos medidos

| Caso | A frio | Repetido |
|---|---|---|
| `sd15_teste` (512x512, 25 passos) | 10,9 s | 3,1 s |
| Render 3D do manequim | 6 a 10 s | 6 a 7 s |
| Híbrido sem detailer (só a geração) | 79 s | 18 s |
| Híbrido com `FaceDetailer` (só a geração) | 96 s | 46 s |

## 8. Travas fixas

Termo de menoridade nunca combina com tier acima de `tier_0` nem com termo sexual. Acima de `tier_0`, a
persona precisa de `declared_age >= 18` e a referência de rosto precisa ter sido gerada pelo estúdio.
A detecção é por palavras: não substitui a sua revisão.

## 9. Bancos, wildcards e tags

| O quê | Pasta (fora do Git) |
|---|---|
| Wildcards `.yaml` / `.txt` e packs JSON | `config\external_banks\tier_0\` … `tier_3\` |
| CSVs `tag,category,count,aliases` | `config\external_banks\tags\` |
| Personas próprias | `config\personas\` (só as três de exemplo são versionadas) |

Pacote externo sem tier declarado só aparece em `tier_3` (o diagnóstico lista quais). Mapeamento em
`config\tier_map.json`.

## 10. Git e backup

O módulo é versionado no repositório do Growth Engine, só com código e conteúdo SFW. O histórico do antigo
repositório próprio está em `I:\AI\backup\fase5\` (bundle e diretório `.git`).
