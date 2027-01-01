# Backlog Técnico — Fábrica de Vídeos Multi-Canal (Video Factory)

## Roadmap "Logic Gate + Asset Gap Resolver" — Sprints 1–7

### Ajustes aprovados ao plano

1. **CC BY 4.0 automático (Sprint 3):** todo uso de modelo Polyfork gera `credits.txt` + bloco de atribuição no metadata do job.
2. **Resolução sensível ao estilo (Sprints 3–6):** estilos blocados (`minecraft`, `lego`, `roblox`) priorizam receita nativa / blueprint sobre GLB orgânico do Polyfork; estilos suaves/retrô (`ps1`, `ps2`) priorizam Polyfork antes de blueprint.
3. **Status `blocked` sem tocar em `core/database.py`:** `gate_report.json` na pasta do job, motivo claro e opção manual "renderizar mesmo assim", sem quebrar o polling do painel (`video_factory.js`).
4. **Fonte única de movimento rápida:** exportar frames de `timeline.ts` via runner Node/esbuild leve (< 1 s), nunca o bundle completo do Remotion.
5. **Rollout seguro:** C1/C2 continuam como aviso explícito até fechar a Sprint 5; benchmark automatizado de `<= 350 ms/frame` antes da Sprint 4.

### Sprints

Cada sprint termina com a suíte verde e uma folha de contato de um render.

| Sprint | Entrega | Onde | Estado |
|---|---|---|---|
| 1. Estancar | T1–T4 e bloqueio real do job | `logic_gate.py`, `script_planner.py`, `pipeline.py` | Implementada |
| 2. Consertar o palco | V3, V4, S1, S2, alias `notebook` e fonte única de movimento | `stage_telemetry.py`, `grounding.py`, `camera.ts`, `transition.ts`, `action_sfx.py` | Implementada |
| 3. Props | manifesto, tradução, sockets, V1, filtro Polyfork, créditos, benchmark | `semantic_manifest.py`, `stage_contract.py`, `asset_resolver.py`, `logic_gate.py`, rigs | Implementada |
| 4. Personagens | espécie por dados, traços, idade, figurino, C3 | `species.json`, `logic_gate.py`, rigs 3D, `Puppet2D` | Implementada |
| 4.5. Quadrúpedes | plano `quadruped` em 3D e 2D, porte por espécie, boca como encaixe, câmera na altura do bicho | `stage/quadruped.ts`, `skeleton3d.ts`, `Creature3D.tsx`, `Creature2D.tsx` | Implementada |
| 5. Cenários | casca + âncoras por dados (3D e 2D), C1/C2 de cenário, consertos de quadrúpede | `places.json`, `places.py`, `stage/places.ts`, `Places3D.tsx`, `Places2D.tsx` | Implementada |
| 6. Geração e cache | blueprint, registro, cenário e espécie sob demanda, sons, enquadramento da ação | `blueprint.py`, `asset_registry.py`, `on_demand.py`, `stage/span.ts`, `BlueprintMesh3D.tsx`, `BlueprintProp2D.tsx` | Implementada |
| 7. Opcional | ave, imagem local, visão | — | Pendente |

### Costura do pipeline (Sprint 6.5A)

Correção dos 8 defeitos do teste de fogo em `4e1c02e`; regressões integradas em `tests/test_video_factory_fire_test_regressions.py`.

- Prop desconhecido não é descartado no contrato: tradução PT→EN (léxico, depois LLM com cache) e só então o resolver.
- Objeto nunca vira ator (`entities.py`): sai da bíblia e do elenco; sem ninguém na cena, o plano é do objeto (ator `hidden`).
- Bicho fora de `species.json` nunca vira `human`: ficha sob demanda para plano montável, bloqueio C1 para o resto. Ofício separado da espécie.
- `places.MOUNTED_BIOMES` é a fonte de verdade dos biomas; lugar não montado ou com modificador ("caverna de gelo") é gerado, e sem `set_3d` bloqueia.
- Contraste parede/acabamento abaixo de 1,4 é reparado em código.
- Gênero, idade e ofício do tema ficam travados no protagonista; contradição bloqueia em C3.
- Leituras e vereditos do LLM (inclusive vazios e recusas) ficam em `assets/generated/`: a repetição não chama o LLM. Para tentar de novo, apagar o arquivo.
- Mantido: `lanterna` continua `flashlight` (`lampião`/`candeeiro` são `lantern`).
- Lugar afirmado pelo tema com "dentro de um(a)" vale para as cenas que não dizem outro, e bloqueia em C1 se não montar.
- Resposta do modelo local: comentários `//` no JSON são removidos; tom fora da faixa e piso sem contraste são reparados (parede e piso iguais seguem recusados).
- Móvel que a fala manda examinar (baú, porta) recebe o gesto em vez de bloquear como "mãos vazias".

