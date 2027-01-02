# Blender 5.3 ao vivo

Há dois caminhos independentes:

| Caminho | Onde se trabalha | Precisa de ComfyUI |
|---|---|---|
| Aba **3D Real & Híbrido** em `/pixar-studio` | navegador; o Blender roda em segundo plano | só no botão Híbrido |
| Add-on **ComfyUI-Blender** | barra lateral do Blender | sim |

> `blender_addon_live.json` foi montado a partir do código-fonte do add-on (v4.5.1). **Ainda não foi executado**:
> não há ComfyUI instalado nesta máquina.

## 1. `alexisrolland/ComfyUI-Blender` (v4+, Blender 5.0+)

1. No ComfyUI (atualizado): `cd C:\AI\ComfyUI\custom_nodes; git clone https://github.com/alexisrolland/ComfyUI-Blender.git`
   ou instale pelo ComfyUI-Manager. Reinicie o ComfyUI.
2. Baixe o `comfyui_blender_*.zip` da última release.
3. Blender 5.3: `Edit > Preferences > Add-ons > Install from Disk`, escolha o zip e ative.
4. Nas preferências do add-on, informe o servidor: `http://127.0.0.1:8188`.
5. Na 3D View: tecla `N` > aba `ComfyUI` > `Import Workflow` > `workflows\comfyui\blender_addon_live.json`.
6. Em **Beauty** e **Depth**, escolha `beauty.png` e `depth.png` da pasta do último render
   (`<raiz>\renders3d\<persona>\<data>\`). Troque checkpoint e ControlNet pelos que você tiver
   (o nome do ControlNet é o do nó `ControlNetLoader`, edite no JSON).

## 2. `AIGODLIKE/ComfyUI-BlenderAI-node`

Transforma os nós do ComfyUI em nós do Blender. O README recomenda **Blender 3.5, 3.6.x ou 4.0** e não fala
de 5.x: trate como **provavelmente incompatível com o 5.3**. Se quiser testar: clone com `--recursive` em
`%APPDATA%\Blender Foundation\Blender\5.3\scripts\addons` (ou instale o zip) e aponte a pasta do ComfyUI
(a que contém `main.py`). Não instale como "extension".

## 3. Importar os seus personagens

Coloque o arquivo final em `local_modules\pixar_studio\assets\3d\characters\` (`.blend`, `.glb`, `.gltf`, `.fbx`).
O `.blend` é o formato recomendado. Os passos dos add-ons abaixo são o fluxo geral deles; **não foram testados
aqui** e a compatibilidade de cada um com o 5.3 precisa ser conferida no repositório do autor.

### Daz / Diffeomorphic (DAZ Importer)
1. No Daz Studio, salve a figura (`.duf`) já vestida e com os geografts encaixados.
2. Exporte o DBZ com o script do próprio Diffeomorphic.
3. No Blender, com o add-on ativo: **Easy Import DAZ**, marcando os morphs que quiser como shape keys.
4. Geografts: use o **Merge Geografts** ou mantenha como malhas separadas (o estúdio lê as duas formas).
5. Empacote as texturas (`File > External Data > Pack Resources`) e salve o `.blend` na pasta acima.

### Rigs MustardUI
1. Abra o `.blend` do modelo no Blender com o MustardUI instalado.
2. Deixe visível só o que deve ser renderizado (roupa e cabelo desligados ficam com `hide_render`).
3. Empacote as texturas e salve a cópia na pasta acima.

### Depois de copiar
Na aba 3D, escolha o modelo e clique em **Reescanear Morphs**. Na aba **Editor**, defina
`character_model` e uma `declared_age` adulta (o 3D exige 18 ou mais).

### Limites conhecidos
- **Drivers e scripts do `.blend`** ficam desligados por segurança. Se um rig depender de driver em Python,
  mude `blender.allow_autoexec` para `true`, só para arquivos em que você confia.
- **Propriedades registradas por add-on** (grupos do MustardUI, por exemplo) podem não aparecer no catálogo:
  só propriedades simples (número, booleano, texto) são listadas. Shape keys aparecem todas.
- **Morph controlado por driver**: ao aplicar um valor, o driver dele é silenciado na cópia usada no render.
- **Poses** (`config/poses/*.json`) usam nomes `upper_arm.L|upper_arm_fk.L`. Os eixos foram ajustados no
  manequim; um rig Rigify ou Daz pode precisar de outros ângulos.
- **Luz e SSS** só ajustam materiais cujo nome indica pele ou olho; o resto fica como o autor fez.
- O arquivo original nunca é alterado: a versão montada vai para `assets\3d\assembled\<persona>.blend`.

## 4. Passes

| Arquivo | Conteúdo |
|---|---|
| `beauty.png` | render Eevee sobre fundo neutro |
| `depth.png` | perto = branco, longe = escuro, fundo = preto (normalizado no personagem) |
| `normal.png` | espaço de câmera, R direita, G cima, B para a câmera |
| `silhouette_mask.png` | alpha do personagem |
