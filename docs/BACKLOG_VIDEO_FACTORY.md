# Backlog Técnico — Fábrica de Vídeos Multi-Canal (Video Factory)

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
- [x] **Auditoria & Hardening de Segurança (Etapa atual):**
  - Verificação de segredos e histórico Git: zero credenciais reais commitadas (apenas mocks em `tests/test_video_factory_phase5.py`).
  - `.gitignore` endurecido (`client_secret*.json`, `social_accounts.json`, `instagram_config.json`, `*.pack`, `pz_index.json`, `tiles_cache/`).
  - Proteções SSRF (`http`/`https`) e redação de `access_token` em erros (`social_publishers.py`, `voice_cloner.py`, `script_generator.py`, `dna_extractor.py`).
  - Endurecimento anti-path-traversal em `sfx/audio` (removido query param `sfx_dir`), `resolve_safe_sfx_audio_path` (bloqueio de `:`) e `media/<job_id>/*` (`Path.resolve().is_relative_to`).
  - CSRF por igualdade exata de `Origin`/`Referer` em `POST` e `DELETE` + headers `X-Content-Type-Options: nosniff` / `Referrer-Policy: same-origin` no `web_server.py`; limite de payload (`2 MB` → `413`) + `Origin` + `nosniff` no `voxcpm2_server.py`.
  - Helper `isSafeHref()` no `frontend/video_factory.js` e suíte de regressão `tests/test_video_factory_security.py`.
  - *Nota de dependências (`npm audit --omit=dev` em `remotion_studio/`):* vulnerabilidade transitiva reportada em `extract-zip` (usado pelo `@remotion/renderer`); não foi aplicado `--force` para não quebrar a versão validada do Remotion — acompanhar atualização estável da série `@remotion/*`.

---

## Próximos Sprints (priorizados)

- [ ] **P1 — Integração Completa Mixamo:**
  - Catálogo automático de animações `.fbx`, prioridade `mixamo/ > outros > procedural/`, retargeting de `Action` em personagem base e trava automática `In Place` (root motion).
- [ ] **P2 — Auditoria & Elevação de Detalhismo dos 6 Templates (2D e 3D, Longo 16:9 e Curto 9:16):**
  - Ampliar variedade de sub-layouts para vídeos longos, transições orgânicas, profundidade visual, safe zones e sincronismo áudio-visual em todos os templates.
  - Refinamento menor no Diorama `safehouse_living`: deslocar geladeira de `(3,0)` para `(1,0)` (liberando totalmente a prateleira Norte em `(2,0)`) e afastar o arbusto `(4,1)` para `(5,1)`.
- [ ] **P2 — Banco Multi-Estilo de Voz Clonada (VoxCPM2):**
  - Múltiplas gravações de referência por canal (`neutro`, `tenso`, `dinamico`, `explicativo`) com escolha automática pelo formato, preset visual e `voice_mood` por cena.
- [ ] **P3 — Revisão Final & Merge para `main`:**
  - Smoke test completo de 1 Short `9:16` e 1 Vídeo Longo `16:9` reais com Ollama + VoxCPM2 + Blender/Remotion e merge seguro da branch `feat/video-factory-multicanal`.