### Geração e cache (Sprint 6)

- **Registro** (`asset_registry.py`, `public/assets/generated/`, fora do git): `prop_blueprint`, `place`, `species` e
  `sfx`, cada entrada com chave de conceito, camada, versão, hash, licença e status `draft`|`approved`. Conceito já
  gerado não chama o LLM de novo. `VF_ON_DEMAND_LLM=0` usa só o que está no registro.
- **Blueprint:** 1 a 24 primitivas (`box`, `cylinder`, `sphere`, `cone`, `capsule`, `torus`), teto de triângulos, cores
  hex, classe de tamanho, socket, `grip_point` e conectividade. Inválido tem até 2 regenerações focadas e depois cai no
  ícone sem moldura (ou C1). Ordem: blocados `cache → nativo → blueprint → ícone extrudado`; `ps1`/`ps2`
  `cache → nativo → Polyfork (credits CC BY 4.0) → blueprint → ícone`; 2D `cache → nativo → BlueprintProp2D → ícone`.
  Receita nativa que não é de mão (cadeira etc.) em `ps1`/`ps2` continua tentando o Polyfork antes, como na Sprint 5.
- **Cenário e espécie sob demanda** (`on_demand.py`, Ollama): lugar em esquema fechado (casca, luz, paleta com
  contraste mínimo, 3 a 6 âncoras, pelo menos 2 montáveis), também por descrição indireta; espécie só em `animal_biped`,
  `quadruped` e `robot_biped`, com valores das listas fechadas. `bird` e `tentacled` seguem bloqueados em C1.
- **Sons (S3):** biblioteca local → receita sintetizada em `generated/sfx/*.wav` → silêncio com `missing_sfx` no
  `gate_report.json`.
- **Enquadramento:** `closeup`/`zoom_punch` enquadram rosto, mão e objeto da ação; espaçamento mínimo para o braço não
  cruzar o vizinho; âncoras ficam no close 2D; braços voxel em repouso mais junto do tronco; preenchimento frontal em
  `dim_industrial`.
- **Limites:** a qualidade do que é gerado depende do modelo local. Na prova, o panda saiu sem as olheiras
  (`pattern` `none`), o guaxinim marrom e os itens de parede como formas brancas simples; o número de chamadas da 1ª
  execução varia com as recusas do validador. Entrada `draft` ainda não passa por revisão antes de ir para o vídeo.
- **Prova:** `C:\VideoFactoryRender\qa-sprint6\closeup_framing_fix.jpg` e `ondemand_style_grid.jpg` (15 chamadas ao
  LLM na 1ª execução, 0 na 2ª). Benchmark (laboratório / submarino / observatório gerado, ms/quadro): ps2 69/75/69,
  ps1 68/74/69, minecraft 144/149/139.

### Cenários (Sprint 5)

- **Lugar é dado** (`places.json`): casca (`room`, `hull_tunnel`, `hall_podium`, `outdoor_terrain`, `water_deck`), paleta,
  luz e de 3 a 6 âncoras em posições nomeadas. Laboratório, submarino, tribunal, salão, biblioteca, escritório, sala de
  aula, cozinha, quarto, parque e cais. Lugar novo = uma linha; móvel novo = uma receita em `stage/places.ts`, que o 2D
  e o 3D desenham. O LLM só nomeia o lugar.
- **Resolver por estilo:** `ps1`/`ps2` tentam o Polyfork (com `credits.txt`) e caem na receita; blocados, 2D e peças de
  arquitetura usam a receita. Âncora no vão de uma porta desliza para o lado ou sai.
- **C1/C2 de cenário:** a trava monta o lugar pedido (`R`) e bloqueia (`B`) lugar que o estúdio não tem e cairia na sala
  com sofá, casca trocada ou menos de 2 âncoras. Sala e casa continuam o cômodo de sempre.
- **Quadrúpedes e props:** coleira sob o queixo, livro em perspectiva na boca e na mão, objeto sem bolinha branca, patas
  de fundo mais escuras, casco e perna reta (`feet`), pelagem por dados (`pattern`, vaca malhada), raposa mais alta e
  close 2D sem faixa no rodapé.
- **Limites:** os biomas antigos (farol, floresta, hospital...) não mudaram. Em 9:16 a âncora central fica em parte atrás
  do elenco (o corte de âncoras no close 2D saiu na Sprint 6). O nome do lugar é lexical: um lugar dito só por sinônimo não
  monta cenário.
- **Prova:** `C:\VideoFactoryRender\qa-sprint5\places_style_grid.jpg` e `quadruped_2d_fixes.jpg`. Benchmark
  (laboratório / submarino, ms/quadro): ps2 101/99, ps1 86/87, minecraft 168/174.

### Personagens (Sprint 4)

- **Ficha** (`species`, `body_plan`, `parts`, `age`, `traits`, `wardrobe`): `core/video_factory/species.py` lê a fala e
  o elenco; `species.json` é a tabela. Espécie bípede nova = uma linha de dados (partes + cores), sem código nos rigs.
- **Rigs:** `rigs/Creature3D.tsx` (cabeça, cauda, jaleco, avental, bengala sobre o mesmo esqueleto) e
  `stage2d/Creature2D.tsx`. No `stick_figure`, animal e robô usam o boneco chapado, para a cor do pelo aparecer.
  Personagem com ficha de bicho ou de jaleco não usa o `.glb` de corpo inteiro.
- **Sem rig** (`bird`, `tentacled`, `other`): o boneco sai como marcador `?`. C1 bloqueia quando o bicho
  é personagem; citado de passagem só avisa.
- **C2:** traço e figurino da fala agora são escritos na ficha (`R`). **C3:** `Dr.`/`Dra.` contra o gênero do elenco.
- **Limites:** C1/C2 de cenário entraram na Sprint 5.
- **Prova:** `C:\VideoFactoryRender\qa-sprint4\species_style_grid.jpg`. Benchmark com macaco, cientista e raposa:
  ps2 77, ps1 69, minecraft 176 ms/quadro.

### Quadrúpedes (Sprint 4.5)

- **Espécies:** gato, coelho, cachorro, lobo, raposa, capivara, cavalo, vaca, leão, elefante e rato. Macaco e urso
  seguem bípedes. Gato e companhia só ficam em pé com o traço `anthropomorphic` ("antropomórfico", "em duas patas").
- **Porte** (`size_class`, % de um adulto): `tiny` 22, `small` 38, `medium` 58, `large` 105, `huge` 155. Tabela
  espelhada em `species.py` e `stage/quadruped.ts` (há teste de sincronia).
- **Movimento:** marcha diagonal com pata ancorada, no passo do `timeline.ts`. O esqueleto de `skeleton3d.ts` serve aos
  dois palcos. Objeto "na mão" vai na boca.
- **Enquadramento:** `closeup`, `zoom_punch`, plano por trás e a auditoria em Python miram a cabeça do bicho. Com bicho
  `large`/`huge` o elenco inteiro encolhe junto (até 75%) para caber lado a lado.
- **Limites:** `over_the_shoulder` com um bicho baixo de costas vira plano simples. Roupa em quadrúpede é só uma capa
  no tronco. Vários bichos grandes num quadro 9:16 se sobrepõem. Abrir porta com quadrúpede não tem prova visual.
  `sit` só chega pelo palco derivado (`character_pose`), não por ação de roteiro.
- **Prova:** `C:\VideoFactoryRender\qa-sprint4-5\quadruped_style_grid.jpg`. Benchmark com macaco, cientista, raposa e
  gato: ps2 91, ps1 90, minecraft 192 ms/quadro.

### Props (Sprint 3)

- **Manifesto** (`semantic_manifest.py`): elenco, lugar, objetos e sons por cena; item sem `evidence` literal é
  descartado. O léxico PT-BR roda sempre e cobre o que o LLM esquecer. `caderno` é `lab_notebook`, nunca `laptop`.
- **Resolver por estilo:** blocados (`minecraft`, `roblox`, `brick_toy`): receita → ícone → `.glb` (`last_resort`);
  suaves/retrô: receita → Polyfork → ícone (`lab_notebook` só tem caixas, então o modelo vale mais); 2D: desenho → SVG.
  Móveis que já usavam modelo continuam usando. Registro em `public/assets/generated/registry.json` (fora do git).
- **CC BY 4.0:** `credits.txt` na pasta do job e `credits` no metadata. O catálogo não traz autor por modelo: o
  crédito sai em nome do Polyfork.
- **V1:** `pega/segura/toca/examina/anota/escreve` e `inspect_prop` exigem objeto na mão ou na mesa (`R`; `B` se as
  mãos ficarem vazias). Expressões feitas e pedido ao espectador não contam.
- **C1/C2 (personagem):** C1 = bicho na fala e gente no palco; C2 = roupa ou traço que o boneco ainda não garante.
  Aviso em `warnings`, salvo plano corporal sem rig, que bloqueia.
- **Benchmark:** `python scripts/benchmark_swangle.py` (teto 350 ms/quadro; medido: ps2 68, ps1 68, minecraft 163).
- A extração por LLM acrescenta uma chamada por roteiro gerado.

### Palco (Sprint 2)

- **Fonte única de movimento:** `remotion_studio/scripts/export_stage_telemetry.mjs` roda `timeline.ts` e a câmera com
  `esbuild`, sem Remotion (~0,2 s). Sem Node, vale o cálculo aproximado em Python, com aviso no log.
- **V3:** `closeup` e `zoom_punch` sempre mais fechados; `detail_handle` sem porta vira `closeup`.
- **V4:** a cena seguinte abre na posição e direção desenhadas no fim da anterior; mesmo lugar é corte seco e o
  clarão entre lugares fica em no máximo 0,18.
- **S1/S2:** susto só com baque ou medo, nunca em pedido ao espectador; passos só enquanto alguém anda.
- Os reparos `R` entram no `gate_report.json`.
- A telemetria usa a geometria nominal do palco (sem medir a fonte da manchete): posições podem diferir em poucos pixels.

### Trava de lógica (Sprint 1)

| Regra | Invariante | Ação |
|---|---|---|
| T1 | abreviação ou inicial não encerra frase; fala cortada em `Dr.` é reprovada | `R` no corte de frases; `G → B` na fala já cortada |
| T2 | nenhuma cena vazia ou abaixo de 70% do mínimo de palavras | `G → B` |
| T3 | o clímax ou desfecho afirma algo sobre o sujeito do título com ao menos um fato do blueprint | `G → B` |
| T4 | manchete nunca é rótulo interno de estrutura | `R` |

`R` repara, `G` refaz só a cena (no máximo 2 vezes), `B` bloqueia com `status=blocked` e `gate_report.json`.
A checagem é lexical (radicais de palavras): um desfecho que responde só com sinônimos é bloqueado, e o
caminho é editar a fala ou usar "Renderizar mesmo assim", que vale apenas para o texto aprovado.

Documento de acompanhamento da branch `feat/video-factory-multicanal`.
Para o backlog geral do Growth Engine (Cortes, Autópsia, Radar, OAuth), consulte [BACKLOG.md](../BACKLOG.md).

---

## Concluído (entregue na branch `feat/video-factory-multicanal`)

- [x] **Fases 1 a 4 — Base Multi-Canal, Áudio, Remotion & SFX (`542f34a` → `aa32634`):**
  - Backend multi-canal (`vf_channels`, `vf_video_jobs`, `vf_quota_usage`, `vf_schedules`) em SQLite WAL e SPA HTML/JS/CSS puro.
  - Biblioteca de B-Rolls/BGM por canal, mixagem broadcast `-14 LUFS`, geração de thumbnail e agendador multi-canal (`scheduler.py`).
  - Organizador inteligente de SFX com IA (`sfx_organizer.py`, pasta `I:\Sound-FX-Videos`) e 6 presets visuais com shaders GLSL (`ThreePostShaderPass.tsx` / `ScreenShaderOverlay.tsx`).
- [x] **Fase 5 — Hub Multi-Redes, 6 Templates & Voz Clonada Local (`e14f45e`, `a6c85d1`, `f2c2980`, `3a71b11`):**
  - Suporte a `YouTube`, `Instagram Reels`, `Facebook`, `TikTok` e `Kwai` (pacote pronto + webhook HMAC opcional).
  - Formatos Longo (`16:9`) e Curto (`9:16`), capa via Remotion (`ThumbnailStill.tsx`), 6 templates visuais e 10 presets/shaders.
  - Clonagem de voz local **VoxCPM2** (`48 kHz` HTTP/CLI na RX 9060 XT via ROCm/HIP no `.venv-tts`), Biblioteca Global de Vozes e controle Ligar/Desligar/Reiniciar na Web UI e no `GrowthEnginePainel.exe`.
  - Auto-detecção de modelos Ollama (`llm_resolver.py`) e correção de `<select>` no dark mode.
- [x] **Fase 6 — Confiabilidade, Anti-Alucinação & Checkpoints (`28a8392`, `5a096dc`):**
  - Guarda anti-alucinação/anti-loop de roteiros e áudios (`script_guard.py`).
  - Checkpoints atômicos granulares por etapa e por cena (`checkpoints.py`), editor de cenas na UI, pausa para revisão de roteiro e retry parcial de redes.
  - Retomada automática pós-erro (`retomando_auto` com backoff `15s/45s/90s`) e recuperação pós-crash no boot/watchdog.
- [x] **Áudio Broadcast 2-Pass & Motor 3D Híbrido (`b9224cc`, `81086ce`, `54afa0f`, `553d805`):**
  - Pipeline intermediário WAV `48 kHz` lossless (`tts_engine.py`) com `lead-in` de `220 ms`, nivelamento por cena em `-16 LUFS` e master 2-pass `-14 LUFS`.
  - Integração **Blender 5.3.1 (`BLENDER_EEVEE`)** + biblioteca externa `I:\modelos3d` (`30` modelos CC0, `5` HDRIs, `8` texturas PBR, `2` personagens procedurais).
  - Rigs animados `.fbx`/`.glb` (detecção automática de `Armature`/`Action`/NLA e Slotted Actions no Blender 5.3), sprites isométricos **4/8 direções**, montador automático de spritesheet/tileset `128×256` (`NEAREST` + `atlas.json` + `contact_sheet.png`) com UI no Estúdio, cache Blender por cena (`scene_NN.meta.json`) e lock global de GPU (`BELOW_NORMAL_PRIORITY_CLASS`).
- [x] **Leitor PZPK v1 & Diorama 2.5D Autêntico (`b1bbf36`):**
  - Parser somente leitura `pz_pack_reader.py` (`Tiles2x.floor.pack`, `Tiles2x.pack`, `Overlays2x.pack` — `39.248` tiles indexados em `I:\PZ-Assets-Blender\pz_index.json`).
  - Extração seletiva sob demanda em `128×256` RGBA com cache em disco e renderizador `blender_studio/render_diorama.py` (`BLENDER_EEVEE`, `Closest`, Painter's Algorithm 3D, chuva sutil).
- [x] **Polimento Visual PZ & Motor Espacial Offline (`7da3ae3`):**
  - Remoção das barras 3D do meio da rua (gráficos ficam exclusivamente no card HUD 2D limpo) e escolha automática de cena de ação para a capa.
  - Novo componente compartilhado `PzMoodles.tsx`: capa `ThumbnailStill` com **título no topo** (`0% → 42%`) e **moodles circulares grandes dos dois lados**; moodles ampliados (`90–98px`) no vídeo na lateral direita respeitando a safe zone `y = 480px..960px`.
  - Animação contínua global sem teleporte entre cenas, repulsão de obstáculos (carro/caixas) e interpolação suave de câmera/HUD/telemetria.
  - `diorama_layout.py` consumindo metadados reais de `newtiledefinitions.tiles.txt` em streaming (`11.792` definições): validação estrita multi-tile (ex.: sofá 2×1 completo), regras de `WallObject` (`Corner`, `attachedN`, `attachedW` com `depth_bias=0.04`), grade anti-colisão e temas locais offline.
- [x] **Auditoria & Hardening de Segurança (`a821add`):**
  - Verificação de segredos e histórico Git: zero credenciais reais commitadas (apenas mocks em `tests/test_video_factory_phase5.py`).
  - `.gitignore` endurecido (`client_secret*.json`, `social_accounts.json`, `instagram_config.json`, `*.pack`, `pz_index.json`, `tiles_cache/`).
  - Proteções SSRF (`http`/`https`) e redação de `access_token` em erros (`social_publishers.py`, `voice_cloner.py`, `script_generator.py`, `dna_extractor.py`).
  - Endurecimento anti-path-traversal em `sfx/audio` (removido query param `sfx_dir`), `resolve_safe_sfx_audio_path` (bloqueio de `:`) e `media/<job_id>/*` (`Path.resolve().is_relative_to`).
  - CSRF por igualdade exata de `Origin`/`Referer` em `POST` e `DELETE` + headers `X-Content-Type-Options: nosniff` / `Referrer-Policy: same-origin` no `web_server.py`; limite de payload (`2 MB` → `413`) + `Origin` + `nosniff` no `voxcpm2_server.py`.
  - Helper `isSafeHref()` no `frontend/video_factory.js` e suíte de regressão `tests/test_video_factory_security.py`.
  - *Nota de dependências (`npm audit --omit=dev` em `remotion_studio/`):* vulnerabilidade transitiva reportada em `extract-zip` (usado pelo `@remotion/renderer`); não foi aplicado `--force` para não quebrar a versão validada do Remotion — acompanhar atualização estável da série `@remotion/*`.
- [x] **Mixamo `In Place` & Arquitetura Diretor de Cena (`6600236` → `5647e41`):**
  - Retargeting Mixamo `.fbx` com trava `In Place` e prioridade `mixamo/ > outros > procedural/`.
  - `SceneKit` com 6 sub-layouts (2D e 3D, `9:16` e `16:9`), safe zones, diorama 2.5D dinâmico por cena, moodles contextuais e regeneração de vídeo (`visual_only` / `audio_and_visual` / `full`) reaproveitando roteiro/voz.
- [x] **Estilo `pz_cutscene`, Rig Nativo `Bip01`, Elenco PZ & DNA de Forma (`8fa9d77` → `62e0eb4`):**
  - Compositor de skins reais (`pz_skin_compositor.py`), rig nativo `Bip01` (`MaleBody.x`/`FemaleBody.x`, `anims_X`, roupas 3D skinned) e shader estilizado Knox Country.
  - Criador de Personagens ("Elenco PZ") com viewport 3D interativo Three.js + simulador de animações e fallback automático Foto EEVEE.
  - `dna_guard.py` separando estritamente **forma** (estilo, câmera, ritmo, cor) de conteúdo e restauração do upload de vídeos de referência na aba Canais & DNA.
- [x] **16 Ambientes, Sons Oficiais PZ, Dossiê Vivo & Assets Reais do Jogo (`11f77e5` → `458d8a2`):**
  - `VideoDirectorBible` com continuidade de cenários/elenco, sombra HD-2D ancorada, fogo `Fire_01_*` e 16 ambientes PZ com roteiro técnico (`scene["director"]`).
  - Extrator de efeitos sonoros oficiais FMOD/FSB5 (`pz_sound_catalog.py`), Dossiê Vivo (`AnimSets` + Wiki) + coreografia multi-beat + slot plug-and-play para props `.glb` (TRELLIS.2).
  - Prefabs reais de casas/ambientes via `.lotheader`/`.lotpack`/`.tbx` (`pz_map_prefabs.py`) e catálogo oficial de outfits, zonas de zumbis e profissões XML/Lua (`pz_outfit_catalog.py`).
- [x] **Motor de Física Espacial & Temporal — Sprints 1, 2 e 2.5 (`2ac4441`, `806bb23`, `1566cbd`):**
  - Regiões contínuas de chunks (`world_regions`), `NavGrid` BFS com arestas/bloqueios (`blocked_cells`), `iso_math.py` calibrado empiricamente (`Bip01` `0.0°` horizontal) e escala proporcional à porta (`76%`).
  - Cutaway real de paredes/cascas frontais e cercas no cone da câmera, auto-posicionamento de prop focal ausente (ex.: `microwave` em balcão livre), persistência absoluta de fogo (`hazard_origin_by_region`) e confinamento de locomoção interior ao cômodo foco.
  - Catálogo de animações sanitizado (`pz_anim_catalog.py` v1.3: `Bob_IdleExt*` para `look_around`, `Zombie_Idle.X` em pé, banindo `Bob_LookLeft/Right`, `Zombie_IdleAgainstWall` e `Zombie_WalkStumble`).
  - Ações `one_shot` sem repetição (`HOLD_FORWARD`) + troca dinâmica de janela aberta real (`fixtures_windows_* +2/+6`), anti-esteira com transição automática para `idle` no fim do caminho, prevenção de colisão protagonista↔zumbis (`protagonist_corridor`), otimização EEVEE para `process` (`taa_render_samples=8`, `use_raytracing=False`, timeout dinâmico) e gates pré/pós-render temporais (`scene_gates.py`, `386 passed`).

- [x] **Estilos universais e palco animado (`a429920` → `26a23b2`):**
  - StyleRegistry com 6 famílias e 7 pilotos, contrato `stage` único, motores Stage2D e Stage3D (ps1, ps2, minecraft, roblox, sims, stylized_3d), modelo anatômico, B-roll, cenários Packsmith, diretor de câmera e Auto-QA de layout.
- [x] **Narrativa, elenco e retenção (`3d17ab3` → `c22db75`):**
  - Elenco persistente e fixo por história, ações com objetos, planner de retenção em 8 etapas, perfis de duração, anti-spoiler e ritmo proporcional à fala.
- [x] **Auto-QA de fábrica e coerência fala/imagem (`f6a8582` → `da2eec3`):**
  - Correções de legenda, painel, roteiro e render travado; a imagem segue a fala em aulas e histórias.
- [x] **Assets sob demanda, bloco 1 (`9203c9c`):**
  - Ícones animados por frame, `comment_card` com texto, `studio_paper` limpo, contrato `stage.backdrop` e servidor local de assets com Range 206.
- [x] **Cenários sob demanda, bloco 2 (`backdrop_generator.py`):**
  - Cascata Gemini → servidor de imagem local → desenho procedural, com cache em `remotion_studio/public/assets/worlds_cache/`.
  - Detecção do lugar da história, `setting_backdrop` no blueprint e guarda contra imagem ausente antes do render.
  - Desde o sprint de cenários 3D, a imagem pintada vale só para os estilos 2D.
- [x] **Cenários e objetos 3D de verdade (`stage.set_3d`):**
  - Oito biomas em geometria (`stage3d/CustomSet3D.tsx`): costa com farol e facho em volume, floresta, mar com barcos, montanha, deserto, caverna, hospital e trem; céu, lua, estrelas, neblina e luz próprios, no desenho do estilo (blocos, low-poly com tremor de console ou liso).
  - Roteamento determinístico nos estilos `stage3d`: sem imagem pintada e sem chamada a gerador de imagem; cômodo em que a fala está dentro continua cômodo.
  - Peças `.glb` do acervo em `props_cache/` (com desenho por código quando não há rede) e objetos em volume: `key`, `control_panel`, `lantern`, `candle`, `diary`, `book`, `bottle`, `boat`, `knife`; o resto é o ícone extrudado (`IconMesh3D.tsx`), no chão e na mão.
- [x] **UX do Estúdio: Modelo de Vídeo e controles condicionais:**
  - Os 7 modelos agrupados em Estúdio Multi-Estilo, Project Zomboid e Clássicos 2D nos três formulários (Gerar Novo Vídeo, Canais & DNA e Gerar vídeo novamente), com rótulos padronizados e nomes curtos de modelos e estilos (Minecraft, LEGO, The Sims, PS1…).
  - Cada formulário mostra só os controles que têm efeito no modelo escolhido; em 16:9 o Perfil de Duração fica travado em Longo.
  - Escolher o canal aplica formato e modelo padrão; o envio deixa de reescrever `realistic` para `pz_cutscene` (o pipeline ainda promove quando a cena tem diretor).

- [x] **Portas funcionais (2D + 3D), câmeras de 3ª pessoa/detalhe e Foley sincronizado:**
  - Atrás da porta aberta aparece o cômodo da cena seguinte (luz no chão e um objeto-âncora); o gesto é alcançar → girar a alavanca → abrir.
  - Planos `third_person` e `detail_handle`; a câmera passa para o outro ombro quando a folha anda, para não tapar o vão.
  - Som preso à ação (passos por superfície, maçaneta, rangido, telefone, objetos, ambiência), com síntese offline em WAV quando não há arquivo local.
  - Limites: cômodo e maçaneta só em porta de parede; o tempo dos passos é aproximado (o da porta é exato); no minecraft o close da maçaneta custa ~424 ms/frame em swangle (plano aberto ~330).

- [x] **Entrada pela porta (2D + 3D) e paridade de arquitetura no 2D:**
  - `open_door` ganhou a 4ª fase `step_through`: em porta com `portal`, o ator entra no cômodo (2 passos com o piso do outro lado); susto ou recuo logo depois mantém o ator fora.
  - Perspectiva 2D num helper só (`stage/depth.ts`): soleira na linha dos pés, porta/ator em 1,24–1,30; móvel solto e mobília saem da frente do vão.
  - Cenários desenhados por bioma (`stage2d/Sets2D.tsx`): farol com mar, falésia, caminho e torre; cômodo com teto, parede, rodapé e piso; noite legível com contorno de luz no elenco.
  - Limites: entra só quem abre (o acompanhante para antes da soleira e pode aparecer cortado na borda no 3D); com outra ação do mesmo ator antes de 2,55 s não há travessia; porta sem `portal` segue como antes.

### Enriquecimento visual determinístico (Sprint 6.5B)

Regressões em `tests/test_video_factory_sprint65b.py`.

- Cache versionado por gerador (`pedido + GENERATOR_VERSION + modelo`): `approved` nunca é refeito; rascunho e recusa antigos são refeitos (falhando, fica o anterior).
- Blueprint: esquema do LLM com até 8 peças (validador segue em 24), peça solta encostada e monocromia consertada em código; recuo sem esquema (HTTP 400/422) fica no log.
- `blueprint.CURATED`: relógio de bolso, baú, cadeado e flor têm desenho do estúdio (o modelo local os fazia irreconhecíveis).
- Espécies: `tail_shape`, `face_markings`, `limb_color`, `ear_color`; castor, panda e guaxinim na tabela; regra de 5 níveis entre bípede e quadrúpede; bípede respeita o porte.
- Palco: objeto principal fora de trás do ator e com tamanho mínimo; antenas e orelhas contam para a manchete; `zoom_punch` nunca abre; close de objeto considera a cabeça inclinada; braço de bloco em repouso abre 7°.
- Parede: miolo (`surface_detail`) decidido em código; peça sai da faixa atrás das cabeças sem ser descartada; lugar escuro não aceita parede clara; `caverna_de_gelo` e `estacao_espacial` na tabela.

Pendências conhecidas:

- [ ] Em alguns closes de objeto sobra uma ponta de orelha do ator na borda.
- [ ] Blueprints do modelo local para outros objetos ainda podem sair pouco reconhecíveis: ampliar `CURATED` ou aprovar à mão os que saírem bons.

### Hotfix 6.5B — fechamento visual das pranchas

Regressões em `tests/test_video_factory_sprint65b_fix.py`.

- Roteiro antigo: a trava refaz cabelo e figurino de quem o tema descreve quando contradizem gênero, idade ou ofício (`entities.recohere`); a ficha do canal (`cast_profile`) nunca é tocada. Roteiro salvo sem `tema` recebe o do job antes da trava.
- Manchete: o topo da cabeça conta orelhas, antenas, cabelo e chapéu, a inclinação da lente e, no 3D, a perspectiva de quem está à frente do assunto; peça de fundo que cruzaria o título sai do plano inteiro (`stage/headline.ts`). `pipe` e `column` são arquitetura e ficam.
- Castor no 3D: dentes presos à linha da boca. Coque do cabelo em blocos visível de frente.
- Lugar: noite, observatório e espaço trocam paisagem e vidraça de dia por céu estrelado; o apoio dos objetos é console metálico, bloco de gelo ou de pedra conforme o lugar.

---

### Texturas e sprites pelo ComfyUI (Sprint 6.5C)

Regressões em `tests/test_video_factory_comfy_assets.py`. Instalação em `docs/COMFYUI_AMD_SETUP.md`.

- `comfy_assets.py` (desligado por padrão, `VF_COMFY_ASSETS=1`): textura nas peças com `surface_detail` e sprite recortado em prop 2D sem desenho próprio; chave pelo pedido, segunda execução sem chamadas.
- VRAM: Ollama `keep_alive: 0`, lote, `POST /free`; o Wan também chama `/free` depois de gerar.
- `components/textureLoader.ts`: sem o arquivo, vale o desenho por código.
- `scripts/clean_generated_assets.py`: limpa rascunhos e órfãos, preserva `approved`.

Pendências:

- [ ] Prova ao vivo: nenhuma imagem real foi gerada (ComfyUI não instalado; o caminho AMD oficial pede Windows 11). Fluxos e prompts só foram testados com servidor simulado.
- [ ] Objeto na mão (`prop_in_hand`) ainda não usa sprite.

---

## Próximos Sprints (priorizados)

- [ ] **Cenários — ajustes:** suporte nativo a workflow do ComfyUI (hoje só API compatível com OpenAI ou Automatic1111) e opção no painel para repintar um cenário em cache.

- [ ] **P1 — Refino de telemetria pós-render & câmera urbana:**
  - Medir `foot_z` relativo a `holder.location.z` no `anchor_meta.json` (eliminando falso-positivo de variação vertical em deslocamento isométrico), ajustar `erro_px` de passada no frame 1 de `Bob_RunBat.X` e refinar enquadramento de ruas largas (`city_street`).
- [ ] **P2 — Banco Multi-Estilo de Voz Clonada (VoxCPM2):**
  - Múltiplas gravações de referência por canal (`neutro`, `tenso`, `dinamico`, `explicativo`) com escolha automática pelo formato, preset visual e `voice_mood` por cena.
- [ ] **P3 — Revisão Final & Merge para `main`:**
  - Smoke test completo de 1 Short `9:16` e 1 Vídeo Longo `16:9` reais com Ollama + VoxCPM2 + Blender/Remotion e merge seguro da branch `feat/video-factory-multicanal`.
