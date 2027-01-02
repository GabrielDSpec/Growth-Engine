(function () {
  'use strict';

  const SHADER_SLIDERS = [
    { key: 'grain', label: 'Grain (Filme)' },
    { key: 'vignette', label: 'Vinheta' },
    { key: 'chromaticAberration', label: 'Aberração RGB' },
    { key: 'scanlines', label: 'Scanlines / CRT' },
    { key: 'dithering', label: 'Bayer Dithering' },
    { key: 'bloom', label: 'Bloom / Glow' },
  ];

  const PLATFORM_META = {
    youtube: { code: 'YT', labelLong: 'YouTube Longo', labelShort: 'YouTube Shorts' },
    instagram: { code: 'IG', labelLong: 'Instagram', labelShort: 'Instagram Reels' },
    facebook: { code: 'FB', labelLong: 'Facebook Vídeo', labelShort: 'Facebook Reels' },
    tiktok: { code: 'TT', labelLong: 'TikTok', labelShort: 'TikTok' },
    kwai: { code: 'KW', labelLong: 'Kwai', labelShort: 'Kwai (Pacote)' },
  };

  const TARGETS_BY_FORMAT = {
    long_16_9: ['youtube', 'facebook'],
    short_9_16: ['youtube', 'instagram', 'facebook', 'tiktok', 'kwai'],
  };

  const vfState = {
    channels: [],
    templates: [],
    presets: [],
    styleFamilies: [],
    scheduler: { enabled: false, running: false, last_tick: null, last_actions: [] },
    sfxStatus: null,
    engine3dStatus: null,
    pzStatus: null,
    pzIndexing: false,
    library3d: { root: '', models: [], characters: [], animations: [], hdris: [], textures: [] },
    isoForm: {
      open: false,
      filter: '',
      group: 'all',
      model_path: '',
      anim_path: '',
      strip_root_motion: true,
      directions: 8,
      mode: 'static',
      action: '',
      frames: 4,
      build_sheet: true,
      generating: false,
      result: null,
      error: '',
    },
    sfxJob: null,
    sfxPollingTimer: null,
    sfxForm: {
      source_dir: '',
      target_dir: '',
      mode: 'copy',
      use_ai: true,
      force_ai_all: false,
      initialized: false,
    },
    selectedChannelId: null,
    isCreating: false,
    loadingChannels: false,
    savingChannel: false,
    socialTab: 'youtube',
    channelSocial: {},
    channelVoice: {},
    savedVoices: [],
    savedVoicePreviewUrl: {},
    voiceHealth: { online: false, status: 'offline', url: 'http://127.0.0.1:8095', mock: false },
    voicePreviewUrl: {},
    dnaJob: null,
    dnaPollingTimer: null,
    pendingRefFiles: {},
    uploadingRefs: false,
    jobs: [],
    jobsChannelFilter: 'all',
    loadingJobs: false,
    creatingJob: false,
    jobsPollingTimer: null,
    activeRenderToken: 0,
    dnaTab: 'markdown',
    expandedJobs: new Set(),
    lastJobsSignature: '',
    regenModal: null,
    pzCharacters: [],
    pzCharacterOptions: null,
    pzCharModal: null,
    studioForm: {
      channel_id: '',
      voice_id: '',
      render_engine: 'auto',
      wan_mode: '',
      script_structure: 'retention_8_steps',
      duration_profile: 'short_punch',
      briefing: '',
      scene_mode: 'pz_cutscene',
      protagonist_character_id: '',
      video_format: 'long_16_9',
      publish_targets: ['youtube'],
      template_type: 'dna_2d',
      visual_preset: '',
      style_id: '',
      shader_overrides: {},
      shader_dirty: false,
      tema: '',
      modo_teste_rapido: false,
      pause_after_script: false,
      anti_hallucination: true,
      roteiro_manual: '',
    },
  };

  function el(tag, attrs = {}, children = []) {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([key, value]) => {
      if (value === null || value === undefined || value === false) return;
      if (key === 'className') node.className = value;
      else if (key === 'textContent') node.textContent = value;
      else if (key === 'checked') node.checked = Boolean(value);
      else if (key === 'selected') node.selected = Boolean(value);
      else if (key === 'disabled') node.disabled = Boolean(value);
      else if (key === 'value') node.value = String(value);
      else if (key.startsWith('on') && typeof value === 'function') {
        node.addEventListener(key.slice(2).toLowerCase(), value);
      } else {
        node.setAttribute(key, String(value));
      }
    });
    const list = Array.isArray(children) ? children : [children];
    list.flat(Infinity).forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  function vfIcon(name) {
    return el('i', { 'data-lucide': name, 'aria-hidden': 'true' });
  }

  function isSafeHref(url) {
    const raw = String(url || '').trim();
    if (!raw) return false;
    if (raw.startsWith('/') && !raw.startsWith('//')) return true;
    return /^https?:\/\//i.test(raw);
  }

  function refreshLucide() {
    if (window.lucide) window.lucide.createIcons();
  }

  function notify(message) {
    if (typeof window.showToast === 'function') {
      window.showToast(message);
    }
  }

  function formatBytes(bytes) {
    const num = Number(bytes || 0);
    if (!num) return '0 B';
    if (num < 1024) return `${num} B`;
    if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
    return `${(num / (1024 * 1024)).toFixed(1)} MB`;
  }

  function formatNumber(n) {
    return new Intl.NumberFormat('pt-BR').format(Number(n || 0));
  }

  function formatDate(value) {
    if (!value) return '—';
    if (typeof window.formatDateTime === 'function') {
      return window.formatDateTime(value);
    }
    return String(value);
  }

  function statusBadgeMeta(status) {
    const map = {
      queued: { label: 'Na fila', cls: 'vf-badge-muted' },
      running: { label: 'Em andamento', cls: 'vf-badge-warn' },
      em_progresso: { label: 'Em andamento', cls: 'vf-badge-warn' },
      retomando_auto: { label: 'Retomando sozinho...', cls: 'vf-badge-warn' },
      revisao_roteiro: { label: 'Revisão de roteiro', cls: 'vf-badge-warn' },
      publicando: { label: 'Publicando...', cls: 'vf-badge-warn' },
      aguardando_aprovacao: { label: 'Aguardando aprovação', cls: 'vf-badge-ok' },
      publicado: { label: 'Publicado', cls: 'vf-badge-ok' },
      agendado: { label: 'Agendado', cls: 'vf-badge-ok' },
      completed: { label: 'Concluído', cls: 'vf-badge-ok' },
      concluido: { label: 'Concluído', cls: 'vf-badge-ok' },
      rejeitado: { label: 'Rejeitado', cls: 'vf-badge-muted' },
      blocked: { label: 'Bloqueado pelo guarda de lógica', cls: 'vf-badge-err' },
      failed: { label: 'Erro', cls: 'vf-badge-err' },
      erro: { label: 'Erro', cls: 'vf-badge-err' },
    };
    return map[String(status || '').toLowerCase()] || { label: status || 'Desconhecido', cls: 'vf-badge-muted' };
  }

  function isJobExpandable(status, job = null) {
    const st = String(status || '').toLowerCase();
    if ([
      'revisao_roteiro',
      'completed',
      'concluido',
      'aguardando_aprovacao',
      'publicado',
      'agendado',
      'rejeitado',
      'publicando',
    ].includes(st)) {
      return true;
    }
    if ((st === 'erro' || st === 'failed' || st === 'blocked') && job && (job.roteiro || job.has_video)) {
      return true;
    }
    return false;
  }

  function isJobActive(status) {
    return ['queued', 'running', 'em_progresso', 'publicando', 'retomando_auto'].includes(String(status || '').toLowerCase());
  }

  function stopVideoFactoryPolling() {
    if (vfState.dnaPollingTimer) {
      window.clearTimeout(vfState.dnaPollingTimer);
      vfState.dnaPollingTimer = null;
    }
    if (vfState.jobsPollingTimer) {
      window.clearTimeout(vfState.jobsPollingTimer);
      vfState.jobsPollingTimer = null;
    }
    if (vfState.sfxPollingTimer) {
      window.clearTimeout(vfState.sfxPollingTimer);
      vfState.sfxPollingTimer = null;
    }
    vfState.activeRenderToken += 1;
  }

  async function apiJson(url, options = {}) {
    const response = await window.fetch(url, options);
    let payload = {};
    try {
      payload = await response.json();
    } catch (_) {
      payload = {};
    }
    if (!response.ok) {
      throw new Error(payload.error || `Erro HTTP ${response.status}`);
    }
    return payload;
  }

  function findPreset(presetId) {
    return vfState.presets.find((p) => p.id === presetId) || null;
  }

  const UNIVERSAL_TEMPLATE_ID = 'universal_styles';
  const PZ_TEMPLATE_ID = 'pz_3d_isometric';

  // Nomes usados só se o catálogo da API não chegar; o catálogo manda.
  const TEMPLATE_FALLBACK_NAMES = {
    universal_styles: 'Estúdio Multi-Estilo',
    pz_3d_isometric: 'Project Zomboid 3D',
    dna_2d: 'DNA 2D Motion',
    kinetic_shorts: 'Kinetic Shorts',
    doc_map_timeline: 'Documentário (Mapa & Timeline)',
    data_ui_explainer: 'Explicador Tech & Dados',
    collage_storytelling: 'Colagem Editorial',
  };
  const TEMPLATE_GROUPS = [
    ['★ Estúdio Multi-Estilo', [UNIVERSAL_TEMPLATE_ID]],
    ['🎮 Project Zomboid 3D', [PZ_TEMPLATE_ID]],
    ['🎬 Templates Clássicos 2D', ['dna_2d', 'kinetic_shorts', 'doc_map_timeline', 'data_ui_explainer', 'collage_storytelling']],
  ];

  function buildTemplateOptions(selected) {
    const names = new Map(Object.entries(TEMPLATE_FALLBACK_NAMES));
    vfState.templates.forEach((tpl) => names.set(tpl.id, tpl.nome || tpl.id));
    return TEMPLATE_GROUPS.map(([label, ids]) => el('optgroup', { label }, ids.map((id) =>
      el('option', { value: id, selected: selected === id, textContent: names.get(id) })
    )));
  }

  // `data-vf-modes` lista os grupos de modelo (universal, pz, classic) em que o controle tem efeito.
  function forModes(modes, node) {
    node.setAttribute('data-vf-modes', modes);
    return node;
  }

  // Só esconde: os campos continuam no DOM e no formulário.
  function syncVideoModeVisibility(root, mode) {
    const group = mode === UNIVERSAL_TEMPLATE_ID ? 'universal' : mode === PZ_TEMPLATE_ID ? 'pz' : 'classic';
    root.querySelectorAll('[data-vf-modes]').forEach((node) => {
      node.hidden = !node.getAttribute('data-vf-modes').split(' ').includes(group);
    });
  }

  // Aplica formato e modelo do canal uma vez por canal (ou quando o canal é editado),
  // para os redesenhos do painel não desfazerem escolhas manuais.
  function channelSignature(channel) {
    return [channel.id, channel.formato, channel.default_template, channel.style_id].join('|');
  }

  function syncStudioWithChannel(channel) {
    if (!channel) return false;
    const signature = channelSignature(channel);
    const form = vfState.studioForm;
    if (form.channel_signature === signature) return false;
    form.channel_signature = signature;
    form.video_format = channel.formato === '9:16' ? 'short_9_16' : 'long_16_9';
    if (channel.style_id) form.template_type = UNIVERSAL_TEMPLATE_ID;
    else if (TEMPLATE_FALLBACK_NAMES[channel.default_template]) form.template_type = channel.default_template;
    form.style_id = '';
    form.visual_preset = '';
    form.shader_dirty = false;
    form.shader_overrides = {};
    return true;
  }

  function findStyle(styleId) {
    return vfState.styleFamilies.flatMap((f) => f.styles || []).find((s) => s.id === styleId) || null;
  }

  async function fetchStyleFamilies() {
    if (vfState.styleFamilies.length) return;
    const data = await apiJson('/api/video-factory/styles', { cache: 'no-store' }).catch(() => null);
    if (data && Array.isArray(data.families)) vfState.styleFamilies = data.families;
  }

  // Rótulo com a contagem do registro; sem a lista carregada, sai sem número.
  function styleCountLabel() {
    const total = vfState.styleFamilies.reduce((sum, family) => sum + (family.styles || []).length, 0);
    return total ? `Estilo Visual (${total} estilos)` : 'Estilo Visual';
  }

  // Estilos que dependem de serviço local (Pixar 3D) avisam na hora da escolha o que falta.
  function buildStyleAvailability(styleId) {
    const note = el('small', { className: 'vf-help', textContent: 'Verificando ComfyUI e HD externo...' });
    apiJson('/api/video-factory/styles/status', { cache: 'no-store' })
      .then((data) => {
        const state = (data && data.styles && data.styles[styleId]) || null;
        note.textContent = !state ? '' : state.available ? 'Pronto para gerar: ComfyUI e HD externo conectados.' : state.reasons.join(' ');
      })
      .catch(() => { note.textContent = ''; });
    return note;
  }

  // Estilos agrupados pelas 6 famílias; os textos entram por textContent, nunca como HTML.
  function buildStyleSelect({ name, className, value, emptyLabel, onPick }) {
    return el('select', { name, className, onChange: (e) => onPick(e.target.value) }, [
      el('option', { value: '', selected: !value, textContent: emptyLabel }),
      ...vfState.styleFamilies.map((family) =>
        el('optgroup', { label: family.nome }, (family.styles || []).map((style) =>
          el('option', {
            value: style.id,
            selected: value === style.id,
            textContent: style.pilot ? `${style.nome} (piloto)` : style.nome,
          })
        ))
      ),
    ]);
  }

  function renderStylePreview(styleId) {
    const style = findStyle(styleId);
    if (!style) {
      return el('small', { className: 'vf-help', textContent: 'Escolher um estilo ativa automaticamente o Estúdio Multi-Estilo.' });
    }
    const { bg, surface, accent, accent2, ink } = style.palette;
    const swatches = renderPaletteSwatches({
      palette: { bg, surface, primary: accent2, accent, text: ink },
      description: style.descricao,
    });
    if (style.image_source) swatches.appendChild(buildStyleAvailability(styleId));
    return swatches;
  }

  function renderPaletteSwatches(preset) {
    const host = el('div', { className: 'vf-palette-strip' });
    if (!preset || !preset.palette) {
      host.appendChild(el('small', { className: 'vf-help', textContent: 'Usa automaticamente a paleta do template ou do DNA do canal.' }));
      return host;
    }
    ['bg', 'surface', 'primary', 'accent', 'text'].forEach((k) => {
      const hex = preset.palette[k];
      if (!hex) return;
      host.appendChild(el('span', { className: 'vf-swatch', style: `background:${hex}`, title: `${k}: ${hex}` }));
    });
    host.appendChild(el('small', { className: 'vf-help', textContent: preset.description || '' }));
    return host;
  }

  function getSelectedChannel() {
    if (vfState.isCreating) return null;
    return vfState.channels.find((item) => Number(item.id) === Number(vfState.selectedChannelId)) || null;
  }

  function defaultChannelDraft() {
    return {
      nome: '',
      slug: '',
      ativo: 1,
      nicho: '',
      publico_alvo: '',
      tom_de_voz: '',
      formato: '16:9',
      default_template: 'dna_2d',
      visual_preset: '',
      style_id: '',
      scene_mode: 'pz_cutscene',
      protagonist_character_id: '',
      duracao_alvo_seg: 30,
      videos_por_dia: 1,
      horarios_postagem: ['11:00', '18:00'],
      fuso_horario: 'America/Sao_Paulo',
      voz_tts: 'pt-BR-AntonioNeural',
      velocidade_voz: '+8%',
      privacy_status: 'private',
      usar_publish_at: 0,
      aprovacao_manual: 1,
      declarar_conteudo_sintetico: 0,
      dna_markdown: '',
      dna_config_json: '{}',
    };
  }

  async function loadChannelExtras(channelId, token) {
    if (!channelId) return;
    try {
      const [socialData, voiceData, healthData] = await Promise.all([
        apiJson(`/api/video-factory/channels/${channelId}/social-accounts`, { cache: 'no-store' }),
        apiJson(`/api/video-factory/channels/${channelId}/voice`, { cache: 'no-store' }),
        apiJson('/api/video-factory/voice/health', { cache: 'no-store' }),
      ]);
      if (token !== vfState.activeRenderToken) return;
      vfState.channelSocial[channelId] = socialData;
      vfState.channelVoice[channelId] = voiceData.voice || voiceData;
      vfState.voiceHealth = healthData || vfState.voiceHealth;
    } catch (_) {
      // mantém estado atual em caso de falha pontual
    }
  }

  async function loadChannels(preserveSelection = true) {
    const token = vfState.activeRenderToken;
    vfState.loadingChannels = true;
    try {
      const [channelsData, presetsData, templatesData, healthData, voicesData, pzStatusData, pzCharsData] = await Promise.all([
        apiJson('/api/video-factory/channels', { cache: 'no-store' }),
        apiJson('/api/video-factory/presets', { cache: 'no-store' }),
        apiJson('/api/video-factory/templates', { cache: 'no-store' }),
        apiJson('/api/video-factory/voice/health', { cache: 'no-store' }),
        apiJson('/api/video-factory/voices', { cache: 'no-store' }),
        apiJson('/api/video-factory/pz/status', { cache: 'no-store' }).catch(() => null),
        apiJson('/api/video-factory/pz/characters', { cache: 'no-store' }).catch(() => null),
        fetchStyleFamilies(),
      ]);
      if (token !== vfState.activeRenderToken) return;
      vfState.channels = Array.isArray(channelsData.channels) ? channelsData.channels : [];
      vfState.presets = Array.isArray(presetsData.presets) ? presetsData.presets : [];
      vfState.templates = Array.isArray(templatesData.templates) ? templatesData.templates : [];
      vfState.voiceHealth = healthData || vfState.voiceHealth;
      vfState.savedVoices = Array.isArray(voicesData.voices) ? voicesData.voices : [];
      if (pzStatusData) vfState.pzStatus = pzStatusData;
      if (pzCharsData && Array.isArray(pzCharsData.characters)) vfState.pzCharacters = pzCharsData.characters;
      if (!vfState.isCreating) {
        const stillExists = preserveSelection && vfState.channels.some((c) => Number(c.id) === Number(vfState.selectedChannelId));
        if (!stillExists) {
          vfState.selectedChannelId = vfState.channels.length ? vfState.channels[0].id : null;
        }
        if (vfState.selectedChannelId) {
          await loadChannelExtras(vfState.selectedChannelId, token);
        }
      }
    } catch (error) {
      notify(`Falha ao carregar canais: ${error.message}`);
    } finally {
      vfState.loadingChannels = false;
      if (token === vfState.activeRenderToken) {
        drawFabricaCanais();
      }
    }
  }

  function readFormValues(form) {
    const getVal = (name) => form.querySelector(`[name="${name}"]`)?.value ?? '';
    const getChecked = (name) => Boolean(form.querySelector(`[name="${name}"]`)?.checked);
    const horariosRaw = getVal('horarios_postagem');
    const horarios = horariosRaw
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean);

    return {
      nome: getVal('nome').trim(),
      slug: getVal('slug').trim() || undefined,
      ativo: getChecked('ativo') ? 1 : 0,
      nicho: getVal('nicho').trim(),
      publico_alvo: getVal('publico_alvo').trim(),
      tom_de_voz: getVal('tom_de_voz').trim(),
      formato: getVal('formato') || '16:9',
      default_template: getVal('default_template') || 'dna_2d',
      scene_mode: getVal('scene_mode') || 'realistic',
      protagonist_character_id: getVal('protagonist_character_id') || '',
      visual_preset: getVal('visual_preset') || '',
      style_id: getVal('style_id') || '',
      duracao_alvo_seg: Number(getVal('duracao_alvo_seg') || 30),
      videos_por_dia: Number(getVal('videos_por_dia') || 1),
      horarios_postagem: horarios,
      fuso_horario: getVal('fuso_horario').trim() || 'America/Sao_Paulo',
      voz_tts: getVal('voz_tts').trim() || 'pt-BR-AntonioNeural',
      velocidade_voz: getVal('velocidade_voz').trim() || '+8%',
      privacy_status: getVal('privacy_status') || 'private',
      usar_publish_at: getChecked('usar_publish_at') ? 1 : 0,
      aprovacao_manual: getChecked('aprovacao_manual') ? 1 : 0,
      declarar_conteudo_sintetico: getChecked('declarar_conteudo_sintetico') ? 1 : 0,
    };
  }

  async function handleSaveChannel(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = readFormValues(form);
    if (!payload.nome) {
      notify('Informe o nome do canal.');
      return;
    }

    // Sem redesenhar durante o envio: se o salvamento falhar, o que foi digitado continua na tela.
    const submit = form.querySelector('button[type="submit"]');
    if (submit) submit.disabled = true;
    vfState.savingChannel = true;

    try {
      if (vfState.isCreating || !vfState.selectedChannelId) {
        const created = await apiJson('/api/video-factory/channels', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        vfState.isCreating = false;
        vfState.selectedChannelId = created.id || created.channel?.id || null;
        notify(`Canal "${payload.nome}" criado com sucesso.`);
      } else {
        await apiJson(`/api/video-factory/channels/${vfState.selectedChannelId}/update`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        notify(`Canal "${payload.nome}" atualizado com sucesso.`);
      }
      vfState.savingChannel = false;
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar canal: ${error.message}`);
    } finally {
      vfState.savingChannel = false;
      if (submit) submit.disabled = false;
    }
  }

  async function handleDeleteChannel(channel) {
    if (!channel) return;
    const confirmed = window.confirm(
      `Excluir o canal "${channel.nome}"? Esta ação remove as configurações, biblioteca, referências e jobs vinculados a este canal.`
    );
    if (!confirmed) return;

    try {
      await apiJson(`/api/video-factory/channels/${channel.id}/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      if (vfState.dnaJob && Number(vfState.dnaJob.channel_id) === Number(channel.id)) {
        vfState.dnaJob = null;
      }
      vfState.selectedChannelId = null;
      vfState.isCreating = false;
      notify(`Canal "${channel.nome}" excluído.`);
      await loadChannels(false);
    } catch (error) {
      notify(`Não foi possível excluir o canal: ${error.message}`);
    }
  }

  async function handleUploadRefFile(channelId, slot, fileInput, button) {
    const file = fileInput.files?.[0];
    if (!file) {
      notify(`Selecione um arquivo de vídeo para ${slot}.`);
      return;
    }
    button.disabled = true;
    const originalText = button.textContent;
    button.textContent = 'Enviando...';
    try {
      const formData = new FormData();
      formData.append('slot', slot);
      formData.append('file', file);
      const data = await apiJson(`/api/video-factory/channels/${channelId}/upload-ref?slot=${encodeURIComponent(slot)}`, {
        method: 'POST',
        body: formData,
      });
      notify(`Referência ${slot} enviada (${formatBytes(data.size_bytes)}).`);
      await loadChannels(true);
    } catch (error) {
      notify(`Falha no upload de ${slot}: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = originalText;
    }
  }

  async function handleCopyLocalRef(channelId, slot, pathInput, button) {
    const localPath = (pathInput.value || '').trim();
    if (!localPath) {
      notify(`Informe o caminho local do vídeo para ${slot}.`);
      return;
    }
    button.disabled = true;
    try {
      const data = await apiJson(`/api/video-factory/channels/${channelId}/upload-ref`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slot, local_path: localPath }),
      });
      notify(`Referência ${slot} copiada (${formatBytes(data.size_bytes)}).`);
      pathInput.value = '';
      await loadChannels(true);
    } catch (error) {
      notify(`Falha ao copiar ${slot}: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleUploadAssetFile(channelId, kind, fileInput, button) {
    const file = fileInput.files?.[0];
    if (!file) {
      notify(`Selecione um arquivo de ${kind === 'broll' ? 'B-Roll' : 'BGM'}.`);
      return;
    }
    button.disabled = true;
    const original = button.textContent;
    button.textContent = 'Enviando...';
    try {
      const formData = new FormData();
      formData.append('kind', kind);
      formData.append('file', file);
      const res = await apiJson(`/api/video-factory/channels/${channelId}/assets/upload?kind=${encodeURIComponent(kind)}`, {
        method: 'POST',
        body: formData,
      });
      notify(`${kind === 'broll' ? 'B-Roll' : 'Trilha BGM'} "${res.filename}" adicionado (${formatBytes(res.size_bytes)}).`);
      await loadChannels(true);
    } catch (error) {
      notify(`Falha ao enviar asset: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  }

  async function handleCopyLocalAsset(channelId, kind, pathInput, button) {
    const localPath = (pathInput.value || '').trim();
    if (!localPath) {
      notify(`Informe o caminho local do arquivo de ${kind === 'broll' ? 'B-Roll' : 'BGM'}.`);
      return;
    }
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/assets/upload`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, local_path: localPath }),
      });
      notify(`${kind === 'broll' ? 'B-Roll' : 'Trilha BGM'} "${res.filename}" copiado (${formatBytes(res.size_bytes)}).`);
      pathInput.value = '';
      await loadChannels(true);
    } catch (error) {
      notify(`Falha ao copiar asset: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleDeleteAsset(channelId, kind, filename) {
    if (!window.confirm(`Remover "${filename}" da biblioteca do canal?`)) return;
    try {
      await apiJson(`/api/video-factory/channels/${channelId}/assets/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, filename }),
      });
      notify(`Arquivo "${filename}" removido.`);
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao remover arquivo: ${error.message}`);
    }
  }

  async function handleStartDnaExtraction(channel) {
    if (!channel) return;
    try {
      const data = await apiJson(`/api/video-factory/channels/${channel.id}/extract-dna`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      vfState.dnaJob = {
        job_id: data.job_id,
        channel_id: channel.id,
        status: data.status || 'queued',
        progresso: 0,
        etapa: 'na_fila',
        mensagem: 'Extração de DNA iniciada...',
        erro: null,
      };
      notify('Extração de DNA de Animação iniciada.');
      drawFabricaCanais();
      pollDnaJob(data.job_id, vfState.activeRenderToken);
    } catch (error) {
      notify(`Não foi possível iniciar a extração de DNA: ${error.message}`);
    }
  }

  async function pollDnaJob(jobId, token) {
    if (token !== vfState.activeRenderToken) return;
    if (vfState.dnaPollingTimer) {
      window.clearTimeout(vfState.dnaPollingTimer);
      vfState.dnaPollingTimer = null;
    }
    try {
      const data = await apiJson(`/api/video-factory/dna-status/${encodeURIComponent(jobId)}`, { cache: 'no-store' });
      if (token !== vfState.activeRenderToken) return;
      vfState.dnaJob = data.job || data;
      const status = String(vfState.dnaJob.status || '').toLowerCase();
      if (status === 'completed') {
        notify('DNA de Animação extraído e salvo com sucesso!');
        await loadChannels(true);
        return;
      }
      if (status === 'failed') {
        notify(`Falha na extração de DNA: ${vfState.dnaJob.erro || vfState.dnaJob.mensagem || 'erro desconhecido'}`);
        drawFabricaCanais();
        return;
      }
      drawFabricaCanais();
      vfState.dnaPollingTimer = window.setTimeout(() => pollDnaJob(jobId, token), 1500);
    } catch (_) {
      if (token !== vfState.activeRenderToken) return;
      vfState.dnaPollingTimer = window.setTimeout(() => pollDnaJob(jobId, token), 2500);
    }
  }

  async function handleSaveDna(channelId, mdTextarea, jsonTextarea, button) {
    const dnaMarkdown = mdTextarea.value;
    const dnaJsonRaw = jsonTextarea.value.trim() || '{}';
    try {
      JSON.parse(dnaJsonRaw);
    } catch (error) {
      notify(`JSON inválido em dna_config.json: ${error.message}`);
      return;
    }
    button.disabled = true;
    try {
      await apiJson(`/api/video-factory/channels/${channelId}/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          dna_markdown: dnaMarkdown,
          dna_config_json: dnaJsonRaw,
        }),
      });
      notify('DNA_ANIMACAO.md e dna_config.json salvos no banco e no disco.');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar DNA: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleUploadYoutubeSecret(channelId, fileInput, jsonTextarea, button) {
    button.disabled = true;
    try {
      const file = fileInput.files?.[0];
      if (file) {
        const formData = new FormData();
        formData.append('file', file);
        await apiJson(`/api/video-factory/channels/${channelId}/youtube-secret`, {
          method: 'POST',
          body: formData,
        });
      } else {
        const raw = (jsonTextarea.value || '').trim();
        if (!raw) {
          throw new Error('Selecione um arquivo client_secret.json ou cole o JSON.');
        }
        const parsed = JSON.parse(raw);
        await apiJson(`/api/video-factory/channels/${channelId}/youtube-secret`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ client_secret: parsed }),
        });
        jsonTextarea.value = '';
      }
      notify('client_secret.json salvo na pasta do canal.');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar client_secret.json: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleConnectYoutube(channelId, button) {
    button.disabled = true;
    const original = button.textContent;
    button.textContent = 'Aguardando autorização OAuth...';
    try {
      await apiJson(`/api/video-factory/channels/${channelId}/connect-youtube`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      notify('Canal conectado ao YouTube com sucesso!');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao conectar YouTube: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  }

  function buildFormField(labelText, control, helpText = '') {
    return el('label', { className: 'vf-field' }, [
      el('span', { className: 'vf-field-label', textContent: labelText }),
      control,
      helpText ? el('small', { className: 'vf-help', textContent: helpText }) : null,
    ]);
  }

  function buildCheckboxField(name, labelText, checked, onChange = null) {
    return el('label', { className: 'vf-checkbox' }, [
      el('input', { type: 'checkbox', name, checked: Boolean(checked), ...(onChange ? { onChange } : {}) }),
      el('span', { textContent: labelText }),
    ]);
  }

  function renderChannelFormPanel(channel) {
    const isNew = !channel;
    const draft = channel || defaultChannelDraft();
    const horariosText = Array.isArray(draft.horarios_postagem)
      ? draft.horarios_postagem.join(', ')
      : '';
    const quota = draft.quota_today || { unidades_usadas: 0, unidades_limite: 10000 };
    const quotaUsed = Number(quota.unidades_usadas || 0);
    const quotaLimit = Number(quota.unidades_limite || 10000);
    const quotaHigh = quotaUsed + 1600 > quotaLimit;

    const palettePreviewHost = el('div', {}, [renderPaletteSwatches(findPreset(draft.visual_preset))]);
    const presetSelect = el('select', {
      name: 'visual_preset',
      onChange: (e) => {
        palettePreviewHost.replaceChildren(renderPaletteSwatches(findPreset(e.target.value)));
      },
    }, [
      el('option', { value: '', selected: !draft.visual_preset, textContent: 'Automático (pelo template)' }),
      ...vfState.presets.map((p) =>
        el('option', { value: p.id, selected: draft.visual_preset === p.id, textContent: p.name })
      ),
    ]);

    const stylePreviewHost = el('div', {}, [renderStylePreview(draft.style_id)]);
    const channelStyleSelect = buildStyleSelect({
      name: 'style_id',
      value: draft.style_id || '',
      emptyLabel: 'Nenhum',
      onPick: (styleId) => {
        stylePreviewHost.replaceChildren(renderStylePreview(styleId));
        if (styleId) {
          channelTemplateSelect.value = UNIVERSAL_TEMPLATE_ID;
          syncVideoModeVisibility(form, UNIVERSAL_TEMPLATE_ID);
        }
      },
    });

    // Um estilo salvo manda no modelo; ao sair do Estúdio Multi-Estilo ele é limpo.
    const channelTemplate = draft.style_id ? UNIVERSAL_TEMPLATE_ID : draft.default_template || 'dna_2d';
    const channelTemplateSelect = el('select', {
      name: 'default_template',
      onChange: (e) => {
        if (e.target.value !== UNIVERSAL_TEMPLATE_ID) {
          channelStyleSelect.value = '';
          stylePreviewHost.replaceChildren(renderStylePreview(''));
        }
        syncVideoModeVisibility(form, e.target.value);
      },
    }, buildTemplateOptions(channelTemplate));

    const form = el('form', { className: 'vf-form', onSubmit: handleSaveChannel }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: isNew ? 'Novo canal da fábrica' : `Configurações — ${draft.nome}` }),
          el('p', {
            className: 'vf-muted',
            textContent: isNew
              ? 'Preencha os parâmetros editoriais, estilo visual/shader, voz e publicação.'
              : `Slug: ${draft.slug} · Pasta: ${draft.channel_dir || `media/video_factory/${draft.slug}`}`,
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
          !isNew
            ? el('span', {
                className: `vf-badge ${quotaHigh ? 'vf-badge-err' : 'vf-badge-muted'}`,
                'data-vf-quota': 'true',
                textContent: `Cota YouTube hoje: ${formatNumber(quotaUsed)} / ${formatNumber(quotaLimit)}`,
              })
            : null,
          !isNew
            ? el('button', {
                type: 'button',
                className: 'button danger',
                onClick: () => handleDeleteChannel(channel),
              }, [vfIcon('trash-2'), 'Excluir canal'])
            : null,
          el('button', {
            type: 'submit',
            className: 'button lime',
            disabled: vfState.savingChannel,
          }, [vfIcon('save'), vfState.savingChannel ? 'Salvando...' : isNew ? 'Criar canal' : 'Salvar alterações']),
        ]),
      ]),

      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Nome do canal *', el('input', { type: 'text', name: 'nome', value: draft.nome || '', placeholder: 'Ex.: Curiosidades Históricas', required: 'true' })),
        buildFormField('Slug (opcional)', el('input', { type: 'text', name: 'slug', value: draft.slug || '', placeholder: 'Gerado automaticamente do nome' }), 'Pasta media/video_factory/<slug>/'),
        buildFormField('Modelo de Vídeo padrão', channelTemplateSelect, 'Usado pelo Agendador Autônomo e pré-selecionado em Gerar Novo Vídeo'),
      ]),

      el('div', { className: 'vf-grid-2' }, [
        el('div', {}, [
          forModes('universal', el('div', {}, [
            buildFormField(styleCountLabel(), channelStyleSelect, 'Ativa automaticamente o Estúdio Multi-Estilo'),
            stylePreviewHost,
          ])),
          forModes('pz classic', el('div', {}, [
            buildFormField('Filtro / Shader padrão', presetSelect),
            palettePreviewHost,
          ])),
        ]),
        el('div', { className: 'vf-grid-3' }, [
          buildFormField('Nicho', el('input', { type: 'text', name: 'nicho', value: draft.nicho || '', placeholder: 'Ex.: Project Zomboid' })),
          buildFormField('Público-alvo', el('input', { type: 'text', name: 'publico_alvo', value: draft.publico_alvo || '', placeholder: 'Ex.: 18–35 anos' })),
          buildFormField('Tom de voz', el('input', { type: 'text', name: 'tom_de_voz', value: draft.tom_de_voz || '', placeholder: 'Ex.: Tático, direto' })),
        ]),
      ]),

      el('div', { className: 'vf-grid-4' }, [
        buildFormField('Formato', el('select', { name: 'formato' }, [
          el('option', { value: '16:9', selected: draft.formato === '16:9', textContent: '16:9 (Horizontal)' }),
          el('option', { value: '9:16', selected: draft.formato === '9:16', textContent: '9:16 (Vertical / Shorts)' }),
        ])),
        buildFormField('Duração alvo (seg)', el('input', { type: 'number', name: 'duracao_alvo_seg', min: '5', max: '3600', value: draft.duracao_alvo_seg ?? 30 })),
        buildFormField('Vídeos por dia', el('input', { type: 'number', name: 'videos_por_dia', min: '1', max: '20', value: draft.videos_por_dia ?? 1 })),
        buildFormField('Privacidade padrão', el('select', { name: 'privacy_status' }, [
          el('option', { value: 'private', selected: draft.privacy_status === 'private', textContent: 'Privado (private)' }),
          el('option', { value: 'unlisted', selected: draft.privacy_status === 'unlisted', textContent: 'Não listado (unlisted)' }),
          el('option', { value: 'public', selected: draft.privacy_status === 'public', textContent: 'Público (public)' }),
        ])),
      ]),

      el('div', { className: 'vf-grid-4' }, [
        buildFormField('Horários de postagem', el('input', { type: 'text', name: 'horarios_postagem', value: horariosText, placeholder: '11:00, 18:00' }), 'Separados por vírgula'),
        buildFormField('Fuso horário', el('input', { type: 'text', name: 'fuso_horario', value: draft.fuso_horario || 'America/Sao_Paulo', placeholder: 'America/Sao_Paulo' })),
        buildFormField('Voz TTS', el('input', { type: 'text', name: 'voz_tts', value: draft.voz_tts || 'pt-BR-AntonioNeural', placeholder: 'pt-BR-AntonioNeural' })),
        buildFormField('Velocidade da voz', el('input', { type: 'text', name: 'velocidade_voz', value: draft.velocidade_voz || '+8%', placeholder: '+8%' })),
      ]),

      forModes('pz', el('div', { className: 'vf-pz-mode-box' }, [
      el('h3', { className: 'vf-pz-mode-title', textContent: 'Configurações Project Zomboid' }),
      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Modo de Cena PZ', el('select', { name: 'scene_mode', className: 'vf-pz-select' }, [
          el('option', { value: 'realistic', selected: (draft.scene_mode || 'realistic') === 'realistic', textContent: '3D Realista (I:\\modelos3d)' }),
          el('option', { value: 'diorama_pz', selected: draft.scene_mode === 'diorama_pz', textContent: 'Diorama 2.5D Autêntico (Tiles reais do PZ)' }),
          el('option', { value: 'pz_cutscene', selected: draft.scene_mode === 'pz_cutscene', textContent: 'PZ Cutscene (Diorama + Personagens Estilizados/Skins PZ)' }),
        ]), 'Usado quando o modelo for Project Zomboid 3D'),
        buildFormField('Índice de Tiles do Project Zomboid', renderPzStatusPill(), 'Somente leitura em I:\\SteamLibrary\\... · Cache em I:\\PZ-Assets-Blender'),
      ]),

      el('div', { className: 'vf-grid-2' }, [
        buildFormField(
          'Protagonista PZ (Elenco)',
          buildProtagonistSelect(draft.protagonist_character_id || '', null, { name: 'protagonist_character_id' }),
          'Fixa o mesmo personagem customizado em todas as cenas pz_cutscene deste canal'
        ),
        buildFormField(
          'Criador de Personagens PZ',
          el('div', { className: 'vf-char-trigger-row' }, [
            el('button', {
              type: 'button',
              className: 'button secondary',
              onClick: () => openPzCharModal(draft.protagonist_character_id || ''),
            }, [vfIcon('user-round-cog'), 'Abrir Elenco PZ']),
            el('span', { className: 'vf-muted', textContent: `${vfState.pzCharacters.length} personagem(ns) salvo(s)` }),
          ])
        ),
      ]),
      ])),

      el('div', { className: 'vf-checks-row' }, [
        buildCheckboxField('ativo', 'Canal ativo', draft.ativo),
        buildCheckboxField('usar_publish_at', 'Agendar com publishAt', draft.usar_publish_at),
        buildCheckboxField('aprovacao_manual', 'Exigir aprovação manual', draft.aprovacao_manual),
        buildCheckboxField('declarar_conteudo_sintetico', 'Declarar conteúdo sintético/IA', draft.declarar_conteudo_sintetico),
      ]),
    ]);

    syncVideoModeVisibility(form, channelTemplateSelect.value);
    return el('section', { className: 'panel vf-panel' }, [form]);
  }

  async function handleBuildPzIndex(forceRebuild = false) {
    if (vfState.pzIndexing) return;
    vfState.pzIndexing = true;
    if (document.querySelector('#vf-studio-jobs-container')) drawFabricaEstudio();
    else drawFabricaCanais();
    try {
      const res = await apiJson('/api/video-factory/pz/index', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force_rebuild: Boolean(forceRebuild) }),
      });
      vfState.pzStatus = res.status || vfState.pzStatus;
      notify(`Tiles PZ indexados com sucesso (${res.total_tiles || 0} tiles em pz_index.json).`);
    } catch (error) {
      notify(`Falha ao indexar tiles PZ: ${error.message}`);
    } finally {
      vfState.pzIndexing = false;
      if (document.querySelector('#vf-studio-jobs-container')) drawFabricaEstudio();
      else drawFabricaCanais();
    }
  }

  function formatSceneModeLabel(mode) {
    if (mode === 'diorama_pz') return 'Diorama 2.5D (Tiles PZ)';
    if (mode === 'pz_cutscene') return 'PZ Cutscene (Diorama + Skins PZ)';
    return '3D Realista (I:\\modelos3d)';
  }

  function renderPzStatusPill() {
    const st = vfState.pzStatus || {};
    const indexed = Boolean(st.index_exists);
    const total = Number(st.total_tiles || 0);
    const cached = Number(st.cached_tiles_count || 0);
    const gameOk = st.game_detected !== false;
    const hasRigged = Boolean(st.has_pz_rigged_mesh);
    const skinTexCount = Number(st.skin_textures_count || 0);
    const badgeText = indexed
      ? `Tiles PZ: Indexados (${total.toLocaleString('pt-BR')} tiles${cached ? ` · ${cached} em cache` : ''})`
      : (gameOk ? 'Tiles PZ: Não indexado' : 'Pasta do Project Zomboid não detectada');
    const skinText = hasRigged
      ? 'Skins PZ: Malha autêntica ativa'
      : `Skins PZ: Modo estilizado${skinTexCount > 0 ? ` (${skinTexCount.toLocaleString('pt-BR')} texturas)` : ''}`;
    return el('div', { className: 'vf-pz-status-row' }, [
      el('span', {
        className: `vf-badge ${indexed ? 'vf-badge-ok' : (gameOk ? 'vf-badge-warn' : 'vf-badge-muted')}`,
        textContent: badgeText,
      }),
      el('span', {
        className: `vf-badge ${hasRigged ? 'vf-badge-ok' : 'vf-badge-muted'}`,
        textContent: skinText,
      }),
      (!indexed && gameOk)
        ? el('button', {
            type: 'button',
            className: 'button secondary vf-pz-index-btn',
            disabled: vfState.pzIndexing,
            onClick: () => handleBuildPzIndex(false),
          }, [vfIcon(vfState.pzIndexing ? 'loader-circle' : 'database'), vfState.pzIndexing ? 'Indexando...' : 'Indexar Tiles PZ'])
        : null,
    ]);
  }

  function renderChannelLibraryPanel(channel) {
    const assets = channel.assets || { brolls: [], bgm: [] };
    const brolls = Array.isArray(assets.brolls) ? assets.brolls : [];
    const bgms = Array.isArray(assets.bgm) ? assets.bgm : [];

    function buildAssetBox(kind, title, accept, placeholder, items) {
      const fileInput = el('input', { type: 'file', accept, className: 'vf-file-input' });
      const uploadBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        onClick: () => handleUploadAssetFile(channel.id, kind, fileInput, uploadBtn),
      }, [vfIcon('upload'), 'Enviar']);

      const pathInput = el('input', {
        type: 'text',
        className: 'vf-input-compact',
        placeholder,
        'data-asset-path-kind': kind,
      });
      const copyBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-asset-copy-kind': kind,
        onClick: () => handleCopyLocalAsset(channel.id, kind, pathInput, copyBtn),
      }, [vfIcon('folder-input'), 'Copiar local']);

      const listEl = items.length
        ? el('div', { className: 'vf-asset-list' }, items.map((item) =>
            el('div', { className: 'vf-asset-row' }, [
              el('div', { className: 'vf-asset-info' }, [
                el('span', { className: 'vf-asset-name', textContent: item.filename }),
                el('small', { className: 'vf-help', textContent: `Tag: ${item.tag} · ${formatBytes(item.size_bytes)}` }),
              ]),
              el('button', {
                type: 'button',
                className: 'button danger',
                onClick: () => handleDeleteAsset(channel.id, kind, item.filename),
              }, [vfIcon('trash-2'), 'Excluir']),
            ])
          ))
        : el('p', { className: 'vf-muted', textContent: 'Nenhum arquivo nesta pasta ainda.' });

      return el('div', { className: 'vf-asset-box' }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: title }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: `${items.length} arquivo(s)` }),
        ]),
        el('div', { className: 'vf-ref-controls' }, [fileInput, uploadBtn]),
        el('div', { className: 'vf-ref-controls' }, [pathInput, copyBtn]),
        listEl,
      ]);
    }

    return el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Biblioteca do Canal (B-Rolls & Trilhas BGM)' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Clipes B-Roll são injetados automaticamente nas cenas de gameplay/tag e as trilhas BGM são mixadas em -20 dB com normalização -14 LUFS.',
          }),
        ]),
      ]),
      el('div', { className: 'vf-asset-grid' }, [
        buildAssetBox(
          'broll',
          'B-Rolls (.mp4, .mov, .webm)',
          '.mp4,.mov,.webm,.mkv,video/*',
          'C:\\caminho\\para\\gameplay_pz.mp4',
          brolls
        ),
        buildAssetBox(
          'bgm',
          'Trilhas BGM (.mp3, .wav, .ogg)',
          '.mp3,.wav,.ogg,.m4a,audio/*',
          'C:\\caminho\\para\\trilha_ambiente.mp3',
          bgms
        ),
      ]),
    ]);
  }

  async function handleDeleteRefFile(channelId, slot) {
    if (!window.confirm(`Remover o vídeo de referência ${slot}.mp4 deste canal?`)) return;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/delete-ref`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slot }),
      });
      if (res.channel) {
        const idx = vfState.channels.findIndex((c) => Number(c.id) === Number(channelId));
        if (idx >= 0) vfState.channels[idx] = res.channel;
      }
      notify(`Referência ${slot}.mp4 removida.`);
      drawFabricaCanais();
    } catch (error) {
      notify(`Falha ao remover referência ${slot}: ${error.message}`);
    }
  }

  function addPendingRefFiles(channelId, fileList) {
    const incoming = Array.from(fileList || []).filter((f) => f && f.name);
    if (!incoming.length) return;
    const key = String(channelId);
    const current = Array.isArray(vfState.pendingRefFiles[key]) ? [...vfState.pendingRefFiles[key]] : [];
    incoming.forEach((f) => {
      if (current.length < 3) current.push(f);
    });
    if (incoming.length > 3 || current.length === 3 && incoming.length > 1) {
      notify('Máximo de 3 vídeos de referência por canal (ref1, ref2 e ref3).');
    }
    vfState.pendingRefFiles[key] = current.slice(0, 3);
    drawFabricaCanais();
  }

  async function handleUploadPendingRefsAndExtract(channel) {
    if (!channel || vfState.uploadingRefs) return;
    const key = String(channel.id);
    const pending = Array.isArray(vfState.pendingRefFiles[key]) ? vfState.pendingRefFiles[key] : [];
    if (!pending.length) {
      if (channel.refs_count > 0) {
        await handleStartDnaExtraction(channel);
      } else {
        notify('Selecione ao menos 1 vídeo de referência (.mp4, .mov, .mkv ou .webm) antes de extrair.');
      }
      return;
    }

    vfState.uploadingRefs = true;
    drawFabricaCanais();
    try {
      const slots = ['ref1', 'ref2', 'ref3'];
      const refs = channel.refs || {};
      const freeSlots = slots.filter((s) => !(refs[s] && refs[s].exists));
      const targetOrder = [...freeSlots, ...slots.filter((s) => !freeSlots.includes(s))];

      let latestChannel = channel;
      for (let i = 0; i < pending.length && i < 3; i += 1) {
        const slot = targetOrder[i];
        const file = pending[i];
        const formData = new FormData();
        formData.append('slot', slot);
        formData.append('file', file);
        const res = await apiJson(`/api/video-factory/channels/${channel.id}/upload-ref?slot=${encodeURIComponent(slot)}`, {
          method: 'POST',
          body: formData,
        });
        if (res.channel) latestChannel = res.channel;
      }
      vfState.pendingRefFiles[key] = [];
      const idx = vfState.channels.findIndex((c) => Number(c.id) === Number(channel.id));
      if (idx >= 0) vfState.channels[idx] = latestChannel;
      notify(`${pending.length} vídeo(s) de referência enviado(s). Iniciando extração de DNA...`);
      await handleStartDnaExtraction(latestChannel);
    } catch (error) {
      notify(`Falha ao enviar vídeos de referência: ${error.message}`);
    } finally {
      vfState.uploadingRefs = false;
      drawFabricaCanais();
    }
  }

  function renderRefsAndDnaPanels(channel) {
    const refs = channel.refs || {};
    const slots = ['ref1', 'ref2', 'ref3'];
    const chKey = String(channel.id);
    const pendingFiles = Array.isArray(vfState.pendingRefFiles[chKey]) ? vfState.pendingRefFiles[chKey] : [];

    const parsedCfgForMetrics = (() => {
      try {
        const obj = JSON.parse(channel.dna_config_json || '{}');
        return obj && typeof obj === 'object' ? obj : {};
      } catch (_) {
        return {};
      }
    })();
    const refMetricsList = Array.isArray(parsedCfgForMetrics.metricas_ffmpeg?.videos)
      ? parsedCfgForMetrics.metricas_ffmpeg.videos
      : [];
    const metricsByFile = {};
    refMetricsList.forEach((v) => {
      if (v && v.arquivo) metricsByFile[String(v.arquivo).toLowerCase()] = v;
    });

    const multiInput = el('input', {
      type: 'file',
      multiple: true,
      accept: 'video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm',
      className: 'vf-ref-dropzone-input',
      onChange: (ev) => {
        if (ev.target.files && ev.target.files.length) {
          addPendingRefFiles(channel.id, ev.target.files);
          ev.target.value = '';
        }
      },
    });

    const pickRefsBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      onClick: (ev) => {
        ev.stopPropagation();
        multiInput.click();
      },
    }, [vfIcon('upload'), 'Selecionar Vídeos de Referência (.mp4/.mov/.mkv/.webm)']);

    const dropzone = el('div', {
      className: 'vf-ref-dropzone',
      onClick: () => multiInput.click(),
      onDragover: (ev) => {
        ev.preventDefault();
        dropzone.classList.add('is-dragover');
      },
      onDragleave: () => dropzone.classList.remove('is-dragover'),
      onDrop: (ev) => {
        ev.preventDefault();
        dropzone.classList.remove('is-dragover');
        if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length) {
          addPendingRefFiles(channel.id, ev.dataTransfer.files);
        }
      },
    }, [
      multiInput,
      vfIcon('film'),
      el('strong', { textContent: 'Arraste até 3 vídeos de referência aqui ou clique para selecionar' }),
      el('span', { className: 'vf-muted', textContent: 'Suporta .mp4, .mov, .mkv e .webm · O DNA extrai apenas estilo/forma (sem copiar o tema).' }),
      pickRefsBtn,
    ]);

    const pendingListEl = pendingFiles.length
      ? el('div', { className: 'vf-ref-pending-list' }, [
          el('div', { className: 'vf-ref-head' }, [
            el('strong', { textContent: `Prontos para enviar (${pendingFiles.length}/3)` }),
            el('button', {
              type: 'button',
              className: 'button secondary vf-char-mini-btn',
              onClick: () => {
                vfState.pendingRefFiles[chKey] = [];
                drawFabricaCanais();
              },
            }, ['Limpar seleção']),
          ]),
          ...pendingFiles.map((file, idx) =>
            el('div', { className: 'vf-ref-saved-row' }, [
              el('div', { className: 'vf-ref-saved-info' }, [
                el('strong', { textContent: file.name }),
                el('span', { className: 'vf-muted', textContent: formatBytes(file.size || 0) }),
              ]),
              el('button', {
                type: 'button',
                className: 'button secondary vf-char-mini-btn',
                onClick: () => {
                  vfState.pendingRefFiles[chKey] = pendingFiles.filter((_, i) => i !== idx);
                  drawFabricaCanais();
                },
              }, [vfIcon('x'), 'Remover']),
            ])
          ),
        ])
      : null;

    const savedRows = slots.map((slot, idx) => {
      const info = refs[slot] || { exists: false, size_bytes: 0 };
      const metric = metricsByFile[`${slot}.mp4`] || null;
      const durText = metric && metric.duracao_seg ? ` · ${Number(metric.duracao_seg).toFixed(1)}s` : '';
      const subText = info.exists
        ? `${formatBytes(info.size_bytes)}${durText}`
        : 'Slot vazio (disponível)';
      const replaceInput = el('input', {
        type: 'file',
        accept: 'video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm',
        className: 'vf-ref-dropzone-input',
        onChange: () => {
          if (replaceInput.files && replaceInput.files[0]) {
            handleUploadRefFile(channel.id, slot, replaceInput, replaceBtn);
          }
        },
      });
      const replaceBtn = el('button', {
        type: 'button',
        className: 'button secondary vf-char-mini-btn',
        onClick: () => replaceInput.click(),
      }, [vfIcon('upload'), info.exists ? 'Substituir' : 'Enviar']);

      return el('div', { className: 'vf-ref-saved-row' }, [
        el('div', { className: 'vf-ref-saved-info' }, [
          el('strong', { textContent: `Referência ${idx + 1} (${slot}.mp4)` }),
          el('span', { className: 'vf-muted', textContent: subText }),
        ]),
        el('div', { className: 'vf-ref-saved-actions' }, [
          el('span', {
            className: `vf-badge ${info.exists ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            textContent: info.exists ? 'Salvo' : 'Vazio',
          }),
          replaceInput,
          replaceBtn,
          info.exists
            ? el('button', {
                type: 'button',
                className: 'button secondary vf-char-mini-btn',
                title: `Remover ${slot}.mp4`,
                onClick: () => handleDeleteRefFile(channel.id, slot),
              }, [vfIcon('trash-2'), 'Remover'])
            : null,
        ]),
      ]);
    });

    const localPathCards = slots.map((slot, idx) => {
      const pathInput = el('input', {
        type: 'text',
        className: 'vf-input-compact',
        placeholder: `C:\\caminho\\para\\referencia_${idx + 1}.mp4`,
      });
      const copyBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        onClick: () => handleCopyLocalRef(channel.id, slot, pathInput, copyBtn),
      }, [vfIcon('folder-input'), 'Usar caminho local']);
      return el('div', { className: 'vf-ref-controls' }, [
        el('strong', { textContent: `${slot}:` }),
        pathInput,
        copyBtn,
      ]);
    });

    const activeDnaJob =
      vfState.dnaJob && Number(vfState.dnaJob.channel_id) === Number(channel.id)
        ? vfState.dnaJob
        : null;
    const isExtracting = Boolean(vfState.uploadingRefs || (activeDnaJob && isJobActive(activeDnaJob.status)));
    const hasExistingDna = Boolean(
      (channel.dna_markdown && channel.dna_markdown.trim())
      || (parsedCfgForMetrics && (parsedCfgForMetrics.metricas_ffmpeg || parsedCfgForMetrics.animation_style || parsedCfgForMetrics.ritmo))
    );

    const extractBtn = el('button', {
      type: 'button',
      className: 'button lime',
      disabled: Boolean(isExtracting || (!pendingFiles.length && !channel.refs_count)),
      onClick: () => handleUploadPendingRefsAndExtract(channel),
    }, [
      vfIcon(isExtracting ? 'loader-circle' : 'sparkles'),
      vfState.uploadingRefs
        ? 'Enviando vídeos...'
        : (isExtracting ? 'Extraindo DNA...' : 'Enviar & Extrair DNA'),
    ]);

    const refineTopBtn = hasExistingDna
      ? el('button', {
          type: 'button',
          className: 'button secondary',
          disabled: Boolean(isExtracting),
          onClick: async () => {
            refineTopBtn.disabled = true;
            try {
              const res = await apiJson(`/api/video-factory/channels/${channel.id}/dna/refine`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({}),
              });
              if (res.channel) {
                const idx = vfState.channels.findIndex((c) => Number(c.id) === Number(channel.id));
                if (idx >= 0) vfState.channels[idx] = res.channel;
              }
              notify('DNA refinado pelas Regras da Fábrica (sem reenviar vídeos).');
              drawFabricaCanais();
            } catch (error) {
              notify(`Falha ao refinar DNA: ${error.message}`);
              refineTopBtn.disabled = false;
            }
          },
        }, [vfIcon('shield-check'), 'Refinar DNA Atual (Regras da Fábrica)'])
      : null;

    const progressBox = activeDnaJob
      ? el('div', { className: 'progress-box vf-progress' }, [
          el('div', { className: 'progress-head' }, [
            el('span', { textContent: `${activeDnaJob.etapa || 'processando'} · ${activeDnaJob.mensagem || ''}` }),
            el('strong', { textContent: `${Math.round(Number(activeDnaJob.progresso || 0))}%` }),
          ]),
          el('div', { className: 'progress-track' }, [
            el('span', { style: `width:${Math.max(0, Math.min(100, Number(activeDnaJob.progresso || 0)))}%` }),
          ]),
          activeDnaJob.erro
            ? el('p', { className: 'vf-error-text', textContent: `Erro: ${activeDnaJob.erro}` })
            : null,
        ])
      : null;

    const refsPanel = el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Vídeos de Referência para DNA' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Sempre disponível: envie novos vídeos para atualizar o DNA de animação (forma, ritmo, câmera e legendas) ou refine o DNA atual pelas Regras da Fábrica.',
          }),
        ]),
        el('div', { className: 'vf-actions' }, [refineTopBtn, extractBtn]),
      ]),
      dropzone,
      pendingListEl,
      el('div', { className: 'vf-ref-saved-list' }, savedRows),
      el('details', { className: 'vf-ref-local-details' }, [
        el('summary', { textContent: 'Ou vincular por caminho local no PC (opcional)' }),
        el('div', { className: 'vf-ref-pending-list vf-ref-local-grid' }, localPathCards),
      ]),
      progressBox,
    ]);

    const formattedJson = (() => {
      try {
        return JSON.stringify(JSON.parse(channel.dna_config_json || '{}'), null, 2);
      } catch (_) {
        return channel.dna_config_json || '{}';
      }
    })();

    const mdTextarea = el('textarea', {
      className: 'vf-code-area',
      rows: '14',
      placeholder: '# DNA de Animação\nExtraia automaticamente a partir das referências ou escreva manualmente aqui...',
      value: channel.dna_markdown || '',
    });
    const jsonTextarea = el('textarea', {
      className: 'vf-code-area',
      rows: '14',
      placeholder: '{\n  "paleta_cores": {}\n}',
      value: formattedJson,
    });
    const saveDnaBtn = el('button', {
      type: 'button',
      className: 'button lime',
      onClick: () => handleSaveDna(channel.id, mdTextarea, jsonTextarea, saveDnaBtn),
    }, [vfIcon('save'), 'Salvar DNA']);

    const mdWrap = el('div', { className: vfState.dnaTab === 'markdown' ? '' : 'vf-hidden' }, [mdTextarea]);
    const jsonWrap = el('div', { className: vfState.dnaTab === 'json' ? '' : 'vf-hidden' }, [jsonTextarea]);
    const mdTabBtn = el('button', {
      type: 'button',
      className: `button ${vfState.dnaTab === 'markdown' ? 'lime' : 'secondary'}`,
    }, ['DNA_ANIMACAO.md']);
    const jsonTabBtn = el('button', {
      type: 'button',
      className: `button ${vfState.dnaTab === 'json' ? 'lime' : 'secondary'}`,
    }, ['dna_config.json']);

    const switchDnaTab = (tab) => {
      vfState.dnaTab = tab;
      mdWrap.classList.toggle('vf-hidden', tab !== 'markdown');
      jsonWrap.classList.toggle('vf-hidden', tab !== 'json');
      mdTabBtn.className = `button ${tab === 'markdown' ? 'lime' : 'secondary'}`;
      jsonTabBtn.className = `button ${tab === 'json' ? 'lime' : 'secondary'}`;
    };
    mdTabBtn.addEventListener('click', () => switchDnaTab('markdown'));
    jsonTabBtn.addEventListener('click', () => switchDnaTab('json'));

    const dnaEditorPanel = (() => {
      const parsedCfg = (() => {
        try {
          const obj = JSON.parse(channel.dna_config_json || '{}');
          return obj && typeof obj === 'object' ? obj : {};
        } catch (_) {
          return {};
        }
      })();
      const an = parsedCfg.animation_style || {};
      const tr = parsedCfg.transitions || {};
      const pc = parsedCfg.pacing || {};
      const cp = parsedCfg.captions || {};
      const notes = Array.isArray(parsedCfg.refinement_notes) ? parsedCfg.refinement_notes : [];

      const camLabelMap = {
        static: 'Estática',
        slow_ken_burns: 'Ken Burns suave',
        punch_in_emphasis: 'Punch-in de ênfase',
        dynamic_pan: 'Pan dinâmico',
      };
      const trLabelMap = {
        hard_cut: 'Corte seco',
        crossfade: 'Crossfade',
        zoom_punch: 'Zoom punch',
        whip: 'Whip pan',
      };
      const rhyLabelMap = {
        slow: 'Lento',
        medium: 'Moderado',
        fast: 'Rápido',
      };
      const capLabelMap = {
        keyword_color: 'Cor na palavra-chave',
        scale_pop: 'Pop de escala',
        box_highlight: 'Caixa de destaque',
        clean: 'Limpa',
      };

      const pillarsRow = el('div', { className: 'vf-dna-pillars' }, [
        el('div', { className: 'vf-dna-pillar' }, [
          el('span', { className: 'vf-dna-pillar-k', textContent: 'Animação / Câmera' }),
          el('strong', { textContent: an.camera_motion ? `${camLabelMap[an.camera_motion] || an.camera_motion} (${an.motion_energy || 'medium'})` : 'Não refinado' }),
        ]),
        el('div', { className: 'vf-dna-pillar' }, [
          el('span', { className: 'vf-dna-pillar-k', textContent: 'Transição' }),
          el('strong', { textContent: tr.primary ? `${trLabelMap[tr.primary] || tr.primary} (${tr.duration_ms ?? 0}ms)` : 'Não refinado' }),
        ]),
        el('div', { className: 'vf-dna-pillar' }, [
          el('span', { className: 'vf-dna-pillar-k', textContent: 'Ritmo' }),
          el('strong', { textContent: pc.rhythm_label ? `${rhyLabelMap[pc.rhythm_label] || pc.rhythm_label} · ${pc.cuts_per_min ?? 0} c/min` : 'Não refinado' }),
        ]),
        el('div', { className: 'vf-dna-pillar' }, [
          el('span', { className: 'vf-dna-pillar-k', textContent: 'Legenda' }),
          el('strong', { textContent: cp.emphasis_style ? `${capLabelMap[cp.emphasis_style] || cp.emphasis_style} · ${cp.position || 'bottom_safe'}` : 'Não refinado' }),
        ]),
        el('div', { className: 'vf-dna-pillar is-rule' }, [
          el('span', { className: 'vf-dna-pillar-k', textContent: 'Overlays Contextuais' }),
          el('strong', { textContent: 'HUD fixo desativado' }),
        ]),
      ]);

      // Resumo do DNA contínuo (100% dos quadros); ausente em DNAs extraídos antes desta versão
      const pacingM = parsedCfg.pacing_metrics || {};
      const cameraM = parsedCfg.camera_dna || {};
      const captionM = parsedCfg.caption_dna || {};
      const audioM = parsedCfg.audio_dna || {};
      const timelineM = Array.isArray(parsedCfg.timeline_breakdown) ? parsedCfg.timeline_breakdown : [];
      const motionLabelMap = { static: 'parada', zoom_punch: 'zoom', pan_track: 'pan', fast_motion: 'rápida' };
      const revealLabelMap = { word_by_word: 'Palavra a palavra', phrase: 'Por frase', full_line: 'Linha inteira' };
      const energyLabelMap = { low: 'baixa', medium: 'média', high: 'alta' };
      const metricPillar = (label, value) => el('div', { className: 'vf-dna-pillar' }, [
        el('span', { className: 'vf-dna-pillar-k', textContent: label }),
        el('strong', { textContent: value }),
      ]);
      const motionMix = Object.entries(cameraM.proportions || {})
        .filter(([, share]) => Number(share) >= 0.01)
        .sort((x, y) => y[1] - x[1])
        .map(([kind, share]) => `${motionLabelMap[kind] || kind} ${Math.round(share * 100)}%`)
        .join(' · ');
      const continuousItems = [];
      if (pacingM.avg_shot_len_s != null) {
        continuousItems.push(metricPillar(
          `Planos (${pacingM.frames_analyzed ?? 0} quadros lidos)`,
          `${pacingM.avg_shot_len_s}s em média · ${pacingM.hook_cuts_0_3s ?? 0} corte(s) em 3s`,
        ));
      }
      if (motionMix) continuousItems.push(metricPillar('Câmera medida', motionMix));
      if (audioM.silence_ratio != null) {
        const speech = audioM.wpm_mean ? `${Math.round(audioM.wpm_mean)} palavras/min · ` : '';
        continuousItems.push(metricPillar('Áudio', `${speech}${Math.round(audioM.silence_ratio * 100)}% de silêncio`));
      }
      if (captionM.reveal) continuousItems.push(metricPillar('Entrada da legenda', revealLabelMap[captionM.reveal] || captionM.reveal));
      if (timelineM.length > 1) {
        continuousItems.push(metricPillar(
          `Energia (${timelineM.length} planos)`,
          timelineM.slice(0, 6).map((part) => energyLabelMap[part.energy] || 'média').join(' → '),
        ));
      }
      const continuousRow = continuousItems.length ? el('div', { className: 'vf-dna-pillars' }, continuousItems) : null;

      const camQuick = el('select', { className: 'vf-dna-select', name: 'dna_camera_motion' }, [
        el('option', { value: 'static', selected: an.camera_motion === 'static', textContent: 'Estática' }),
        el('option', { value: 'slow_ken_burns', selected: !an.camera_motion || an.camera_motion === 'slow_ken_burns', textContent: 'Ken Burns suave' }),
        el('option', { value: 'punch_in_emphasis', selected: an.camera_motion === 'punch_in_emphasis', textContent: 'Punch-in de ênfase' }),
        el('option', { value: 'dynamic_pan', selected: an.camera_motion === 'dynamic_pan', textContent: 'Pan dinâmico' }),
      ]);
      const trQuick = el('select', { className: 'vf-dna-select', name: 'dna_transition_primary' }, [
        el('option', { value: 'hard_cut', selected: !tr.primary || tr.primary === 'hard_cut', textContent: 'Corte seco' }),
        el('option', { value: 'crossfade', selected: tr.primary === 'crossfade', textContent: 'Crossfade' }),
        el('option', { value: 'zoom_punch', selected: tr.primary === 'zoom_punch', textContent: 'Zoom punch' }),
        el('option', { value: 'whip', selected: tr.primary === 'whip', textContent: 'Whip pan' }),
      ]);
      const capQuick = el('select', { className: 'vf-dna-select', name: 'dna_caption_emphasis' }, [
        el('option', { value: 'keyword_color', selected: !cp.emphasis_style || cp.emphasis_style === 'keyword_color', textContent: 'Cor na palavra-chave' }),
        el('option', { value: 'scale_pop', selected: cp.emphasis_style === 'scale_pop', textContent: 'Pop de escala' }),
        el('option', { value: 'box_highlight', selected: cp.emphasis_style === 'box_highlight', textContent: 'Caixa de destaque' }),
        el('option', { value: 'clean', selected: cp.emphasis_style === 'clean', textContent: 'Limpa' }),
      ]);
      const rhyQuick = el('select', { className: 'vf-dna-select', name: 'dna_rhythm_label' }, [
        el('option', { value: '', selected: !pc.rhythm_label, textContent: 'Auto (FFprobe)' }),
        el('option', { value: 'slow', selected: pc.rhythm_label === 'slow', textContent: 'Lento (<5 c/min)' }),
        el('option', { value: 'medium', selected: pc.rhythm_label === 'medium', textContent: 'Moderado (5–12 c/min)' }),
        el('option', { value: 'fast', selected: pc.rhythm_label === 'fast', textContent: 'Rápido (>12 c/min)' }),
      ]);

      const refineBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        onClick: async () => {
          refineBtn.disabled = true;
          try {
            const overrides = {
              camera_motion: camQuick.value,
              transition_primary: trQuick.value,
              caption_emphasis: capQuick.value,
            };
            if (rhyQuick.value) overrides.rhythm_label = rhyQuick.value;
            const res = await apiJson(`/api/video-factory/channels/${channel.id}/dna/refine`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ overrides }),
            });
            if (res.channel) {
              const idx = vfState.channels.findIndex((c) => Number(c.id) === Number(channel.id));
              if (idx >= 0) vfState.channels[idx] = res.channel;
            }
            const n = Array.isArray(res.refinement_notes) ? res.refinement_notes.length : 0;
            notify(`DNA refinado pelas Regras da Fábrica${n ? ` (${n} ajuste(s))` : ''}.`);
            drawFabricaCanais();
          } catch (error) {
            notify(`Falha ao refinar DNA: ${error.message}`);
            refineBtn.disabled = false;
          }
        },
      }, [vfIcon('shield-check'), 'Refinar DNA (Regras da Fábrica)']);

      const quickBar = el('div', { className: 'vf-dna-quick-bar' }, [
        el('div', { className: 'vf-grid-4' }, [
          buildFormField('Movimento de Câmera', camQuick),
          buildFormField('Transição Padrão', trQuick),
          buildFormField('Estilo de Legenda', capQuick),
          buildFormField('Cadência / Ritmo', rhyQuick),
        ]),
        notes.length
          ? el('div', { className: 'vf-dna-notes' }, notes.map((n) => el('span', { textContent: `• ${n}` })))
          : null,
      ]);

      return el('section', { className: 'panel vf-panel' }, [
        el('div', { className: 'vf-panel-head' }, [
          el('div', {}, [
            el('h2', { textContent: 'Visualizador / Editor de DNA' }),
            el('p', { className: 'vf-muted', textContent: 'Sincronizado com DNA_ANIMACAO.md e dna_config.json na pasta do canal.' }),
          ]),
          el('div', { className: 'vf-actions' }, [refineBtn, mdTabBtn, jsonTabBtn, saveDnaBtn]),
        ]),
        pillarsRow,
        ...(continuousRow ? [continuousRow] : []),
        quickBar,
        mdWrap,
        jsonWrap,
      ]);
    })();

  async function handleSaveSocialAccounts(channelId, container, button) {
    const val = (name) => container.querySelector(`[name="${name}"]`)?.value?.trim() || '';
    const chk = (name) => Boolean(container.querySelector(`[name="${name}"]`)?.checked);
    const payload = {
      instagram: {
        enabled: chk('ig_enabled'),
        handle: val('ig_handle'),
        ig_user_id: val('ig_user_id'),
        access_token: val('ig_access_token'),
        public_media_base_url: val('ig_public_media_base_url'),
        share_to_feed: chk('ig_share_to_feed'),
      },
      facebook: {
        enabled: chk('fb_enabled'),
        page_name: val('fb_page_name'),
        page_id: val('fb_page_id'),
        access_token: val('fb_access_token'),
        public_media_base_url: val('fb_public_media_base_url'),
        publish_reels: chk('fb_publish_reels'),
        publish_long_videos: chk('fb_publish_long_videos'),
      },
      tiktok: {
        enabled: chk('tt_enabled'),
        handle: val('tt_handle'),
        access_token: val('tt_access_token'),
        post_mode: val('tt_post_mode') || 'inbox_draft',
        privacy_level: val('tt_privacy_level') || 'SELF_ONLY',
      },
      kwai: {
        enabled: chk('kw_enabled'),
        handle: val('kw_handle'),
        profile_url: val('kw_profile_url'),
        mode: val('kw_mode') || 'export_pack',
        webhook_url: val('kw_webhook_url'),
        webhook_secret: val('kw_webhook_secret'),
      },
    };
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/social-accounts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      vfState.channelSocial[channelId] = res;
      notify('Contas vinculadas salvas com sucesso (tokens protegidos).');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar contas vinculadas: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleCheckVoiceHealth(button) {
    if (button) button.disabled = true;
    try {
      const data = await apiJson('/api/video-factory/voice/health', { cache: 'no-store' });
      vfState.voiceHealth = data;
      notify(data.online ? `Servidor VoxCPM2 online (${data.url}).` : `Servidor VoxCPM2 offline (${data.url}).`);
      drawFabricaCanais();
    } catch (error) {
      notify(`Erro ao verificar servidor de voz: ${error.message}`);
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function handleSaveVoiceConfig(channelId, container, button) {
    const val = (name) => container.querySelector(`[name="${name}"]`)?.value?.trim() || '';
    const chk = (name) => Boolean(container.querySelector(`[name="${name}"]`)?.checked);
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/voice/config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          voice_id: val('voice_library_id'),
          provider: val('voice_provider') || 'edge_tts',
          ref_text: val('voice_ref_text'),
          style_prompt: val('voice_style_prompt'),
          lora_path: val('voice_lora_path'),
          cfg_value: Number(val('voice_cfg_value') || 2.0),
          inference_steps: Number(val('voice_inference_steps') || 10),
          fallback_to_edge: chk('voice_fallback_to_edge'),
        }),
      });
      vfState.channelVoice[channelId] = res.voice || res;
      notify('Configuração de voz local salva.');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar voz local: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleApplySavedVoiceToChannel(channelId, voiceId, button) {
    if (button) button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/voice/config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ voice_id: voiceId || '' }),
      });
      vfState.channelVoice[channelId] = res.voice || res;
      notify(voiceId ? `Voz "${res.voice?.voice_name || voiceId}" aplicada ao canal!` : 'Canal desconectado da biblioteca (usando voz própria do canal).');
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao aplicar voz da biblioteca: ${error.message}`);
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function handleSaveCurrentToVoiceLibrary(channelId, container, nameInput, button) {
    const voiceName = (nameInput.value || '').trim();
    if (!voiceName) {
      notify('Informe um nome para salvar esta voz na biblioteca (ex.: Minha Voz Principal).');
      return;
    }
    const val = (name) => container.querySelector(`[name="${name}"]`)?.value?.trim() || '';
    const chk = (name) => Boolean(container.querySelector(`[name="${name}"]`)?.checked);
    button.disabled = true;
    try {
      const created = await apiJson('/api/video-factory/voices', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: voiceName,
          from_channel_id: channelId,
          provider: val('voice_provider') || 'voxcpm2_http',
          ref_text: val('voice_ref_text'),
          style_prompt: val('voice_style_prompt'),
          lora_path: val('voice_lora_path'),
          cfg_value: Number(val('voice_cfg_value') || 2.0),
          inference_steps: Number(val('voice_inference_steps') || 10),
          fallback_to_edge: chk('voice_fallback_to_edge'),
        }),
      });
      vfState.savedVoices = Array.isArray(created.voices) ? created.voices : vfState.savedVoices;
      if (created.voice?.id) {
        await apiJson(`/api/video-factory/channels/${channelId}/voice/config`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ voice_id: created.voice.id }),
        });
      }
      nameInput.value = '';
      notify(`Voz "${voiceName}" salva na Biblioteca Global e vinculada ao canal!`);
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar voz na biblioteca: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleCreateLibraryVoice(formBox, button) {
    const val = (name) => formBox.querySelector(`[name="${name}"]`)?.value?.trim() || '';
    const fileInput = formBox.querySelector('input[type="file"]');
    const name = val('lib_voice_name');
    if (!name) {
      notify('Informe o nome da nova voz.');
      return;
    }
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Salvando...';
    try {
      let res;
      const file = fileInput?.files?.[0];
      if (file) {
        const fd = new FormData();
        fd.append('name', name);
        fd.append('provider', val('lib_voice_provider') || 'voxcpm2_http');
        fd.append('ref_text', val('lib_voice_ref_text'));
        fd.append('style_prompt', val('lib_voice_style_prompt'));
        fd.append('cfg_value', val('lib_voice_cfg') || '2.0');
        fd.append('inference_steps', val('lib_voice_steps') || '10');
        fd.append('file', file);
        res = await apiJson('/api/video-factory/voices', { method: 'POST', body: fd });
      } else {
        res = await apiJson('/api/video-factory/voices', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name,
            local_path: val('lib_voice_local_path'),
            provider: val('lib_voice_provider') || 'voxcpm2_http',
            ref_text: val('lib_voice_ref_text'),
            style_prompt: val('lib_voice_style_prompt'),
            cfg_value: Number(val('lib_voice_cfg') || 2.0),
            inference_steps: Number(val('lib_voice_steps') || 10),
          }),
        });
      }
      vfState.savedVoices = Array.isArray(res.voices) ? res.voices : vfState.savedVoices;
      notify(`Voz "${name}" cadastrada na Biblioteca Global!`);
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao cadastrar voz: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleTestSavedVoice(voiceItem, button) {
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Gerando...';
    try {
      const res = await apiJson(`/api/video-factory/voices/${encodeURIComponent(voiceItem.id)}/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      vfState.savedVoicePreviewUrl[voiceItem.id] = res.audio_url;
      notify(`Teste da voz "${voiceItem.name}" pronto (${Number(res.duration_sec || 0).toFixed(1)}s)!`);
      drawFabricaCanais();
    } catch (error) {
      notify(`Falha ao testar voz "${voiceItem.name}": ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleDeleteSavedVoice(voiceItem) {
    if (!window.confirm(`Excluir a voz "${voiceItem.name}" da Biblioteca Global?`)) return;
    try {
      const res = await apiJson(`/api/video-factory/voices/${encodeURIComponent(voiceItem.id)}/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      vfState.savedVoices = Array.isArray(res.voices) ? res.voices : [];
      notify(`Voz "${voiceItem.name}" removida da biblioteca.`);
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao excluir voz: ${error.message}`);
    }
  }

  async function handleUploadVoiceRefFile(channelId, fileInput, button) {
    const file = fileInput.files?.[0];
    if (!file) {
      notify('Selecione um arquivo de áudio (.wav/.mp3) para referência de voz.');
      return;
    }
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Convertendo 48 kHz...';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiJson(`/api/video-factory/channels/${channelId}/voice/upload-ref`, {
        method: 'POST',
        body: fd,
      });
      vfState.channelVoice[channelId] = res.voice || vfState.channelVoice[channelId];
      notify(`Amostra de voz salva em 48 kHz mono (${Number(res.audio_info?.duration_sec || 0).toFixed(1)}s).`);
      await loadChannels(true);
    } catch (error) {
      notify(`Falha ao enviar áudio de referência: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleCopyLocalVoiceRef(channelId, pathInput, button) {
    const localPath = (pathInput.value || '').trim();
    if (!localPath) {
      notify('Informe o caminho local do arquivo de voz.');
      return;
    }
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/voice/upload-ref`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ local_path: localPath }),
      });
      vfState.channelVoice[channelId] = res.voice || vfState.channelVoice[channelId];
      pathInput.value = '';
      notify(`Amostra de voz normalizada em 48 kHz mono (${Number(res.audio_info?.duration_sec || 0).toFixed(1)}s).`);
      await loadChannels(true);
    } catch (error) {
      notify(`Falha ao copiar áudio de referência: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleTestClonedVoice(channelId, sampleInput, button) {
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Sintetizando...';
    try {
      const res = await apiJson(`/api/video-factory/channels/${channelId}/voice/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: (sampleInput.value || '').trim() }),
      });
      vfState.voicePreviewUrl[channelId] = res.audio_url;
      notify(
        res.fallback_used
          ? `Teste gerado via fallback Edge-TTS (${Number(res.duration_sec || 0).toFixed(1)}s).`
          : `Teste de voz (${res.provider_used}) gerado (${Number(res.duration_sec || 0).toFixed(1)}s).`
      );
      drawFabricaCanais();
    } catch (error) {
      notify(`Falha ao testar voz clonada: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleVoiceServerAction(action, button) {
    const labels = { start: 'Ligando...', stop: 'Desligando...', restart: 'Reiniciando...' };
    if (button) {
      button.disabled = true;
      button.dataset.origText = button.textContent;
      button.textContent = labels[action] || 'Aguarde...';
    }
    try {
      const res = await apiJson(`/api/video-factory/voice/server/${action}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      if (res.health) {
        vfState.voiceHealth = res.health;
      } else {
        vfState.voiceHealth = await apiJson('/api/video-factory/voice/health');
      }
      notify(res.message || `Ação "${action}" concluída no servidor VoxCPM2.`);
      drawFabricaCanais();
    } catch (error) {
      notify(`Falha ao ${action === 'start' ? 'ligar' : action === 'stop' ? 'desligar' : 'reiniciar'} VoxCPM2: ${error.message}`);
    } finally {
      if (button) {
        button.disabled = false;
        if (button.dataset.origText) button.textContent = button.dataset.origText;
      }
    }
  }

  function formatVoiceHealthBadge(health) {
    if (!health || !health.online) {
      return { text: 'VoxCPM2: Offline', cls: 'vf-badge-muted' };
    }
    const state = String(health.state || 'idle');
    const elapsed = Number(health.elapsed_sec || 0).toFixed(1);
    if (state === 'loading_model') {
      return { text: `VoxCPM2: Carregando modelo (${elapsed}s)...`, cls: 'vf-badge-warn' };
    }
    if (state === 'synthesizing' || health.busy) {
      return { text: `VoxCPM2: Processando voz (${elapsed}s)...`, cls: 'vf-badge-warn' };
    }
    const dev = health.device ? ` · ${health.device}` : '';
    return {
      text: `VoxCPM2: Online · Pronto${health.mock ? ' (Mock)' : dev}`,
      cls: 'vf-badge-ok',
    };
  }

  function renderVoiceClonePanel(channel) {
    const voice = vfState.channelVoice[channel.id] || {
      provider: channel.voice_summary?.provider || 'edge_tts',
      ref_text: '',
      style_prompt: '',
      lora_path: '',
      cfg_value: 2.0,
      inference_steps: 10,
      fallback_to_edge: true,
      has_voice_ref: Boolean(channel.voice_summary?.has_voice_ref),
    };
    const health = vfState.voiceHealth || { online: false, url: 'http://127.0.0.1:8095' };
    const previewUrl =
      vfState.voicePreviewUrl[channel.id] ||
      (voice.has_voice_preview ? `/api/video-factory/channels/${channel.id}/voice/audio?kind=preview` : '');

    const checkBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-check': 'true',
      onClick: () => handleCheckVoiceHealth(checkBtn),
    }, [vfIcon('activity'), 'Verificar']);

    const startVoxBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-server-start': 'true',
      disabled: Boolean(health.online),
      onClick: () => handleVoiceServerAction('start', startVoxBtn),
    }, [vfIcon('play'), 'Ligar']);

    const restartVoxBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-server-restart': 'true',
      onClick: () => handleVoiceServerAction('restart', restartVoxBtn),
    }, [vfIcon('refresh-cw'), 'Reiniciar']);

    const stopVoxBtn = el('button', {
      type: 'button',
      className: 'button danger',
      'data-vf-voice-server-stop': 'true',
      disabled: !health.online,
      onClick: () => handleVoiceServerAction('stop', stopVoxBtn),
    }, [vfIcon('square'), 'Desligar']);

    const healthBadge = formatVoiceHealthBadge(health);
    const voxLogs = Array.isArray(health.recent_logs) ? health.recent_logs : [];
    const lastStatsText = health.last_finished_at
      ? `Última síntese concluída às ${health.last_finished_at}: ${Number(health.last_audio_sec || 0).toFixed(1)}s de voz gerados em ${Number(health.last_duration_sec || 0).toFixed(1)}s.`
      : (health.online
          ? 'Servidor aguardando requisições. Ao clicar em Testar ou gerar vídeo, o status mudará para Processando e depois Pronto.'
          : 'Servidor desligado. Clique em "Ligar" acima (ou use a Torre de Controle → Serviços → VoxCPM2).');

    const panel = el('section', { className: 'panel vf-panel', 'data-vf-voice-panel': 'true' });

    const saveVoiceBtn = el('button', {
      type: 'button',
      className: 'button lime',
      'data-vf-voice-save': 'true',
      onClick: () => handleSaveVoiceConfig(channel.id, panel, saveVoiceBtn),
    }, [vfIcon('save'), 'Salvar Voz']);

    const refFileInput = el('input', {
      type: 'file',
      accept: '.wav,.mp3,.ogg,.flac,.m4a,audio/*',
      className: 'vf-file-input',
    });
    const uploadRefBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      onClick: () => handleUploadVoiceRefFile(channel.id, refFileInput, uploadRefBtn),
    }, [vfIcon('upload'), 'Enviar voice_ref.wav']);

    const refPathInput = el('input', {
      type: 'text',
      className: 'vf-input-compact',
      'data-vf-voice-ref-path': 'true',
      placeholder: 'C:\\caminho\\para\\minha_voz_limpa.wav',
    });
    const copyRefBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-ref-copy': 'true',
      onClick: () => handleCopyLocalVoiceRef(channel.id, refPathInput, copyRefBtn),
    }, [vfIcon('folder-input'), 'Usar caminho local']);

    const testTextInput = el('input', {
      type: 'text',
      className: 'vf-input-compact',
      placeholder: 'Texto de teste opcional para ouvir a voz clonada...',
      value: `Teste de voz do canal ${channel.nome}.`,
    });
    const testBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-test': 'true',
      onClick: () => handleTestClonedVoice(channel.id, testTextInput, testBtn),
    }, [vfIcon('volume-2'), 'Testar Voz Clonada']);

    const savedVoices = Array.isArray(vfState.savedVoices) ? vfState.savedVoices : [];
    const activeVoiceId = voice.voice_id || '';

    const librarySelect = el('select', {
      name: 'voice_library_id',
      'data-vf-voice-library-select': 'true',
    }, [
      el('option', { value: '', selected: !activeVoiceId, textContent: '— Configuração manual só deste canal —' }),
      ...savedVoices.map((sv) =>
        el('option', {
          value: sv.id,
          selected: activeVoiceId === sv.id,
          textContent: `${sv.name} (${sv.provider}${sv.duration_sec ? ` · ${Number(sv.duration_sec).toFixed(1)}s` : ''})`,
        })
      ),
    ]);
    const applyLibBtn = el('button', {
      type: 'button',
      className: 'button lime',
      'data-vf-voice-apply': 'true',
      onClick: () => handleApplySavedVoiceToChannel(channel.id, librarySelect.value, applyLibBtn),
    }, [vfIcon('check'), 'Usar voz selecionada']);

    const quickSaveNameInput = el('input', {
      type: 'text',
      className: 'vf-input-compact',
      'data-vf-voice-save-lib-name': 'true',
      placeholder: 'Nome para salvar na biblioteca (ex.: Minha Voz Principal)',
    });
    const quickSaveLibBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-voice-save-lib-btn': 'true',
      onClick: () => handleSaveCurrentToVoiceLibrary(channel.id, panel, quickSaveNameInput, quickSaveLibBtn),
    }, [vfIcon('bookmark-plus'), 'Salvar configuração atual na Biblioteca']);

    const newVoiceBox = el('div', { className: 'vf-form', style: 'margin-top: 10px;' });
    const createLibVoiceBtn = el('button', {
      type: 'button',
      className: 'button lime',
      onClick: () => handleCreateLibraryVoice(newVoiceBox, createLibVoiceBtn),
    }, [vfIcon('plus'), 'Salvar nova voz na Biblioteca']);
    newVoiceBox.append(
      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Nome da voz *', el('input', { type: 'text', name: 'lib_voice_name', placeholder: 'Ex.: Gabriel Documentário' })),
        buildFormField('Motor', el('select', { name: 'lib_voice_provider' }, [
          el('option', { value: 'voxcpm2_http', selected: true, textContent: 'VoxCPM2 Local (HTTP :8095)' }),
          el('option', { value: 'voxcpm2_cli', textContent: 'VoxCPM2 Local (CLI)' }),
          el('option', { value: 'edge_tts', textContent: 'Edge-TTS' }),
        ])),
        buildFormField('Prompt de estilo (opcional)', el('input', { type: 'text', name: 'lib_voice_style_prompt', placeholder: 'Ex.: tom natural e firme' })),
      ]),
      buildFormField('Transcrição exata falada no áudio (ref_text — ativa Ultimate Cloning)', el('input', { type: 'text', name: 'lib_voice_ref_text', placeholder: 'Digite exatamente a frase gravada no arquivo de voz...' })),
      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Arquivo de voz (.wav, .mp3, .m4a)', el('input', { type: 'file', accept: '.wav,.mp3,.ogg,.flac,.m4a,audio/*', className: 'vf-file-input' })),
        buildFormField('Ou caminho local no PC', el('input', { type: 'text', name: 'lib_voice_local_path', placeholder: 'C:\\caminho\\para\\minha_voz.wav' })),
      ]),
      el('div', { className: 'vf-actions' }, [createLibVoiceBtn])
    );

    const savedListBlock = savedVoices.length
      ? el('div', { className: 'vf-asset-list', 'data-vf-saved-voices-list': 'true' }, savedVoices.map((sv) => {
          const isCurrent = activeVoiceId === sv.id;
          const prevUrl = vfState.savedVoicePreviewUrl[sv.id] || sv.preview_audio_url;
          const useBtn = el('button', {
            type: 'button',
            className: `button ${isCurrent ? 'lime' : 'secondary'}`,
            onClick: () => handleApplySavedVoiceToChannel(channel.id, sv.id, useBtn),
          }, [vfIcon('check'), isCurrent ? 'Em uso neste canal' : 'Usar']);
          const testSavedBtn = el('button', {
            type: 'button',
            className: 'button secondary',
            onClick: () => handleTestSavedVoice(sv, testSavedBtn),
          }, [vfIcon('volume-2'), 'Testar']);
          const delBtn = el('button', {
            type: 'button',
            className: 'button danger',
            onClick: () => handleDeleteSavedVoice(sv),
          }, [vfIcon('trash-2'), 'Excluir']);
          return el('div', { className: 'vf-scene-card' }, [
            el('div', { className: 'vf-scene-head' }, [
              el('div', { className: 'vf-actions' }, [
                el('strong', { textContent: sv.name }),
                el('span', { className: `vf-badge ${sv.has_ref ? 'vf-badge-ok' : 'vf-badge-muted'}`, textContent: sv.has_ref ? `${Number(sv.duration_sec || 0).toFixed(1)}s · 48kHz` : 'Sem áudio' }),
                isCurrent ? el('span', { className: 'vf-badge vf-badge-ok', textContent: 'Ativa' }) : null,
              ]),
              el('div', { className: 'vf-actions' }, [useBtn, testSavedBtn, delBtn]),
            ]),
            sv.ref_text ? el('small', { className: 'vf-help', textContent: `Transcrição: "${sv.ref_text}"` }) : null,
            prevUrl
              ? el('audio', { controls: 'true', preload: 'none', src: prevUrl })
              : (sv.ref_audio_url ? el('audio', { controls: 'true', preload: 'none', src: sv.ref_audio_url }) : null),
          ]);
        }))
      : el('p', { className: 'vf-muted', textContent: 'Nenhuma voz salva na biblioteca ainda. Salve a voz atual acima ou cadastre uma nova abaixo — depois basta escolher na lista!' });

    panel.append(
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Voz & Clonagem Local (Biblioteca de Vozes + VoxCPM2)' }),
          el('p', {
            className: 'vf-muted',
            textContent: `Cadastre sua voz 1 única vez na Biblioteca Global e reutilize em qualquer canal ou vídeo sem precisar subir arquivo de novo (${health.url || 'http://127.0.0.1:8095'}).`,
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
          el('span', {
            className: `vf-badge ${healthBadge.cls}`,
            'data-vf-voice-health-badge': 'true',
            textContent: healthBadge.text,
          }),
          startVoxBtn,
          restartVoxBtn,
          stopVoxBtn,
          checkBtn,
          saveVoiceBtn,
        ]),
      ]),
      el('div', { className: 'vf-form' }, [
        el('div', { className: 'vf-asset-box' }, [
          el('div', { className: 'vf-ref-head' }, [
            el('strong', { textContent: 'Status & Logs do Servidor VoxCPM2' }),
            el('span', { className: 'vf-help', textContent: lastStatsText }),
          ]),
          el('details', {}, [
            el('summary', { className: 'vf-field-label', textContent: `Ver logs em tempo real do VoxCPM2 (${voxLogs.length} linha(s))` }),
            el('pre', {
              className: 'vf-code-area vf-code-small',
              style: 'margin-top: 8px; max-height: 180px; overflow: auto; white-space: pre-wrap;',
              textContent: voxLogs.length ? voxLogs.join('\n') : 'Nenhum log capturado ainda. Clique em "Verificar" ou "Ligar".',
            }),
          ]),
        ]),
        el('div', { className: 'vf-asset-box' }, [
          el('div', { className: 'vf-ref-head' }, [
            el('strong', { textContent: `Biblioteca Global de Vozes Salvas (${savedVoices.length})` }),
            activeVoiceId
              ? el('span', { className: 'vf-badge vf-badge-ok', textContent: `Usando: ${voice.voice_name || activeVoiceId}` })
              : el('span', { className: 'vf-badge vf-badge-muted', textContent: 'Sem voz da biblioteca vinculada' }),
          ]),
          el('div', { className: 'vf-ref-controls' }, [librarySelect, applyLibBtn]),
          el('div', { className: 'vf-ref-controls' }, [quickSaveNameInput, quickSaveLibBtn]),
          savedListBlock,
          el('details', {}, [
            el('summary', { className: 'vf-field-label', textContent: '+ Cadastrar nova voz direto na Biblioteca Global' }),
            newVoiceBox,
          ]),
        ]),
        el('div', { className: 'vf-grid-3' }, [
          buildFormField('Motor de narração', el('select', { name: 'voice_provider' }, [
            el('option', { value: 'edge_tts', selected: voice.provider === 'edge_tts', textContent: 'Edge-TTS (padrão nuvem)' }),
            el('option', { value: 'voxcpm2_http', selected: voice.provider === 'voxcpm2_http', textContent: 'VoxCPM2 Local (HTTP :8095)' }),
            el('option', { value: 'voxcpm2_cli', selected: voice.provider === 'voxcpm2_cli', textContent: 'VoxCPM2 Local (CLI externo)' }),
          ])),
          buildFormField('CFG Value (fidelidade)', el('input', { type: 'number', name: 'voice_cfg_value', step: '0.1', min: '0.5', max: '6.0', value: String(voice.cfg_value ?? 2.0) })),
          buildFormField('Inference Steps', el('input', { type: 'number', name: 'voice_inference_steps', min: '2', max: '50', value: String(voice.inference_steps ?? 10) })),
        ]),
        el('div', { className: 'vf-grid-3' }, [
          buildFormField('Transcrição da amostra (ref_text)', el('input', { type: 'text', name: 'voice_ref_text', value: voice.ref_text || '', placeholder: 'Texto exato falado em voice_ref.wav' })),
          buildFormField('Prompt de estilo (style_prompt)', el('input', { type: 'text', name: 'voice_style_prompt', value: voice.style_prompt || '', placeholder: 'Ex.: voz grave, narrativa investigativa' })),
          buildFormField('Caminho LoRA (opcional)', el('input', { type: 'text', name: 'voice_lora_path', value: voice.lora_path || '', placeholder: 'C:\\modelos\\minha_lora' })),
        ]),
        el('div', { className: 'vf-checks-row' }, [
          buildCheckboxField('voice_fallback_to_edge', 'Fallback automático para Edge-TTS se o servidor VoxCPM2 estiver offline', voice.fallback_to_edge !== false),
        ]),
        el('div', { className: 'vf-asset-box' }, [
          el('div', { className: 'vf-ref-head' }, [
            el('strong', { textContent: 'Amostra de Voz de Referência (voice_ref.wav · 48 kHz mono)' }),
            el('span', {
              className: `vf-badge ${voice.has_voice_ref ? 'vf-badge-ok' : 'vf-badge-muted'}`,
              'data-vf-voice-ref-badge': 'true',
              textContent: voice.has_voice_ref ? `Pronta · ${formatBytes(voice.voice_ref_size_bytes)}` : 'Não enviada',
            }),
          ]),
          el('div', { className: 'vf-ref-controls' }, [refFileInput, uploadRefBtn]),
          el('div', { className: 'vf-ref-controls' }, [refPathInput, copyRefBtn]),
          voice.has_voice_ref
            ? el('div', { className: 'vf-voice-audio-row' }, [
                el('span', { className: 'vf-help', textContent: 'Referência atual:' }),
                el('audio', {
                  controls: 'true',
                  preload: 'none',
                  'data-vf-voice-ref-player': 'true',
                  src: `/api/video-factory/channels/${channel.id}/voice/audio?kind=ref`,
                }),
              ])
            : null,
        ]),
        el('div', { className: 'vf-ref-controls' }, [testTextInput, testBtn]),
        previewUrl
          ? el('div', { className: 'vf-voice-audio-row' }, [
              el('span', { className: 'vf-help', textContent: 'Preview da voz sintetizada:' }),
              el('audio', {
                controls: 'true',
                preload: 'metadata',
                'data-vf-voice-preview-player': 'true',
                src: previewUrl,
              }),
            ])
          : null,
      ])
    );

    return panel;
  }

  function renderLinkedAccountsPanel(channel) {
    const social = vfState.channelSocial[channel.id] || {
      youtube: { connected: Boolean(channel.youtube_connected), has_client_secret: Boolean(channel.has_client_secret) },
      instagram: { enabled: false, handle: '', ig_user_id: '', has_token: false, public_media_base_url: '', share_to_feed: true },
      facebook: { enabled: false, page_name: '', page_id: '', has_token: false, public_media_base_url: '', publish_reels: true, publish_long_videos: true },
      tiktok: { enabled: false, handle: '', has_token: false, post_mode: 'inbox_draft', privacy_level: 'SELF_ONLY' },
      kwai: { enabled: false, handle: '', profile_url: '', mode: 'export_pack', webhook_url: '', has_webhook_secret: false },
      summary: channel.social_summary || {},
    };
    const ig = social.instagram || {};
    const fb = social.facebook || {};
    const tt = social.tiktok || {};
    const kw = social.kwai || {};

    const ytBadge = channel.youtube_connected
      ? { text: 'YouTube conectado', cls: 'vf-badge-ok' }
      : channel.has_client_secret
        ? { text: 'client_secret.json carregado · Aguardando OAuth', cls: 'vf-badge-warn' }
        : { text: 'Não configurado', cls: 'vf-badge-muted' };

    const secretFileInput = el('input', { type: 'file', accept: '.json,application/json', className: 'vf-file-input' });
    const secretJsonArea = el('textarea', {
      className: 'vf-code-area vf-code-small',
      rows: '4',
      placeholder: 'Opcional: cole aqui o conteúdo de client_secret.json se preferir não selecionar arquivo.',
    });
    const saveSecretBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      onClick: () => handleUploadYoutubeSecret(channel.id, secretFileInput, secretJsonArea, saveSecretBtn),
    }, [vfIcon('key-round'), 'Salvar client_secret.json']);

    const connectYtBtn = el('button', {
      type: 'button',
      className: 'button lime',
      disabled: !channel.has_client_secret,
      onClick: () => handleConnectYoutube(channel.id, connectYtBtn),
    }, [vfIcon('youtube'), channel.youtube_connected ? 'Reconectar YouTube' : 'Conectar YouTube']);

    const panel = el('section', { className: 'panel vf-panel', 'data-vf-social-panel': 'true' });

    const saveSocialBtn = el('button', {
      type: 'button',
      className: 'button lime',
      'data-vf-social-save': 'true',
      onClick: () => handleSaveSocialAccounts(channel.id, panel, saveSocialBtn),
    }, [vfIcon('save'), 'Salvar Contas Vinculadas']);

    const panes = {
      youtube: el('div', { className: `vf-social-pane ${vfState.socialTab === 'youtube' ? '' : 'vf-hidden'}` }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: 'YouTube OAuth individual do canal' }),
          el('div', { className: 'vf-actions' }, [
            el('span', { className: `vf-badge ${ytBadge.cls}`, textContent: ytBadge.text }),
            connectYtBtn,
          ]),
        ]),
        el('div', { className: 'vf-ref-controls' }, [secretFileInput, saveSecretBtn]),
        secretJsonArea,
      ]),
      instagram: el('div', { className: `vf-social-pane ${vfState.socialTab === 'instagram' ? '' : 'vf-hidden'}` }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: 'Instagram Reels (Meta Graph API oficial)' }),
          el('span', {
            className: `vf-badge ${ig.has_token ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            'data-vf-ig-token-badge': 'true',
            textContent: ig.has_token ? 'Token salvo (oculto)' : 'Sem token',
          }),
        ]),
        el('div', { className: 'vf-checks-row' }, [
          buildCheckboxField('ig_enabled', 'Ativar Instagram Reels neste canal', ig.enabled),
          buildCheckboxField('ig_share_to_feed', 'Compartilhar Reel no Feed', ig.share_to_feed !== false),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('@handle do Instagram', el('input', { type: 'text', name: 'ig_handle', value: ig.handle || '', placeholder: '@seucanal' })),
          buildFormField('IG User ID (Business/Creator)', el('input', { type: 'text', name: 'ig_user_id', value: ig.ig_user_id || '', placeholder: '17841400000000000' })),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Access Token (deixe em branco para manter o salvo)', el('input', { type: 'password', name: 'ig_access_token', value: '', placeholder: ig.has_token ? '•••••••• (salvo)' : 'EAAG...' })),
          buildFormField('URL Pública HTTPS (Cloudflare Tunnel / Domínio)', el('input', { type: 'text', name: 'ig_public_media_base_url', value: ig.public_media_base_url || '', placeholder: 'https://seu-tunel.trycloudflare.com' })),
        ]),
      ]),
      facebook: el('div', { className: `vf-social-pane ${vfState.socialTab === 'facebook' ? '' : 'vf-hidden'}` }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: 'Facebook Página (Reels 9:16 e Vídeos Longos 16:9)' }),
          el('span', {
            className: `vf-badge ${fb.has_token ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            'data-vf-fb-token-badge': 'true',
            textContent: fb.has_token ? 'Token salvo (oculto)' : 'Sem token',
          }),
        ]),
        el('div', { className: 'vf-checks-row' }, [
          buildCheckboxField('fb_enabled', 'Ativar Página do Facebook neste canal', fb.enabled),
          buildCheckboxField('fb_publish_reels', 'Publicar Reels (9:16)', fb.publish_reels !== false),
          buildCheckboxField('fb_publish_long_videos', 'Publicar Vídeos Longos (16:9)', fb.publish_long_videos !== false),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Nome da Página', el('input', { type: 'text', name: 'fb_page_name', value: fb.page_name || '', placeholder: 'Página Oficial do Canal' })),
          buildFormField('Page ID', el('input', { type: 'text', name: 'fb_page_id', value: fb.page_id || '', placeholder: '109876543210' })),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Page Access Token (vazio mantém o salvo)', el('input', { type: 'password', name: 'fb_access_token', value: '', placeholder: fb.has_token ? '•••••••• (salvo)' : 'EAAG...' })),
          buildFormField('URL Pública HTTPS', el('input', { type: 'text', name: 'fb_public_media_base_url', value: fb.public_media_base_url || '', placeholder: 'https://seu-tunel.trycloudflare.com' })),
        ]),
      ]),
      tiktok: el('div', { className: `vf-social-pane ${vfState.socialTab === 'tiktok' ? '' : 'vf-hidden'}` }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: 'TikTok Content Posting API v2 (FILE_UPLOAD direto)' }),
          el('span', {
            className: `vf-badge ${tt.has_token ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            'data-vf-tt-token-badge': 'true',
            textContent: tt.has_token ? 'Token salvo (oculto)' : 'Sem token',
          }),
        ]),
        el('div', { className: 'vf-checks-row' }, [
          buildCheckboxField('tt_enabled', 'Ativar TikTok neste canal', tt.enabled),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('@handle TikTok', el('input', { type: 'text', name: 'tt_handle', value: tt.handle || '', placeholder: '@seucanal' })),
          buildFormField('Access Token OAuth (vazio mantém o salvo)', el('input', { type: 'password', name: 'tt_access_token', value: '', placeholder: tt.has_token ? '•••••••• (salvo)' : 'act.xxxx' })),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Modo de envio', el('select', { name: 'tt_post_mode' }, [
            el('option', { value: 'inbox_draft', selected: (tt.post_mode || 'inbox_draft') === 'inbox_draft', textContent: 'Enviar para Rascunhos (Inbox — sem auditoria)' }),
            el('option', { value: 'direct', selected: tt.post_mode === 'direct', textContent: 'Publicação Direta (Direct Post)' }),
          ])),
          buildFormField('Privacidade (Direct Post)', el('select', { name: 'tt_privacy_level' }, [
            el('option', { value: 'SELF_ONLY', selected: (tt.privacy_level || 'SELF_ONLY') === 'SELF_ONLY', textContent: 'Privado (SELF_ONLY)' }),
            el('option', { value: 'MUTUAL_FOLLOW_FRIENDS', selected: tt.privacy_level === 'MUTUAL_FOLLOW_FRIENDS', textContent: 'Amigos (MUTUAL_FOLLOW_FRIENDS)' }),
            el('option', { value: 'PUBLIC_TO_EVERYONE', selected: tt.privacy_level === 'PUBLIC_TO_EVERYONE', textContent: 'Público (PUBLIC_TO_EVERYONE)' }),
          ])),
        ]),
      ]),
      kwai: el('div', { className: `vf-social-pane ${vfState.socialTab === 'kwai' ? '' : 'vf-hidden'}` }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: 'Kwai (Pacote Pronto para Kwai Studio ou Webhook)' }),
          el('span', { className: `vf-badge ${kw.enabled ? 'vf-badge-ok' : 'vf-badge-muted'}`, textContent: kw.enabled ? 'Ativo' : 'Inativo' }),
        ]),
        el('p', {
          className: 'vf-muted',
          textContent: 'Nota: o Kwai não disponibiliza API pública aberta de upload para criadores independentes. A Fábrica exporta automaticamente video.mp4 + capa vertical + legenda_kwai.txt em exports/kwai/ e suporta disparo via webhook externo (ex.: n8n/Make).',
        }),
        el('div', { className: 'vf-checks-row' }, [
          buildCheckboxField('kw_enabled', 'Ativar Kwai neste canal', kw.enabled),
        ]),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('@handle Kwai', el('input', { type: 'text', name: 'kw_handle', value: kw.handle || '', placeholder: '@seucanal' })),
          buildFormField('URL do perfil Kwai', el('input', { type: 'text', name: 'kw_profile_url', value: kw.profile_url || '', placeholder: 'https://www.kwai.com/@seucanal' })),
        ]),
        el('div', { className: 'vf-grid-3' }, [
          buildFormField('Modo Kwai', el('select', { name: 'kw_mode' }, [
            el('option', { value: 'export_pack', selected: (kw.mode || 'export_pack') === 'export_pack', textContent: 'Pacote Pronto para Kwai Studio' }),
            el('option', { value: 'webhook', selected: kw.mode === 'webhook', textContent: 'Webhook externo (n8n / Make)' }),
          ])),
          buildFormField('Webhook URL (opcional)', el('input', { type: 'text', name: 'kw_webhook_url', value: kw.webhook_url || '', placeholder: 'https://n8n.seudominio.com/webhook/kwai' })),
          buildFormField('Webhook Secret (vazio mantém o salvo)', el('input', { type: 'password', name: 'kw_webhook_secret', value: '', placeholder: kw.has_webhook_secret ? '•••••••• (salvo)' : 'segredo-hmac' })),
        ]),
      ]),
    };

    const tabLabels = [
      { key: 'youtube', label: 'YouTube' },
      { key: 'instagram', label: 'Instagram Reels' },
      { key: 'facebook', label: 'Facebook Página' },
      { key: 'tiktok', label: 'TikTok' },
      { key: 'kwai', label: 'Kwai' },
    ];
    const tabButtons = {};
    const switchSocialTab = (tabKey) => {
      vfState.socialTab = tabKey;
      Object.entries(panes).forEach(([k, node]) => node.classList.toggle('vf-hidden', k !== tabKey));
      Object.entries(tabButtons).forEach(([k, btn]) => {
        btn.className = `button ${k === tabKey ? 'lime' : 'secondary'}`;
      });
    };

    const tabsRow = el('div', { className: 'vf-social-tabs' }, tabLabels.map(({ key, label }) => {
      const btn = el('button', {
        type: 'button',
        className: `button ${vfState.socialTab === key ? 'lime' : 'secondary'}`,
        'data-vf-social-tab': key,
        onClick: () => switchSocialTab(key),
      }, [label]);
      tabButtons[key] = btn;
      return btn;
    }));

    panel.append(
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Contas Vinculadas do Canal (YouTube + Instagram + Facebook + TikTok + Kwai)' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Todas as redes desta marca ficam vinculadas ao mesmo perfil do canal. Tokens são salvos em social_accounts.json e nunca retornados em texto claro.',
          }),
        ]),
        saveSocialBtn,
      ]),
      tabsRow,
      panes.youtube,
      panes.instagram,
      panes.facebook,
      panes.tiktok,
      panes.kwai
    );

    return panel;
  }

    return [
      refsPanel,
      dnaEditorPanel,
      renderChannelLibraryPanel(channel),
      renderVoiceClonePanel(channel),
      renderLinkedAccountsPanel(channel),
    ];
  }

  function drawFabricaCanais() {
    const appView = document.querySelector('#app-view');
    if (!appView) return;

    const root = el('div', { className: 'view-card active vf-view' });

    root.appendChild(
      el('div', { className: 'page-header' }, [
        el('div', {}, [
          el('span', { className: 'eyebrow', textContent: 'Fábrica de vídeos / canais & dna' }),
          el('h1', { textContent: 'Canais Multi-Canal & DNA de Animação' }),
          el('p', { textContent: 'Gerencie canais independentes, presets visuais/shaders, biblioteca de B-rolls/BGM, DNA visual, cota e OAuth do YouTube.' }),
        ]),
        el('div', { className: 'header-actions' }, [
          el('button', {
            type: 'button',
            className: 'button secondary',
            onClick: () => loadChannels(true),
          }, [vfIcon('refresh-cw'), 'Atualizar']),
          el('button', {
            type: 'button',
            className: 'button lime',
            onClick: () => {
              vfState.isCreating = true;
              drawFabricaCanais();
            },
          }, [vfIcon('plus'), 'Novo canal']),
        ]),
      ])
    );

    const listItems = vfState.channels.map((ch) => {
      const selected = !vfState.isCreating && Number(ch.id) === Number(vfState.selectedChannelId);
      const summary = ch.social_summary || { youtube: Boolean(ch.youtube_connected) };
      const miniBadges = el(
        'div',
        { className: 'vf-mini-badges', 'data-vf-channel-badges': String(ch.id) },
        ['youtube', 'instagram', 'facebook', 'tiktok', 'kwai'].map((netKey) => {
          const isOn = Boolean(summary[netKey]);
          return el('span', {
            className: `vf-net-pill ${isOn ? 'is-on' : ''}`,
            'data-vf-net': netKey,
            'data-vf-net-on': isOn ? 'true' : 'false',
            title: `${netKey}: ${isOn ? 'Vinculado' : 'Não configurado'}`,
            textContent: PLATFORM_META[netKey].code,
          });
        })
      );

      return el('button', {
        type: 'button',
        className: `vf-channel-item ${selected ? 'is-selected' : ''}`,
        onClick: async () => {
          vfState.isCreating = false;
          vfState.selectedChannelId = ch.id;
          drawFabricaCanais();
          await loadChannelExtras(ch.id, vfState.activeRenderToken);
          drawFabricaCanais();
        },
      }, [
        el('div', { className: 'vf-channel-item-top' }, [
          el('strong', { textContent: ch.nome }),
          el('span', {
            className: `vf-badge ${ch.ativo ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            textContent: ch.ativo ? 'Ativo' : 'Pausado',
          }),
        ]),
        el('div', { className: 'vf-channel-item-meta' }, [
          el('span', { textContent: `${ch.formato || '16:9'} · ${ch.default_template || 'dna_2d'}` }),
          el('span', { textContent: `${ch.brolls_count || 0} B-roll · ${ch.bgm_count || 0} BGM` }),
        ]),
        miniBadges,
      ]);
    });

    const sidebarList = el('aside', { className: 'panel vf-channel-list' }, [
      el('div', { className: 'vf-list-header' }, [
        el('strong', { textContent: `Canais (${vfState.channels.length})` }),
      ]),
      vfState.loadingChannels && !vfState.channels.length
        ? el('p', { className: 'vf-muted', textContent: 'Carregando canais...' })
        : vfState.channels.length
          ? el('div', { className: 'vf-channel-items' }, listItems)
          : el('p', { className: 'vf-muted', textContent: 'Nenhum canal cadastrado ainda. Clique em "Novo canal" para começar.' }),
    ]);

    const selectedChannel = getSelectedChannel();
    const detailColumn = el('div', { className: 'vf-detail-col' });
    if (vfState.isCreating) {
      detailColumn.appendChild(renderChannelFormPanel(null));
    } else if (selectedChannel) {
      detailColumn.appendChild(renderChannelFormPanel(selectedChannel));
      renderRefsAndDnaPanels(selectedChannel).forEach((panel) => detailColumn.appendChild(panel));
    } else {
      detailColumn.appendChild(
        el('div', { className: 'panel empty-state vf-panel' }, [
          el('h2', { textContent: 'Nenhum canal selecionado' }),
          el('p', { textContent: 'Crie o primeiro canal da Fábrica de Vídeos para configurar biblioteca, DNA de animação, presets e OAuth do YouTube.' }),
          el('button', {
            type: 'button',
            className: 'button lime',
            onClick: () => {
              vfState.isCreating = true;
              drawFabricaCanais();
            },
          }, [vfIcon('plus'), 'Criar primeiro canal']),
        ])
      );
    }

    root.appendChild(el('div', { className: 'vf-layout' }, [sidebarList, detailColumn]));
    root.appendChild(el('div', { id: 'vf-char-modal-host' }));

    appView.replaceChildren(root);
    renderPzCharModal();
    refreshLucide();
  }

  function renderFabricaCanais() {
    stopVideoFactoryPolling();
    drawFabricaCanais();
    loadChannels(true);
  }

  // --- Estúdio & Fila (Fases 2, 3 e 4) ---

  function isTypingIn(host) {
    const field = document.activeElement;
    return Boolean(host && field && field.matches('input, select, textarea') && host.contains(field));
  }

  // Troca só os cartões que mudaram: os demais mantêm texto não salvo, foco e vídeo tocando.
  function patchJobCards(list, cards) {
    const current = new Map(Array.from(list.children, (node) => [node.dataset.vfJobKey, node]));
    const nodes = cards.map((card) => {
      const old = current.get(card.dataset.vfJobKey);
      if (!old) return card;
      current.delete(card.dataset.vfJobKey);
      if (old.vfSignature === card.vfSignature && old.vfPristine.isEqualNode(card.vfPristine)) return old;
      old.replaceWith(card);
      return card;
    });
    current.forEach((node) => node.remove());
    nodes.forEach((node, index) => {
      if (list.children[index] !== node) list.insertBefore(node, list.children[index] || null);
    });
  }

  function computeJobsSignature(jobs) {
    return JSON.stringify(
      (jobs || []).map((j) => [
        j.job_id,
        j.status,
        j.progresso,
        j.etapa,
        j.mensagem,
        j.erro,
        j.has_video,
        j.has_thumbnail,
        j.has_cover_vertical,
        j.video_format,
        (j.preview_urls || []).length,
        j.yt_title,
        j.youtube_video_id,
        j.publish_at,
        j.visual_preset,
        j.voice_provider_used,
        j.sfx_events_count,
        j.regenerated_from_job_id,
        JSON.stringify(j.publish_results || {}),
        // sem arquivo de checkpoint o `updated_at` vem com a hora de cada consulta
        JSON.stringify(j.checkpoint_summary || {}, (key, value) => (key === 'updated_at' ? undefined : value)),
        JSON.stringify(j.guard_report || {}),
        JSON.stringify((j.roteiro && j.roteiro.scenes) || []),
        j.atualizado_em,
      ])
    );
  }

  async function handleToggleScheduler(nextEnabled, button) {
    button.disabled = true;
    try {
      const status = await apiJson('/api/video-factory/scheduler/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: Boolean(nextEnabled) }),
      });
      vfState.scheduler = status;
      notify(status.enabled ? 'Agendador autônomo ativado.' : 'Agendador autônomo pausado.');
      renderSchedulerCard();
    } catch (error) {
      notify(`Erro ao alternar agendador: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleRunSchedulerNow(button) {
    button.disabled = true;
    try {
      const res = await apiJson('/api/video-factory/scheduler/run-now', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dry_run: false }),
      });
      if (res.status) vfState.scheduler = res.status;
      const firstAction = (res.actions || [])[0];
      notify(
        firstAction?.action === 'disparado'
          ? `Ciclo disparou vídeo "${firstAction.tema}" (${firstAction.job_id}).`
          : firstAction?.detail || 'Ciclo do agendador executado.'
      );
      renderSchedulerCard();
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao executar ciclo do agendador: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  // --- Organizador IA de SFX ---

  async function refreshSfxStatus(token) {
    try {
      const data = await apiJson('/api/video-factory/sfx/status', { cache: 'no-store' });
      if (token !== vfState.activeRenderToken) return;
      vfState.sfxStatus = data;
      if (!vfState.sfxForm.initialized) {
        vfState.sfxForm.source_dir = data.default_source_dir || '';
        vfState.sfxForm.target_dir = data.default_sfx_dir || '';
        vfState.sfxForm.initialized = true;
      }
      if (!vfState.sfxJob && data.latest_job) {
        vfState.sfxJob = data.latest_job;
      }
      renderSfxOrganizerCard();
    } catch (_) {
      // silencioso
    }
  }

  async function handleStartSfxOrganization(dryRun, button) {
    const sourceDir = (vfState.sfxForm.source_dir || '').trim();
    const targetDir = (vfState.sfxForm.target_dir || '').trim();
    if (!sourceDir) {
      notify('Informe a pasta de origem dos arquivos SFX.');
      return;
    }
    button.disabled = true;
    try {
      const res = await apiJson('/api/video-factory/sfx/organize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          source_dir: sourceDir,
          target_dir: targetDir || undefined,
          mode: vfState.sfxForm.mode || 'copy',
          use_ai: Boolean(vfState.sfxForm.use_ai),
          force_ai_all: Boolean(vfState.sfxForm.force_ai_all),
          dry_run: Boolean(dryRun),
        }),
      });
      vfState.sfxJob = {
        job_id: res.job_id,
        status: 'queued',
        progress: 0,
        stage: 'na_fila',
        message: dryRun ? 'Simulação de organização iniciada...' : 'Organização de SFX iniciada...',
        dry_run: Boolean(dryRun),
      };
      notify(dryRun ? 'Simulação de organização SFX iniciada.' : 'Organização de SFX iniciada.');
      renderSfxOrganizerCard();
      pollSfxJob(res.job_id, vfState.activeRenderToken);
    } catch (error) {
      notify(`Falha ao iniciar organização de SFX: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function pollSfxJob(jobId, token) {
    if (token !== vfState.activeRenderToken) return;
    if (vfState.sfxPollingTimer) {
      window.clearTimeout(vfState.sfxPollingTimer);
      vfState.sfxPollingTimer = null;
    }
    try {
      const data = await apiJson(`/api/video-factory/sfx/job/${encodeURIComponent(jobId)}`, { cache: 'no-store' });
      if (token !== vfState.activeRenderToken) return;
      vfState.sfxJob = data.job || data;
      const status = String(vfState.sfxJob.status || '').toLowerCase();
      if (status === 'completed') {
        notify(vfState.sfxJob.dry_run ? 'Simulação de SFX pronta!' : 'Biblioteca de SFX organizada e indexada!');
        await refreshSfxStatus(token);
        return;
      }
      if (status === 'failed') {
        notify(`Erro na organização SFX: ${vfState.sfxJob.error || vfState.sfxJob.message}`);
        renderSfxOrganizerCard();
        return;
      }
      renderSfxOrganizerCard();
      vfState.sfxPollingTimer = window.setTimeout(() => pollSfxJob(jobId, token), 1000);
    } catch (_) {
      if (token !== vfState.activeRenderToken) return;
      vfState.sfxPollingTimer = window.setTimeout(() => pollSfxJob(jobId, token), 2000);
    }
  }

  function renderSfxOrganizerCard() {
    const host = document.querySelector('#vf-sfx-host');
    if (!host) return;

    const status = vfState.sfxStatus || {};
    const index = status.index || { exists: false, total: 0, counts: {}, recent_items: [] };
    const categories = Array.isArray(status.categories)
      ? status.categories
      : ['whoosh', 'ui', 'impact', 'riser', 'alert', 'ambience', 'foley', 'horror', 'outros'];
    const job = vfState.sfxJob;
    const isRunning = job && isJobActive(job.status);

    const simulateBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-sfx-simulate': 'true',
      disabled: Boolean(isRunning),
      onClick: () => handleStartSfxOrganization(true, simulateBtn),
    }, [vfIcon('eye'), 'Simular Organização (Preview)']);

    const runBtn = el('button', {
      type: 'button',
      className: 'button lime',
      'data-vf-sfx-run': 'true',
      disabled: Boolean(isRunning),
      onClick: () => handleStartSfxOrganization(false, runBtn),
    }, [vfIcon(isRunning ? 'loader-circle' : 'folder-sync'), isRunning ? 'Organizando...' : 'Organizar Pasta Agora']);

    const sourceInput = el('input', {
      type: 'text',
      name: 'sfx_source_dir',
      value: vfState.sfxForm.source_dir || '',
      placeholder: 'I:\\Sound-FX-Videos\\Sonniss.com-GDC2026-GameAudioBundle',
      onInput: (e) => { vfState.sfxForm.source_dir = e.target.value; },
    });

    const targetInput = el('input', {
      type: 'text',
      name: 'sfx_target_dir',
      value: vfState.sfxForm.target_dir || '',
      placeholder: 'I:\\Sound-FX-Videos',
      onInput: (e) => { vfState.sfxForm.target_dir = e.target.value; },
    });

    const modeSelect = el('select', {
      name: 'sfx_mode',
      onChange: (e) => { vfState.sfxForm.mode = e.target.value; },
    }, [
      el('option', { value: 'copy', selected: vfState.sfxForm.mode === 'copy', textContent: 'Copiar e organizar (preserva originais)' }),
      el('option', { value: 'move', selected: vfState.sfxForm.mode === 'move', textContent: 'Mover e renomear' }),
    ]);

    const badges = el('div', { className: 'vf-sfx-badges' }, [
      el('span', {
        className: `vf-badge ${index.exists ? 'vf-badge-ok' : 'vf-badge-muted'}`,
        'data-vf-sfx-total': 'true',
        textContent: index.exists ? `Indexados: ${index.total}` : 'Ainda não indexado',
      }),
      ...categories.map((cat) => {
        const count = Number((index.counts || {})[cat] || 0);
        return el('span', {
          className: `vf-badge ${count > 0 ? 'vf-badge-ok' : 'vf-badge-muted'}`,
          textContent: `${cat}: ${count}`,
        });
      }),
    ]);

    const progressBox = job && (isRunning || job.status === 'failed' || job.status === 'completed')
      ? el('div', { className: 'progress-box vf-progress' }, [
          el('div', { className: 'progress-head' }, [
            el('span', { textContent: `${job.stage || 'status'} · ${job.message || ''}` }),
            el('strong', { textContent: `${Math.round(Number(job.progress || 0))}%` }),
          ]),
          el('div', { className: 'progress-track' }, [
            el('span', { style: `width:${Math.max(0, Math.min(100, Number(job.progress || 0)))}%` }),
          ]),
          job.error ? el('p', { className: 'vf-error-text', textContent: `Erro: ${job.error}` }) : null,
          ...(job.result?.warnings || []).map((w) => el('p', { className: 'vf-muted', textContent: `Aviso: ${w}` })),
        ])
      : null;

    // Prévia do dry_run OU catálogo indexado com player <audio>
    let tableBlock = null;
    if (job && job.status === 'completed' && job.dry_run && Array.isArray(job.result?.plan) && job.result.plan.length) {
      tableBlock = el('div', { className: 'vf-sfx-table-wrap', 'data-vf-sfx-preview': 'true' }, [
        el('table', { className: 'vf-sfx-table' }, [
          el('thead', {}, [
            el('tr', {}, [
              el('th', { textContent: 'Antes (origem)' }),
              el('th', { textContent: 'Depois (destino)' }),
              el('th', { textContent: 'Categoria' }),
              el('th', { textContent: 'Origem' }),
              el('th', { textContent: 'Duração' }),
            ]),
          ]),
          el('tbody', {}, job.result.plan.slice(0, 80).map((row) =>
            el('tr', {}, [
              el('td', { textContent: row.before }),
              el('td', { textContent: row.after }),
              el('td', {}, [el('span', { className: 'vf-badge vf-badge-muted', textContent: row.category })]),
              el('td', { textContent: row.classified_by || 'heuristica' }),
              el('td', { textContent: row.duration_sec ? `${Number(row.duration_sec).toFixed(2)}s` : '—' }),
            ])
          )),
        ]),
      ]);
    } else if (index.exists && Array.isArray(index.recent_items) && index.recent_items.length) {
      tableBlock = el('div', { className: 'vf-sfx-table-wrap', 'data-vf-sfx-catalog': 'true' }, [
        el('table', { className: 'vf-sfx-table' }, [
          el('thead', {}, [
            el('tr', {}, [
              el('th', { textContent: 'Categoria' }),
              el('th', { textContent: 'Arquivo organizado' }),
              el('th', { textContent: 'Duração' }),
              el('th', { textContent: 'Ouvir' }),
            ]),
          ]),
          el('tbody', {}, index.recent_items.slice(0, 40).map((item) =>
            el('tr', {}, [
              el('td', {}, [el('span', { className: 'vf-badge vf-badge-ok', textContent: item.category })]),
              el('td', { textContent: item.rel_path }),
              el('td', { textContent: item.duration_sec ? `${Number(item.duration_sec).toFixed(2)}s` : '—' }),
              el('td', {}, [
                el('audio', {
                  className: 'vf-audio-mini',
                  controls: 'true',
                  preload: 'none',
                  src: `/api/video-factory/sfx/audio?rel_path=${encodeURIComponent(item.rel_path)}`,
                }),
              ]),
            ])
          )),
        ]),
      ]);
    }

    const content = el('div', { className: 'vf-form' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Biblioteca Global de SFX (Organizador IA)' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Classifica pacotes de áudio em 9 categorias (whoosh, ui, impact, riser, alert, ambience, foley, horror, outros) e injeta efeitos automaticamente nos vídeos.',
          }),
        ]),
        el('div', { className: 'vf-actions' }, [simulateBtn, runBtn]),
      ]),
      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Pasta de origem (pack bruto)', sourceInput),
        buildFormField('Pasta organizada da Fábrica (destino)', targetInput),
        buildFormField('Modo de execução', modeSelect),
      ]),
      el('div', { className: 'vf-checks-row' }, [
        buildCheckboxField(
          'sfx_use_ai',
          'Usar IA (LLM) para classificar nomes ambíguos',
          vfState.sfxForm.use_ai,
          (e) => { vfState.sfxForm.use_ai = Boolean(e.target.checked); }
        ),
        buildCheckboxField(
          'sfx_force_ai_all',
          'Forçar IA em todos os arquivos',
          vfState.sfxForm.force_ai_all,
          (e) => { vfState.sfxForm.force_ai_all = Boolean(e.target.checked); }
        ),
      ]),
      badges,
      progressBox,
      tableBlock,
    ]);

    host.replaceChildren(content);
    refreshLucide();
  }

  async function loadStudioData(token, forceFullDraw = false) {
    if (token !== vfState.activeRenderToken) return;
    if (vfState.jobsPollingTimer) {
      window.clearTimeout(vfState.jobsPollingTimer);
      vfState.jobsPollingTimer = null;
    }
    vfState.loadingJobs = true;
    const prevStyleFamilyCount = vfState.styleFamilies.length;
    try {
      const [jobsData, channelsData, templatesData, schedulerData, presetsData, sfxData, voicesData, engine3dData, library3dData, pzStatusData, pzCharsData] = await Promise.all([
        apiJson('/api/video-factory/jobs', { cache: 'no-store' }),
        apiJson('/api/video-factory/channels', { cache: 'no-store' }),
        apiJson('/api/video-factory/templates', { cache: 'no-store' }),
        apiJson('/api/video-factory/scheduler/status', { cache: 'no-store' }),
        apiJson('/api/video-factory/presets', { cache: 'no-store' }),
        apiJson('/api/video-factory/sfx/status', { cache: 'no-store' }),
        apiJson('/api/video-factory/voices', { cache: 'no-store' }),
        apiJson('/api/video-factory/3d/status', { cache: 'no-store' }).catch(() => null),
        apiJson('/api/video-factory/3d/library', { cache: 'no-store' }).catch(() => null),
        apiJson('/api/video-factory/pz/status', { cache: 'no-store' }).catch(() => null),
        apiJson('/api/video-factory/pz/characters', { cache: 'no-store' }).catch(() => null),
        fetchStyleFamilies(),
      ]);
      if (token !== vfState.activeRenderToken) return;

      const prevChannelCount = vfState.channels.length;
      const prevTemplateCount = vfState.templates.length;
      const prevPresetCount = vfState.presets.length;
      const prevVoicesCount = vfState.savedVoices.length;

      vfState.jobs = Array.isArray(jobsData.jobs) ? jobsData.jobs : [];
      vfState.channels = Array.isArray(channelsData.channels) ? channelsData.channels : [];
      vfState.templates = Array.isArray(templatesData.templates) ? templatesData.templates : [];
      vfState.presets = Array.isArray(presetsData.presets) ? presetsData.presets : [];
      vfState.savedVoices = Array.isArray(voicesData.voices) ? voicesData.voices : [];
      vfState.scheduler = schedulerData || vfState.scheduler;
      vfState.sfxStatus = sfxData || vfState.sfxStatus;
      vfState.engine3dStatus = engine3dData || vfState.engine3dStatus;
      if (pzStatusData) vfState.pzStatus = pzStatusData;
      if (pzCharsData && Array.isArray(pzCharsData.characters)) vfState.pzCharacters = pzCharsData.characters;
      if (library3dData && typeof library3dData === 'object') {
        vfState.library3d = {
          root: library3dData.root || '',
          models: Array.isArray(library3dData.models) ? library3dData.models : [],
          characters: Array.isArray(library3dData.characters) ? library3dData.characters : [],
          animations: Array.isArray(library3dData.animations) ? library3dData.animations : [],
          hdris: Array.isArray(library3dData.hdris) ? library3dData.hdris : [],
          textures: Array.isArray(library3dData.textures) ? library3dData.textures : [],
        };
        if (!vfState.isoForm.model_path && vfState.library3d.models.length) {
          vfState.isoForm.model_path = (vfState.library3d.characters[0] || vfState.library3d.models[0]).path;
        }
      }

      if (!vfState.sfxForm.initialized && sfxData) {
        vfState.sfxForm.source_dir = sfxData.default_source_dir || '';
        vfState.sfxForm.target_dir = sfxData.default_sfx_dir || '';
        vfState.sfxForm.initialized = true;
      }

      if (!vfState.studioForm.channel_id && vfState.channels.length) {
        vfState.studioForm.channel_id = String(vfState.channels[0].id);
      } else if (
        vfState.studioForm.channel_id &&
        !vfState.channels.some((c) => String(c.id) === String(vfState.studioForm.channel_id))
      ) {
        vfState.studioForm.channel_id = vfState.channels.length ? String(vfState.channels[0].id) : '';
      }

      if (!vfState.studioForm.template_type && vfState.templates.length) {
        vfState.studioForm.template_type = vfState.templates[0].id;
      }

      vfState.jobs.forEach((job) => {
        if (String(job.status || '').toLowerCase() === 'revisao_roteiro') {
          vfState.expandedJobs.add(job.job_id);
        } else if (isJobExpandable(job.status, job) && job.has_video && vfState.expandedJobs.size === 0) {
          vfState.expandedJobs.add(job.job_id);
        }
      });

      const nextSig = computeJobsSignature(vfState.jobs);
      const structureChanged =
        forceFullDraw ||
        prevChannelCount !== vfState.channels.length ||
        prevTemplateCount !== vfState.templates.length ||
        prevPresetCount !== vfState.presets.length ||
        prevStyleFamilyCount !== vfState.styleFamilies.length ||
        prevVoicesCount !== vfState.savedVoices.length ||
        !document.querySelector('#vf-studio-jobs-container');

      if (structureChanged) {
        vfState.lastJobsSignature = nextSig;
        drawFabricaEstudio();
      } else {
        // A atualização automática não redesenha o cartão onde o usuário está digitando.
        [
          ['#vf-scheduler-host', renderSchedulerCard],
          ['#vf-sfx-host', renderSfxOrganizerCard],
          ['#vf-3d-host', render3DEngineCard],
          ['#vf-iso-sprites-host', renderIsoSpritesCard],
        ].forEach(([host, draw]) => {
          if (!isTypingIn(document.querySelector(host))) draw();
        });
        if (nextSig !== vfState.lastJobsSignature) {
          vfState.lastJobsSignature = nextSig;
          renderStudioJobsContainer();
        }
      }
    } catch (error) {
      notify(`Falha ao carregar Estúdio & Fila: ${error.message}`);
    } finally {
      vfState.loadingJobs = false;
      if (token !== vfState.activeRenderToken) return;
      const hasActive = vfState.jobs.some((job) => isJobActive(job.status));
      if (hasActive) {
        vfState.jobsPollingTimer = window.setTimeout(() => loadStudioData(token, false), 2000);
      }
    }
  }

  async function handleCreateVideoJob(event) {
    event.preventDefault();
    const channelId = vfState.studioForm.channel_id;
    const videoFormat = vfState.studioForm.video_format || 'long_16_9';
    const validTargets = TARGETS_BY_FORMAT[videoFormat] || ['youtube'];
    const publishTargets = (vfState.studioForm.publish_targets || ['youtube']).filter((t) => validTargets.includes(t));
    const templateType = vfState.studioForm.template_type || 'dna_2d';
    const visualPreset = vfState.studioForm.visual_preset || '';
    const shaderOverrides = vfState.studioForm.shader_dirty ? vfState.studioForm.shader_overrides : null;
    const tema = (vfState.studioForm.tema || '').trim();
    const modoTesteRapido = Boolean(vfState.studioForm.modo_teste_rapido);
    const roteiroRaw = (vfState.studioForm.roteiro_manual || '').trim();

    if (!channelId) {
      notify('Crie ou selecione um canal primeiro para gerar um vídeo.');
      return;
    }
    if (!tema && !roteiroRaw) {
      notify('Informe o tema do vídeo (ou cole um roteiro JSON manual).');
      return;
    }

    let roteiroManual = null;
    if (roteiroRaw) {
      try {
        roteiroManual = JSON.parse(roteiroRaw);
      } catch (error) {
        notify(`JSON inválido no roteiro manual: ${error.message}`);
        return;
      }
    }

    vfState.creatingJob = true;
    drawFabricaEstudio();

    try {
      const created = await apiJson('/api/video-factory/jobs/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          channel_id: Number(channelId),
          video_format: videoFormat,
          publish_targets: publishTargets.length ? publishTargets : ['youtube'],
          template_type: templateType,
          visual_preset: visualPreset || undefined,
          style_id: templateType === UNIVERSAL_TEMPLATE_ID ? vfState.studioForm.style_id || undefined : undefined,
          shader_overrides: shaderOverrides || undefined,
          tema,
          modo_teste_rapido: modoTesteRapido,
          pause_after_script: Boolean(vfState.studioForm.pause_after_script),
          anti_hallucination: Boolean(vfState.studioForm.anti_hallucination),
          voice_id: vfState.studioForm.voice_id || undefined,
          render_engine: vfState.studioForm.render_engine || 'auto',
          wan_mode: templateType === UNIVERSAL_TEMPLATE_ID ? vfState.studioForm.wan_mode || undefined : undefined,
          script_structure: templateType === UNIVERSAL_TEMPLATE_ID ? vfState.studioForm.script_structure : undefined,
          duration_profile: templateType === UNIVERSAL_TEMPLATE_ID ? vfState.studioForm.duration_profile : undefined,
          briefing: templateType === UNIVERSAL_TEMPLATE_ID ? vfState.studioForm.briefing.trim() || undefined : undefined,
          scene_mode: vfState.studioForm.scene_mode || 'pz_cutscene',
          protagonist_character_id: vfState.studioForm.protagonist_character_id || undefined,
          roteiro_manual: roteiroManual,
        }),
      });
      if (created.job_id) {
        vfState.expandedJobs.add(created.job_id);
      }
      notify(`Produção iniciada (${created.job_id || 'na fila'}).`);
      await loadStudioData(vfState.activeRenderToken, true);
    } catch (error) {
      notify(`Não foi possível iniciar a produção: ${error.message}`);
    } finally {
      vfState.creatingJob = false;
      drawFabricaEstudio();
    }
  }

  async function handleSaveJobMetadata(jobId, form, button) {
    const titleVal = form.querySelector('[name="yt_title"]')?.value?.trim() || '';
    const descVal = form.querySelector('[name="yt_description"]')?.value?.trim() || '';
    const tagsVal = form.querySelector('[name="yt_tags"]')?.value || '';
    const publishAtVal = form.querySelector('[name="publish_at"]')?.value?.trim() || '';
    const igVal = form.querySelector('[name="ig_caption"]')?.value?.trim();
    const fbVal = form.querySelector('[name="fb_caption"]')?.value?.trim();
    const ttVal = form.querySelector('[name="tiktok_caption"]')?.value?.trim();
    const kwVal = form.querySelector('[name="kwai_caption"]')?.value?.trim();

    const body = {
      yt_title: titleVal,
      yt_description: descVal,
      yt_tags: tagsVal,
      publish_at: publishAtVal,
    };
    if (igVal !== undefined) body.ig_caption = igVal;
    if (fbVal !== undefined) body.fb_caption = fbVal;
    if (ttVal !== undefined) body.tiktok_caption = ttVal;
    if (kwVal !== undefined) body.kwai_caption = kwVal;

    button.disabled = true;
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(jobId)}/metadata`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      notify('Metadados multi-plataforma salvos com sucesso.');
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao salvar metadados: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handlePublishMultiPlatform(job, targets, dryRun, button) {
    const chosen = Array.isArray(targets) && targets.length ? targets : (job.publish_targets || ['youtube']);
    if (!dryRun && !(chosen.length === 1 && chosen[0] === 'kwai')) {
      if (!window.confirm(`Publicar "${job.yt_title || job.tema}" nos destinos: ${chosen.join(', ')}?`)) return;
    }
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/publish-platform`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ targets: chosen, dry_run: Boolean(dryRun) }),
      });
      notify(
        dryRun
          ? `Simulação Cross-Post concluída: ${res.summary || 'verifique os badges das redes'}`
          : `Publicação multi-redes: ${res.summary || 'concluída'}`
      );
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro no envio multi-redes: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function copyCaptionText(text, label) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text || '');
      }
      notify(`Legenda ${label} copiada!`);
    } catch (_) {
      notify(`Não foi possível copiar automaticamente a legenda ${label}.`);
    }
  }

  async function handleApproveJob(job, button) {
    const targets = Array.isArray(job.publish_targets) && job.publish_targets.length ? job.publish_targets : ['youtube'];
    if (!window.confirm(`Aprovar e enviar "${job.yt_title || job.tema}" para ${targets.join(', ')} agora?`)) return;
    button.disabled = true;
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/approve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ targets }),
      });
      notify(`Publicação iniciada em segundo plano (${targets.join(', ')}).`);
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Falha ao aprovar/publicar: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleRejectJob(job, button) {
    const motivo = window.prompt('Motivo da rejeição (opcional):', 'Ajustar roteiro ou visual');
    if (motivo === null) return;
    button.disabled = true;
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/reject`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ motivo }),
      });
      notify(`Job ${job.job_id} marcado como rejeitado.`);
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao rejeitar job: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleCancelAutoResume(job, button) {
    button.disabled = true;
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/cancel-auto-resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      notify(`Auto-retomada do job ${job.job_id} cancelada.`);
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao cancelar auto-retomada: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleResumeJob(job, fromStage, button, forceRender = false) {
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Retomando...';
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ from_stage: fromStage || null, force_render: forceRender }),
      });
      notify(
        fromStage === 'script'
          ? `Job ${job.job_id} reiniciado a partir do roteiro.`
          : `Job ${job.job_id} retomado do último checkpoint salvo.`
      );
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Falha ao retomar job: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleRetryFailedPlatforms(job, dryRun, button) {
    button.disabled = true;
    try {
      const res = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/retry-failed-platforms`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ dry_run: Boolean(dryRun) }),
      });
      notify(res.summary || 'Re-tentativa das redes com falha concluída.');
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao re-tentar redes com falha: ${error.message}`);
    } finally {
      button.disabled = false;
    }
  }

  async function handleSaveEditedScript(job, container, button) {
    const baseScript = job.roteiro ? JSON.parse(JSON.stringify(job.roteiro)) : { title: job.yt_title || job.tema || '', scenes: [] };
    const cards = Array.from(container.querySelectorAll('[data-vf-scene-index]'));
    const updatedScenes = cards.map((card, idx) => {
      const orig = (baseScript.scenes || [])[idx] || { id: `cena_${idx + 1}` };
      const headline = card.querySelector('[name="scene_headline"]')?.value?.trim() || orig.headline || `Cena ${idx + 1}`;
      const narration = card.querySelector('[name="scene_narration"]')?.value?.trim() || '';
      const moodlesEl = card.querySelector('[name="scene_moodles"]');
      const moodles = moodlesEl
        ? moodlesEl.value.split(',').map((m) => m.trim()).filter(Boolean)
        : (orig.moodles || []);
      return {
        ...orig,
        headline,
        narration,
        moodles,
      };
    });
    baseScript.scenes = updatedScenes;

    button.disabled = true;
    const origLabel = button.textContent;
    button.textContent = 'Salvando...';
    try {
      const res = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/script`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ script: baseScript }),
      });
      const rec = res.reconcile || {};
      const kept = Array.isArray(rec.preserved) ? rec.preserved.length : 0;
      const inv = Array.isArray(rec.invalidated) ? rec.invalidated.length : 0;
      notify(`Roteiro salvo! Áudios preservados: ${kept} | Cenas para re-sintetizar: ${inv}.`);
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao salvar roteiro: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = origLabel;
    }
  }

  async function handleRegenerateFromScene(job, sceneIndex, button) {
    if (!window.confirm(`Congelar cenas 1..${sceneIndex} e pedir para a IA reescrever a partir da Cena ${sceneIndex + 1}?`)) return;
    button.disabled = true;
    const origLabel = button.textContent;
    button.textContent = 'Regenerando...';
    try {
      const res = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/regenerate-from-scene`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scene_index: sceneIndex }),
      });
      notify(`Roteiro regenerado a partir da cena ${sceneIndex + 1} (${res.guard_report?.status || 'ok'}).`);
      await loadStudioData(vfState.activeRenderToken, false);
    } catch (error) {
      notify(`Erro ao regenerar a partir da cena ${sceneIndex + 1}: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = origLabel;
    }
  }

  async function handleDeleteJob(job) {
    if (!job) return;
    if (!window.confirm(`Excluir o job "${job.job_id}" e seus arquivos renderizados?`)) return;
    try {
      await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      vfState.expandedJobs.delete(job.job_id);
      notify(`Job ${job.job_id} excluído.`);
      await loadStudioData(vfState.activeRenderToken, true);
    } catch (error) {
      notify(`Erro ao excluir job: ${error.message}`);
    }
  }

  function renderSchedulerCard() {
    const host = document.querySelector('#vf-scheduler-host');
    if (!host) return;
    const sched = vfState.scheduler || { enabled: false, running: false, last_tick: null, last_actions: [] };
    const enabled = Boolean(sched.enabled);

    const toggleBtn = el('button', {
      type: 'button',
      className: `button ${enabled ? 'secondary' : 'lime'}`,
      'data-vf-scheduler-toggle': 'true',
      onClick: () => handleToggleScheduler(!enabled, toggleBtn),
    }, [vfIcon(enabled ? 'pause-circle' : 'play-circle'), enabled ? 'Pausar Agendador' : 'Ligar Agendador']);

    const runNowBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-scheduler-run': 'true',
      onClick: () => handleRunSchedulerNow(runNowBtn),
    }, [vfIcon('zap'), 'Executar Ciclo Agora']);

    const recentActions = Array.isArray(sched.last_actions) ? sched.last_actions.slice(-3).reverse() : [];
    const card = el('div', { className: 'vf-scheduler-card' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Automação Multi-Canal (Agendador)' }),
          el('p', {
            className: 'vf-muted',
            textContent: `Verifica canais ativos a cada ${sched.interval_sec || 60}s respeitando videos_por_dia e no máximo 1 render pesado por vez. Último ciclo: ${sched.last_tick ? formatDate(sched.last_tick) : 'nunca executado'}.`,
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
          el('span', {
            className: `vf-badge ${enabled ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            'data-vf-scheduler-badge': 'true',
            textContent: enabled ? 'Ativo' : 'Pausado',
          }),
          toggleBtn,
          runNowBtn,
        ]),
      ]),
      recentActions.length
        ? el('div', { className: 'vf-scheduler-log' }, recentActions.map((act) =>
            el('span', {
              textContent: `[${formatDate(act.timestamp)}] ${act.action}${act.channel_nome ? ` · ${act.channel_nome}` : ''}${act.tema ? `: ${act.tema}` : ''}${act.detail ? ` — ${act.detail}` : ''}`,
            })
          ))
        : null,
    ]);

    host.replaceChildren(card);
    refreshLucide();
  }

  function renderCheckpointStepper(job) {
    const cp = job.checkpoint_summary || {};
    const doneScenes = Number(cp.tts_done_scenes || 0);
    const totalScenes = Number(cp.tts_total_scenes || (job.roteiro?.scenes?.length || 0));
    const steps = [
      { key: 'script', label: 'Roteiro', status: cp.script || 'pending' },
      {
        key: 'tts',
        label: totalScenes > 0 ? `Áudio (${doneScenes}/${totalScenes} cenas)` : 'Áudio',
        status: cp.tts || 'pending',
      },
      { key: 'audio_mix', label: 'Mix & Legendas', status: cp.audio_mix || 'pending' },
      { key: 'render', label: 'Render MP4', status: cp.render || 'pending' },
      { key: 'metadata', label: 'Capa & SEO', status: cp.metadata || 'pending' },
      { key: 'publish', label: 'Publicação', status: cp.publish || 'pending' },
    ];

    const mapClass = (st) => {
      if (st === 'done') return 'is-done';
      if (st === 'paused_for_review') return 'is-paused';
      if (st === 'partial') return 'is-partial';
      if (st === 'error') return 'is-error';
      return '';
    };

    const nodes = [];
    steps.forEach((step, idx) => {
      nodes.push(
        el('span', {
          className: `vf-step-pill ${mapClass(step.status)}`,
          'data-vf-step': step.key,
          'data-vf-step-status': step.status,
          textContent: step.label,
        })
      );
      if (idx < steps.length - 1) {
        nodes.push(el('span', { className: 'vf-step-arrow', textContent: '→' }));
      }
    });
    return el('div', { className: 'vf-stepper', 'data-vf-stepper': job.job_id }, nodes);
  }

  function renderGuardBadge(job) {
    const rep = job.guard_report || {};
    if (!rep || !rep.status) return null;
    const status = String(rep.status).toLowerCase();
    let label = 'Roteiro validado';
    let cls = 'vf-badge-ok';
    if (status === 'corrigido' && rep.fixed_from_scene) {
      label = `Corrigido automaticamente a partir da cena ${rep.fixed_from_scene}`;
      cls = 'vf-badge-warn';
    } else if (status === 'reparado_localmente') {
      label = `Reparado localmente (${rep.warnings?.length || 0} ajuste(s))`;
      cls = 'vf-badge-warn';
    } else if (status === 'bloqueado') {
      label = `Guarda de lógica: ${rep.gate_blocks?.length || 0} falha(s)`;
      cls = 'vf-badge-err';
    } else if (status === 'editado_com_avisos' || status === 'aviso') {
      label = `Guarda: ${rep.warnings?.length || 0} aviso(s)`;
      cls = 'vf-badge-warn';
    }

    const detailsList = [
      ...(Array.isArray(rep.issues_resolved) ? rep.issues_resolved.map((x) => `Resolvido: ${x}`) : []),
      ...(Array.isArray(rep.warnings) ? rep.warnings.map((x) => `Aviso: ${x}`) : []),
      ...Object.entries(rep.stage_issues || {}).map(([scene, items]) => `Cena ${scene}, fora do palco: ${[].concat(items).join('; ')}`),
    ];

    return el('div', { className: 'vf-guard-box', 'data-vf-guard-badge': job.job_id }, [
      el('span', {
        className: `vf-badge ${cls}`,
        title: detailsList.join(' | ') || 'Validação anti-alucinação PT-BR sem problemas.',
        textContent: `${label}${rep.estimated_duration_sec ? ` (~${Number(rep.estimated_duration_sec).toFixed(0)}s)` : ''}`,
      }),
      detailsList.length
        ? el('details', {}, [
            el('summary', { className: 'vf-help', textContent: `Detalhes do Guarda (${detailsList.length})` }),
            el('ul', { className: 'vf-muted' }, detailsList.map((line) => el('li', { textContent: line }))),
          ])
        : null,
    ]);
  }

  const SCRIPT_STRUCTURE_OPTIONS = [['retention_8_steps', '8 Etapas Retenção'], ['narrative_story', 'História Narrativa']];
  const DURATION_PROFILE_OPTIONS = [['short_punch', 'Short Rápido ~50s'], ['short_full_8', 'Short/Reel 8 Etapas <= 2m50s'], ['long_16_9', 'Longo 16:9']];
  // Mesmo ritmo de `script_planner.WORDS_PER_SEC`.
  const WORDS_PER_SEC = 2.15;
  const countWords = (text) => String(text || '').trim().split(/\s+/).filter(Boolean).length;
  const formatEstimate = (words) => {
    const seconds = Math.round(words / WORDS_PER_SEC);
    return seconds < 60 ? `~${seconds}s` : `~${Math.floor(seconds / 60)}m${String(seconds % 60).padStart(2, '0')}s`;
  };

  function renderSceneEditorBlock(job) {
    const scenes = job.roteiro && Array.isArray(job.roteiro.scenes) ? job.roteiro.scenes : [];
    if (!scenes.length) return null;

    const cp = job.checkpoint_summary || {};
    const cachedSet = new Set(Array.isArray(cp.tts_cached_indices) ? cp.tts_cached_indices : []);
    const isReview = String(job.status || '').toLowerCase() === 'revisao_roteiro';
    const isPz = String(job.template_type || '').toLowerCase() === 'pz_3d_isometric';

    const editorHost = el('div', { className: 'vf-scene-editor', 'data-vf-scene-editor': job.job_id });

    const saveScriptBtn = el('button', {
      type: 'button',
      className: 'button secondary',
      'data-vf-save-script': job.job_id,
      onClick: () => handleSaveEditedScript(job, editorHost, saveScriptBtn),
    }, [vfIcon('save'), 'Salvar Roteiro (mantém áudios intactos)']);

    const sceneCards = scenes.map((sc, idx) => {
      const hasAudio = cachedSet.has(idx);
      const regenBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-vf-regen-scene': `${job.job_id}:${idx}`,
        onClick: () => handleRegenerateFromScene(job, idx, regenBtn),
      }, [vfIcon('sparkles'), 'Refazer IA daqui em diante']);

      const showMoodles = isPz || (Array.isArray(sc.moodles) && sc.moodles.length > 0);
      return el('div', { className: 'vf-scene-card', 'data-vf-scene-index': String(idx) }, [
        el('div', { className: 'vf-scene-head' }, [
          el('div', { className: 'vf-actions' }, [
            el('strong', { textContent: `Cena ${idx + 1}` }),
            sc.step && sc.step.label ? el('span', { className: 'vf-badge vf-badge-warn', 'data-vf-scene-step': sc.step.key || '', textContent: sc.step.label }) : null,
            el('span', { className: 'vf-badge vf-badge-muted', textContent: `${countWords(sc.narration)} palavras · ${formatEstimate(countWords(sc.narration))}` }),
            el('span', {
              className: `vf-badge ${hasAudio ? 'vf-badge-ok' : 'vf-badge-muted'}`,
              'data-vf-scene-audio-badge': `${job.job_id}:${idx}`,
              textContent: hasAudio ? 'Áudio salvo' : 'Pendente',
            }),
          ]),
          regenBtn,
        ]),
        buildFormField('Headline na tela', el('input', {
          type: 'text',
          name: 'scene_headline',
          value: sc.headline || '',
        })),
        buildFormField('Narração falada (PT-BR)', el('textarea', {
          name: 'scene_narration',
          rows: '2',
          value: sc.narration || '',
        })),
        showMoodles
          ? buildFormField('Moodles PZ (vírgula: panic, bleeding, infected, hunger, exhausted, heavy_load)', el('input', {
              type: 'text',
              name: 'scene_moodles',
              value: Array.isArray(sc.moodles) ? sc.moodles.join(', ') : '',
            }))
          : null,
      ]);
    });

    editorHost.append(
      ...sceneCards,
      el('div', { className: 'vf-actions' }, [saveScriptBtn])
    );

    const totalWords = scenes.reduce((sum, sc) => sum + countWords(sc.narration), 0);
    const detailsEl = el('details', isReview ? { open: 'true' } : {}, [
      el('summary', { className: 'vf-field-label', textContent: `Editor de Roteiro por Cena (${scenes.length} cenas · ${totalWords} palavras · ${formatEstimate(totalWords)})` }),
      editorHost,
    ]);
    return detailsEl;
  }

  function renderJobCard(job) {
    const badge = statusBadgeMeta(job.status);
    const progress = Math.max(0, Math.min(100, Math.round(Number(job.progresso || 0))));
    const expandable = isJobExpandable(job.status, job);
    const isExpanded = vfState.expandedJobs.has(job.job_id);
    const statusLower = String(job.status || '').toLowerCase();
    const canPublish = ['aguardando_aprovacao', 'concluido', 'completed', 'erro'].includes(statusLower) && job.has_video;
    const isReview = statusLower === 'revisao_roteiro';
    const isErrored = statusLower === 'erro' || statusLower === 'failed';
    const canRegenerate = !isJobActive(statusLower) && !isReview;
    const hasPartialPublishFailure = Boolean(
      job.has_video &&
      Object.values(job.publish_results || {}).some((r) => String(r?.status || '').toLowerCase() === 'erro')
    );

    const toggleExpandBtn = expandable
      ? el('button', {
          type: 'button',
          className: 'button secondary',
          onClick: () => {
            if (vfState.expandedJobs.has(job.job_id)) {
              vfState.expandedJobs.delete(job.job_id);
            } else {
              vfState.expandedJobs.add(job.job_id);
            }
            renderStudioJobsContainer();
          },
        }, [
          vfIcon(isExpanded ? 'chevron-up' : 'chevron-down'),
          isExpanded ? 'Recolher detalhes' : (isReview ? 'Revisar roteiro' : 'Ver vídeo, SEO e aprovação'),
        ])
      : null;

    const regenTopBtn = canRegenerate
      ? el('button', {
          type: 'button',
          className: 'button secondary',
          'data-vf-job-regenerate': job.job_id,
          onClick: () => openRegenerateModal(job),
        }, [vfIcon('refresh-cw'), 'Gerar novamente'])
      : null;

    const loadFormTopBtn = canRegenerate
      ? el('button', {
          type: 'button',
          className: 'button secondary',
          'data-vf-job-loadform': job.job_id,
          onClick: () => handleLoadJobIntoForm(job),
        }, [vfIcon('copy'), 'Carregar no formulário'])
      : null;

    const deleteBtn = el('button', {
      type: 'button',
      className: 'button danger',
      onClick: () => handleDeleteJob(job),
    }, [vfIcon('trash-2'), 'Excluir']);

    let detailsBlock = null;
    if (expandable && isExpanded) {
      const mediaChildren = [];
      if (job.has_video && job.video_url) {
        mediaChildren.push(
          el('div', {}, [
            el('strong', { className: 'vf-field-label', textContent: 'Player MP4 renderizado' }),
            el('video', {
              className: 'vf-video-player',
              controls: 'true',
              preload: 'metadata',
              src: job.video_url,
            }),
          ])
        );
      }

      const sideCol = [];
      const isShortJob = job.video_format === 'short_9_16' || job.aspect_ratio === '9:16';
      if (isShortJob && job.has_cover_vertical && job.cover_vertical_url) {
        sideCol.push(
          el('div', { className: 'vf-thumb-card' }, [
            el('strong', { className: 'vf-field-label', textContent: 'Capa Vertical 9:16 (1080×1920 · Remotion)' }),
            el('a', { href: job.cover_vertical_url, target: '_blank', rel: 'noopener noreferrer' }, [
              el('img', {
                className: 'vf-cover-vertical-img',
                src: job.cover_vertical_url,
                alt: `Capa vertical do job ${job.job_id}`,
                loading: 'lazy',
              }),
            ]),
          ])
        );
      } else if (job.has_thumbnail && job.thumbnail_url) {
        sideCol.push(
          el('div', { className: 'vf-thumb-card' }, [
            el('strong', { className: 'vf-field-label', textContent: 'Capa YouTube 16:9 (1280×720 · Remotion)' }),
            el('a', { href: job.thumbnail_url, target: '_blank', rel: 'noopener noreferrer' }, [
              el('img', {
                className: 'vf-thumb-img',
                src: job.thumbnail_url,
                alt: `Thumbnail do job ${job.job_id}`,
                loading: 'lazy',
              }),
            ]),
          ])
        );
      }

      const previews = Array.isArray(job.preview_urls) ? job.preview_urls : [];
      if (previews.length) {
        sideCol.push(
          el('div', {}, [
            el('strong', { className: 'vf-field-label', textContent: `Frames de preview (${previews.length})` }),
            el('div', { className: 'vf-preview-gallery' }, previews.map((url, idx) =>
              el('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, [
                el('img', {
                  className: 'vf-preview-thumb',
                  src: url,
                  alt: `Preview ${idx + 1} do job ${job.job_id}`,
                  loading: 'lazy',
                }),
              ])
            )),
          ])
        );
      }
      if (sideCol.length) {
        mediaChildren.push(el('div', { style: 'display:flex;flex-direction:column;gap:12px;' }, sideCol));
      }

      const seoForm = el('form', {
        className: 'vf-seo-form',
        onSubmit: (e) => {
          e.preventDefault();
          handleSaveJobMetadata(job.job_id, e.currentTarget, saveMetaBtn);
        },
      });
      const saveMetaBtn = el('button', { type: 'submit', className: 'button secondary' }, [vfIcon('save'), 'Salvar Metadados']);
      const jobTargets = Array.isArray(job.publish_targets) && job.publish_targets.length ? job.publish_targets : ['youtube'];
      const approveBtn = canPublish
        ? el('button', {
            type: 'button',
            className: 'button lime',
            'data-vf-job-publish': job.job_id,
            onClick: () => handleApproveJob(job, approveBtn),
          }, [vfIcon('send'), 'Publicar nos Destinos Selecionados'])
        : null;
      const dryRunBtn = job.has_video
        ? el('button', {
            type: 'button',
            className: 'button secondary',
            'data-vf-job-dryrun': job.job_id,
            onClick: () => handlePublishMultiPlatform(job, jobTargets, true, dryRunBtn),
          }, [vfIcon('flask-conical'), 'Simular Cross-Post (Dry-Run)'])
        : null;
      const kwaiBtn = job.has_video && isShortJob
        ? el('button', {
            type: 'button',
            className: 'button secondary',
            'data-vf-job-kwai': job.job_id,
            onClick: () => handlePublishMultiPlatform(job, ['kwai'], false, kwaiBtn),
          }, [vfIcon('package'), 'Gerar Pacote Kwai'])
        : null;
      const rejectBtn = statusLower === 'aguardando_aprovacao'
        ? el('button', {
            type: 'button',
            className: 'button danger',
            onClick: () => handleRejectJob(job, rejectBtn),
          }, [vfIcon('x-circle'), 'Rejeitar'])
        : null;

      let ytLinkEl = null;
      if (job.youtube_video_id && isSafeHref(job.youtube_url) && /^https?:\/\//i.test(job.youtube_url)) {
        ytLinkEl = el('a', {
          className: 'vf-yt-link',
          href: job.youtube_url,
          target: '_blank',
          rel: 'noopener noreferrer',
        }, [vfIcon('external-link'), `Abrir no YouTube (${job.youtube_video_id})`]);
      }

      const buildCaptionEditor = (fieldName, label, initialVal) => {
        const area = el('textarea', { name: fieldName, rows: '2', value: initialVal || '' });
        return el('div', { className: 'vf-caption-box' }, [
          el('div', { className: 'vf-caption-head' }, [
            el('span', { className: 'vf-field-label', textContent: label }),
            el('button', {
              type: 'button',
              className: 'button secondary',
              onClick: () => copyCaptionText(area.value, label),
            }, [vfIcon('copy'), 'Copiar Legenda']),
          ]),
          area,
        ]);
      };

      const pubResultsObj = job.publish_results || {};
      const pubResultEntries = Object.entries(pubResultsObj);
      const pubResultsSummary = pubResultEntries.length
        ? el('div', { className: 'vf-mini-badges', 'data-vf-job-pubresults': job.job_id }, pubResultEntries.map(([net, info]) => {
            const st = String(info?.status || '').toLowerCase();
            const pillCls = st === 'erro' ? 'is-err' : (st === 'simulado' || st === 'rascunho' ? 'is-warn' : 'is-on');
            return el('span', {
              className: `vf-net-pill ${pillCls}`,
              title: info?.message || info?.error || st,
              textContent: `${(PLATFORM_META[net]?.code || net.toUpperCase())}: ${st || 'ok'}`,
            });
          }))
        : null;

      seoForm.append(
        el('strong', { className: 'vf-field-label', textContent: `Metadados Multi-Plataforma & Aprovação (Destinos: ${jobTargets.join(', ')})` }),
        ...(pubResultsSummary ? [pubResultsSummary] : []),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Título YouTube (até 95 caracteres)', el('input', {
            type: 'text',
            name: 'yt_title',
            maxLength: '95',
            value: job.yt_title || job.titulo || '',
          })),
          buildFormField('Agendar para (ISO-8601 UTC opcional)', el('input', {
            type: 'text',
            name: 'publish_at',
            placeholder: 'Automático pelo canal ou 2026-12-30T14:00:00Z',
            value: job.publish_at || '',
          })),
        ]),
        buildFormField('Descrição YouTube', el('textarea', {
          name: 'yt_description',
          rows: '3',
          value: job.yt_description || job.descricao || '',
        })),
        buildFormField('Tags YouTube (separadas por vírgula)', el('input', {
          type: 'text',
          name: 'yt_tags',
          value: Array.isArray(job.yt_tags) ? job.yt_tags.join(', ') : '',
        })),
        el('div', { className: 'vf-grid-2' }, [
          buildCaptionEditor('ig_caption', 'Legenda Instagram Reels', job.ig_caption),
          buildCaptionEditor('fb_caption', 'Legenda Facebook', job.fb_caption),
          buildCaptionEditor('tiktok_caption', 'Legenda TikTok', job.tiktok_caption),
          buildCaptionEditor('kwai_caption', 'Legenda Kwai', job.kwai_caption),
        ]),
        el('div', { className: 'vf-approval-bar' }, [
          el('div', { className: 'vf-actions' }, [
            saveMetaBtn,
            dryRunBtn,
            kwaiBtn,
            canRegenerate ? el('button', { type: 'button', className: 'button secondary', onClick: () => openRegenerateModal(job) }, [vfIcon('refresh-cw'), 'Gerar novamente']) : null,
            canRegenerate ? el('button', { type: 'button', className: 'button secondary', onClick: () => handleLoadJobIntoForm(job) }, [vfIcon('copy'), 'Carregar no formulário']) : null,
            ytLinkEl,
          ]),
          el('div', { className: 'vf-actions' }, [rejectBtn, approveBtn]),
        ])
      );

      const scriptText = job.roteiro
        ? JSON.stringify(job.roteiro, null, 2)
        : (job.roteiro_json || '');
      const sceneEditor = renderSceneEditorBlock(job);

      detailsBlock = el('div', { className: 'vf-job-details' }, [
        sceneEditor,
        mediaChildren.length ? el('div', { className: 'vf-media-grid' }, mediaChildren) : null,
        job.has_video ? seoForm : null,
        scriptText
          ? el('details', {}, [
              el('summary', { className: 'vf-field-label', textContent: 'Visualizar roteiro JSON bruto' }),
              el('pre', { className: 'vf-script-pre', textContent: scriptText }),
            ])
          : null,
      ]);
    }

    const resumeBarBtns = [];
    if (statusLower === 'retomando_auto') {
      const resumeNowBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-vf-job-resume': job.job_id,
        onClick: () => handleResumeJob(job, null, resumeNowBtn),
      }, [vfIcon('play'), 'Retomar agora']);
      const cancelAutoBtn = el('button', {
        type: 'button',
        className: 'button danger',
        'data-vf-job-cancel-auto': job.job_id,
        onClick: () => handleCancelAutoResume(job, cancelAutoBtn),
      }, [vfIcon('square'), 'Cancelar auto-retomada']);
      resumeBarBtns.push(resumeNowBtn, cancelAutoBtn);
    } else if (isReview) {
      const continueBtn = el('button', {
        type: 'button',
        className: 'button lime',
        'data-vf-job-resume': job.job_id,
        onClick: () => handleResumeJob(job, null, continueBtn),
      }, [vfIcon('play'), 'Continuar para Áudio e Render']);
      resumeBarBtns.push(continueBtn);
    } else if (statusLower === 'blocked') {
      const recheckBtn = el('button', {
        type: 'button',
        className: 'button lime',
        'data-vf-job-resume': job.job_id,
        onClick: () => handleResumeJob(job, null, recheckBtn),
      }, [vfIcon('play'), 'Validar de novo e continuar']);
      const redoBlockedBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-vf-job-redo-script': job.job_id,
        onClick: () => handleResumeJob(job, 'script', redoBlockedBtn),
      }, [vfIcon('rotate-ccw'), 'Refazer do Roteiro']);
      const forceBtn = el('button', {
        type: 'button',
        className: 'button danger',
        'data-vf-job-force': job.job_id,
        onClick: () => handleResumeJob(job, null, forceBtn, true),
      }, [vfIcon('play'), 'Renderizar mesmo assim']);
      resumeBarBtns.push(recheckBtn, redoBlockedBtn, forceBtn);
    } else if (isErrored) {
      const resumeErrBtn = el('button', {
        type: 'button',
        className: 'button lime',
        'data-vf-job-resume': job.job_id,
        onClick: () => handleResumeJob(job, null, resumeErrBtn),
      }, [vfIcon('play'), 'Retomar de onde parou']);
      const redoScriptBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-vf-job-redo-script': job.job_id,
        onClick: () => handleResumeJob(job, 'script', redoScriptBtn),
      }, [vfIcon('rotate-ccw'), 'Refazer do Roteiro']);
      resumeBarBtns.push(resumeErrBtn, redoScriptBtn);
    }
    if (hasPartialPublishFailure) {
      const retryNetBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        'data-vf-job-retry-nets': job.job_id,
        onClick: () => handleRetryFailedPlatforms(job, false, retryNetBtn),
      }, [vfIcon('refresh-cw'), 'Re-tentar só redes com falha']);
      resumeBarBtns.push(retryNetBtn);
    }

    const isShortCard = job.video_format === 'short_9_16' || job.aspect_ratio === '9:16';
    const topPubBadges = Object.entries(job.publish_results || {}).map(([net, info]) => {
      const st = String(info?.status || '').toLowerCase();
      const pillCls = st === 'erro' ? 'is-err' : (st === 'simulado' || st === 'rascunho' ? 'is-warn' : 'is-on');
      return el('span', {
        className: `vf-net-pill ${pillCls}`,
        textContent: `${PLATFORM_META[net]?.code || net.toUpperCase()}·${st}`,
      });
    });

    return el('article', { className: 'vf-job-card', 'data-job-id': job.job_id }, [
      el('div', { className: 'vf-job-top' }, [
        el('div', { className: 'vf-job-title' }, [
          el('strong', { textContent: job.yt_title || job.titulo || job.tema || job.channel_nome || `Canal #${job.channel_id}` }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: job.channel_nome || `Canal #${job.channel_id}` }),
          el('span', {
            className: `vf-badge ${isShortCard ? 'vf-badge-warn' : 'vf-badge-ok'}`,
            textContent: isShortCard ? 'CURTO 9:16' : 'LONGO 16:9',
          }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: (job.template_type || job.tipo || 'dna').toUpperCase() }),
          job.style_id ? el('span', { className: 'vf-badge vf-badge-muted', textContent: `Estilo: ${(findStyle(job.style_id) || {}).nome || job.style_id}` }) : null,
          job.visual_preset ? el('span', { className: 'vf-badge vf-badge-muted', textContent: `Shader: ${job.visual_preset}` }) : null,
          job.regenerated_from_job_id
            ? el('span', {
                className: 'vf-badge vf-badge-regen',
                title: `Modo: ${job.regenerate_mode || 'visual_only'}`,
                textContent: `Regerado de #${String(job.regenerated_from_job_id).replace(/^vid_/, '').slice(0, 8)}`,
              })
            : null,
          ...topPubBadges,
          el('code', { className: 'vf-job-id', textContent: job.job_id }),
        ]),
        el('div', { className: 'vf-job-actions' }, [
          el('span', { className: `vf-badge ${badge.cls}`, textContent: badge.label }),
          regenTopBtn,
          loadFormTopBtn,
          toggleExpandBtn,
          deleteBtn,
        ]),
      ]),
      el('div', { className: 'vf-job-meta' }, [
        el('span', { textContent: `Etapa: ${job.etapa || '—'}` }),
        el('span', { textContent: `Progresso: ${progress}%` }),
        job.duration_sec ? el('span', { textContent: `Duração: ${Number(job.duration_sec).toFixed(1)}s` }) : null,
        job.voice_provider_used ? el('span', { textContent: `Voz: ${job.voice_provider_used}` }) : null,
        job.bgm_used ? el('span', { textContent: `BGM: ${job.bgm_used}` }) : null,
        job.sfx_events_count ? el('span', { textContent: `SFX: ${job.sfx_events_count} evento(s)` }) : null,
        job.gl_renderer ? el('span', { textContent: `WebGL: ${job.gl_renderer}` }) : null,
        el('span', { textContent: `Criado em: ${formatDate(job.criado_em)}` }),
        job.concluido_em ? el('span', { textContent: `Concluído em: ${formatDate(job.concluido_em)}` }) : null,
      ]),
      el('div', { className: 'progress-track vf-job-bar' }, [
        el('span', { style: `width:${progress}%` }),
      ]),
      renderCheckpointStepper(job),
      renderGuardBadge(job),
      resumeBarBtns.length ? el('div', { className: 'vf-resume-bar' }, resumeBarBtns) : null,
      job.mensagem ? el('p', { className: 'vf-muted', textContent: job.mensagem }) : null,
      job.erro ? el('p', { className: 'vf-error-text', textContent: `Erro: ${job.erro}` }) : null,
      detailsBlock,
    ]);
  }

  function renderStudioJobsContainer() {
    const container = document.querySelector('#vf-studio-jobs-container');
    if (!container) return;

    const filteredJobs = vfState.jobs.filter(
      (job) =>
        vfState.jobsChannelFilter === 'all' ||
        String(job.channel_id) === String(vfState.jobsChannelFilter)
    );

    if (vfState.loadingJobs && !vfState.jobs.length) {
      container.replaceChildren(el('p', { className: 'vf-muted', textContent: 'Carregando jobs da fábrica...' }));
    } else if (!filteredJobs.length) {
      container.replaceChildren(
        el('div', { className: 'empty-state' }, [
          el('h2', { textContent: 'Nenhum job registrado' }),
          el('p', { textContent: 'Use o painel "Gerar Novo Vídeo" acima ou ative o Agendador Autônomo para acompanhar a fila aqui.' }),
        ])
      );
    } else {
      // Cópia de referência em documento inerte: não carrega mídia e não recebe o que o usuário digitar.
      const inert = document.implementation.createHTMLDocument('');
      const cards = filteredJobs.map((job) => {
        const card = renderJobCard(job);
        card.dataset.vfJobKey = job.job_id;
        card.vfSignature = computeJobsSignature([job]);
        card.vfPristine = inert.importNode(card, true);
        return card;
      });
      const list = container.querySelector(':scope > .vf-jobs-list');
      if (list) patchJobCards(list, cards);
      else container.replaceChildren(el('div', { className: 'vf-jobs-list' }, cards));
    }
    refreshLucide();
  }

  function renderStudioCreatePanel() {
    syncStudioWithChannel(vfState.channels.find((c) => String(c.id) === String(vfState.studioForm.channel_id)));
    const selectedTpl =
      vfState.templates.find((t) => t.id === vfState.studioForm.template_type) ||
      vfState.templates[0] ||
      null;

    const templateDesc = el('p', {
      className: 'vf-template-desc',
      textContent: selectedTpl
        ? `${selectedTpl.nome}: ${selectedTpl.descricao}`
        : 'Selecione um template de renderização Remotion.',
    });

    const selectedPresetObj = findPreset(vfState.studioForm.visual_preset);
    const paletteHost = el('div', {}, [renderPaletteSwatches(selectedPresetObj)]);

    const targetsHost = el('div', { className: 'vf-targets-row', 'data-vf-targets-row': 'true' });

    function getActiveStudioChannel() {
      return vfState.channels.find((c) => String(c.id) === String(vfState.studioForm.channel_id)) || null;
    }

    function rebuildTargetsCheckboxes() {
      const fmt = vfState.studioForm.video_format || 'long_16_9';
      const allowed = TARGETS_BY_FORMAT[fmt] || ['youtube'];
      const ch = getActiveStudioChannel();
      const summary = ch?.social_summary || {};
      vfState.studioForm.publish_targets = (vfState.studioForm.publish_targets || ['youtube']).filter((t) => allowed.includes(t));
      if (!vfState.studioForm.publish_targets.length) {
        vfState.studioForm.publish_targets = ['youtube'];
      }
      const nodes = allowed.map((netKey) => {
        const linked = Boolean(summary[netKey]);
        const checked = vfState.studioForm.publish_targets.includes(netKey);
        const labelText = fmt === 'short_9_16' ? PLATFORM_META[netKey].labelShort : PLATFORM_META[netKey].labelLong;
        return el('label', { className: `vf-target-chip ${linked ? 'is-linked' : ''}` }, [
          el('input', {
            type: 'checkbox',
            name: `publish_target_${netKey}`,
            checked,
            onChange: (e) => {
              const set = new Set(vfState.studioForm.publish_targets || []);
              if (e.target.checked) set.add(netKey);
              else set.delete(netKey);
              vfState.studioForm.publish_targets = Array.from(set);
            },
          }),
          el('span', { textContent: labelText }),
          el('span', {
            className: `vf-net-pill ${linked ? 'is-on' : ''}`,
            textContent: linked ? 'Vinculado' : 'Off',
          }),
        ]);
      });
      targetsHost.replaceChildren(...nodes);
    }

    const formatSelect = el('select', {
      name: 'video_format',
      onChange: (e) => {
        vfState.studioForm.video_format = e.target.value;
        if (e.target.value === 'short_9_16') {
          const ch = getActiveStudioChannel();
          const summary = ch?.social_summary || {};
          const linkedShorts = TARGETS_BY_FORMAT.short_9_16.filter((t) => summary[t]);
          vfState.studioForm.publish_targets = linkedShorts.length ? linkedShorts : ['youtube', 'instagram', 'facebook', 'tiktok', 'kwai'];
        } else {
          vfState.studioForm.publish_targets = ['youtube', 'facebook'];
        }
        rebuildTargetsCheckboxes();
        syncDurationLock();
      },
    }, [
      el('option', {
        value: 'long_16_9',
        selected: vfState.studioForm.video_format === 'long_16_9',
        textContent: 'Vídeo Longo (16:9 — YouTube / Facebook + Capa 1280×720)',
      }),
      el('option', {
        value: 'short_9_16',
        selected: vfState.studioForm.video_format === 'short_9_16',
        textContent: 'Curto / Shorts & Reels (9:16 — YT Shorts, IG, FB, TikTok, Kwai)',
      }),
    ]);

    const channelSelect = el('select', {
      name: 'channel_id',
      disabled: !vfState.channels.length,
      onChange: (e) => {
        vfState.studioForm.channel_id = e.target.value;
        if (syncStudioWithChannel(getActiveStudioChannel())) applyStudioState();
        rebuildTargetsCheckboxes();
      },
    }, vfState.channels.length
      ? vfState.channels.map((ch) =>
          el('option', {
            value: String(ch.id),
            selected: String(vfState.studioForm.channel_id) === String(ch.id),
            textContent: `${ch.nome} (${ch.formato || '16:9'})`,
          })
        )
      : [el('option', { value: '', textContent: 'Nenhum canal cadastrado — crie em Canais & DNA' })]);

    rebuildTargetsCheckboxes();

    const templateSelect = el('select', {
      name: 'template_type',
      onChange: (e) => {
        vfState.studioForm.template_type = e.target.value;
        if (e.target.value !== UNIVERSAL_TEMPLATE_ID) {
          vfState.studioForm.style_id = '';
          studioStyleSelect.value = '';
          stylePreviewHost.replaceChildren(renderStylePreview(''));
        }
        updateTemplateDesc(e.target.value);
        syncVideoModeVisibility(form, e.target.value);
      },
    }, buildTemplateOptions(vfState.studioForm.template_type));

    function updateTemplateDesc(templateId) {
      const tpl = vfState.templates.find((t) => t.id === templateId);
      if (tpl) templateDesc.textContent = `${tpl.nome}: ${tpl.descricao}`;
    }

    const stylePreviewHost = el('div', {}, [renderStylePreview(vfState.studioForm.style_id)]);
    const studioStyleSelect = buildStyleSelect({
      name: 'style_id',
      value: vfState.studioForm.style_id || '',
      emptyLabel: 'Padrão do canal',
      onPick: (styleId) => {
        vfState.studioForm.style_id = styleId;
        stylePreviewHost.replaceChildren(renderStylePreview(styleId));
        if (styleId && templateSelect.value !== UNIVERSAL_TEMPLATE_ID) {
          templateSelect.value = UNIVERSAL_TEMPLATE_ID;
          templateSelect.dispatchEvent(new Event('change'));
        }
      },
    });

    const slidersHost = el('div', { className: 'vf-sliders-grid' });
    function rebuildShaderSliders(presetObj) {
      const defaults = (presetObj && presetObj.shader) || {};
      const nodes = SHADER_SLIDERS.map(({ key, label }) => {
        const current =
          vfState.studioForm.shader_dirty && vfState.studioForm.shader_overrides[key] !== undefined
            ? Number(vfState.studioForm.shader_overrides[key])
            : Number(defaults[key] || 0);
        const valSpan = el('strong', { textContent: current.toFixed(2) });
        const range = el('input', {
          type: 'range',
          min: '0',
          max: '1',
          step: '0.02',
          value: String(current),
          onInput: (e) => {
            const v = Number(e.target.value);
            vfState.studioForm.shader_dirty = true;
            vfState.studioForm.shader_overrides[key] = v;
            valSpan.textContent = v.toFixed(2);
          },
        });
        return el('label', { className: 'vf-slider-field' }, [
          el('div', { className: 'vf-slider-head' }, [el('span', { textContent: label }), valSpan]),
          range,
        ]);
      });
      slidersHost.replaceChildren(...nodes);
    }
    rebuildShaderSliders(selectedPresetObj);

    const presetSelect = el('select', {
      name: 'visual_preset',
      onChange: (e) => {
        vfState.studioForm.visual_preset = e.target.value;
        vfState.studioForm.shader_dirty = false;
        vfState.studioForm.shader_overrides = {};
        const pObj = findPreset(e.target.value);
        paletteHost.replaceChildren(renderPaletteSwatches(pObj));
        rebuildShaderSliders(pObj);
      },
    }, [
      el('option', { value: '', selected: !vfState.studioForm.visual_preset, textContent: 'Padrão do canal' }),
      ...vfState.presets.map((p) =>
        el('option', { value: p.id, selected: vfState.studioForm.visual_preset === p.id, textContent: p.name })
      ),
    ]);

    const studioVoiceSelect = el('select', {
      name: 'voice_id',
      onChange: (e) => { vfState.studioForm.voice_id = e.target.value; },
    }, [
      el('option', { value: '', selected: !vfState.studioForm.voice_id, textContent: 'Voz padrão do canal' }),
      ...(vfState.savedVoices || []).map((sv) =>
        el('option', {
          value: sv.id,
          selected: vfState.studioForm.voice_id === sv.id,
          textContent: `${sv.name} (${sv.provider})`,
        })
      ),
    ]);

    const renderEngineSelect = el('select', {
      name: 'render_engine',
      onChange: (e) => { vfState.studioForm.render_engine = e.target.value; },
    }, [
      el('option', {
        value: 'auto',
        selected: (vfState.studioForm.render_engine || 'auto') === 'auto',
        textContent: 'Automático Híbrido (Blender EEVEE se instalado · senão Three.js + .glb)',
      }),
      el('option', {
        value: 'blender_eevee',
        selected: vfState.studioForm.render_engine === 'blender_eevee',
        textContent: 'Blender 3D Cinematográfico (EEVEE Next + GPU)',
      }),
      el('option', {
        value: 'threejs_glb',
        selected: vfState.studioForm.render_engine === 'threejs_glb',
        textContent: 'Three.js 3D + Modelos .glb (Rápido)',
      }),
    ]);

    const planSelect = (key, options) => el('select', {
      name: key,
      onChange: (e) => { vfState.studioForm[key] = e.target.value; },
    }, options.map(([value, label]) => el('option', { value, textContent: label, selected: vfState.studioForm[key] === value })));
    const structureSelect = planSelect('script_structure', SCRIPT_STRUCTURE_OPTIONS);
    const profileSelect = planSelect('duration_profile', DURATION_PROFILE_OPTIONS);
    const durationHint = el('small', {
      className: 'vf-help',
      'data-vf-duration-hint': 'true',
      textContent: 'Vídeos 16:9 usam automaticamente o perfil Longo',
    });
    // Em 16:9 o select só mostra "Longo"; o valor guardado não muda (o servidor força o longo).
    function syncDurationLock() {
      const isLong = vfState.studioForm.video_format !== 'short_9_16';
      if (!isLong && vfState.studioForm.duration_profile === 'long_16_9') vfState.studioForm.duration_profile = 'short_punch';
      profileSelect.disabled = isLong;
      profileSelect.value = isLong ? 'long_16_9' : vfState.studioForm.duration_profile;
      durationHint.hidden = !isLong;
    }
    syncDurationLock();
    const profileField = buildFormField('Perfil de Duração', profileSelect);
    profileField.append(durationHint);

    // Reflete nos controles já montados o que veio do canal escolhido.
    function applyStudioState() {
      formatSelect.value = vfState.studioForm.video_format;
      templateSelect.value = vfState.studioForm.template_type;
      studioStyleSelect.value = '';
      presetSelect.value = '';
      stylePreviewHost.replaceChildren(renderStylePreview(''));
      paletteHost.replaceChildren(renderPaletteSwatches(null));
      rebuildShaderSliders(null);
      updateTemplateDesc(vfState.studioForm.template_type);
      syncDurationLock();
      syncVideoModeVisibility(form, vfState.studioForm.template_type);
    }
    const briefingInput = el('textarea', {
      name: 'briefing',
      rows: '2',
      value: vfState.studioForm.briefing,
      placeholder: 'Fatos, números ou notícia (RSS) que o roteiro pode usar. Vazio: sem números.',
      onInput: (e) => { vfState.studioForm.briefing = e.target.value; },
    });

    const wanModeSelect = el('select', {
      name: 'wan_mode',
      onChange: (e) => { vfState.studioForm.wan_mode = e.target.value; },
    }, [
      ['', 'Padrão do servidor'],
      ['off', 'Desligado'],
      ['hook_only', 'Só na abertura'],
      ['broll_scenes', 'Abertura e cenas de fundo'],
    ].map(([value, textContent]) => el('option', { value, selected: (vfState.studioForm.wan_mode || '') === value, textContent })));

    const sceneModeSelect = el('select', {
      name: 'scene_mode',
      className: 'vf-pz-select',
      onChange: (e) => { vfState.studioForm.scene_mode = e.target.value; },
    }, [
      el('option', {
        value: 'realistic',
        selected: (vfState.studioForm.scene_mode || 'realistic') === 'realistic',
        textContent: '3D Realista (I:\\modelos3d)',
      }),
      el('option', {
        value: 'diorama_pz',
        selected: vfState.studioForm.scene_mode === 'diorama_pz',
        textContent: 'Diorama 2.5D Autêntico (Tiles reais do PZ)',
      }),
      el('option', {
        value: 'pz_cutscene',
        selected: vfState.studioForm.scene_mode === 'pz_cutscene',
        textContent: 'PZ Cutscene (Diorama + Personagens Estilizados/Skins PZ)',
      }),
    ]);
    const pzModeBox = forModes('pz', el('div', { className: 'vf-pz-mode-box' }, [
      el('h3', { className: 'vf-pz-mode-title', textContent: 'Configurações Project Zomboid' }),
      el('div', { className: 'vf-grid-2' }, [
      buildFormField('Modo de Cena PZ', sceneModeSelect),
      buildFormField('Índice de Tiles PZ', renderPzStatusPill()),
      buildFormField(
        'Protagonista PZ (Elenco)',
        buildProtagonistSelect(
          vfState.studioForm.protagonist_character_id || '',
          (val) => {
            vfState.studioForm.protagonist_character_id = val;
            if (val && vfState.studioForm.scene_mode !== 'pz_cutscene') {
              vfState.studioForm.scene_mode = 'pz_cutscene';
              sceneModeSelect.value = 'pz_cutscene';
              notify('Modo de cena ajustado automaticamente para PZ Cutscene.');
            }
          },
          { name: 'protagonist_character_id' }
        ),
        'Opcional: fixa o mesmo personagem customizado em todas as cenas'
      ),
      buildFormField(
        'Elenco PZ',
        el('div', { className: 'vf-char-trigger-row' }, [
          el('button', {
            type: 'button',
            className: 'button secondary',
            onClick: () => openPzCharModal(vfState.studioForm.protagonist_character_id || ''),
          }, [vfIcon('user-round-cog'), 'Elenco PZ']),
          el('span', { className: 'vf-muted', textContent: `${vfState.pzCharacters.length} salvo(s)` }),
        ])
      ),
      ]),
    ]));

    const temaInput = el('input', {
      type: 'text',
      name: 'tema',
      value: vfState.studioForm.tema || '',
      placeholder: 'Ex.: Os 3 erros que matam iniciantes na primeira noite',
      onInput: (e) => { vfState.studioForm.tema = e.target.value; },
    });

    const scriptTextarea = el('textarea', {
      className: 'vf-code-area vf-code-small',
      name: 'roteiro_manual',
      rows: '4',
      value: vfState.studioForm.roteiro_manual || '',
      placeholder: 'Opcional: cole um roteiro JSON pronto (sobrescreve a geração automática).',
      onInput: (e) => { vfState.studioForm.roteiro_manual = e.target.value; },
    });

    const form = el('form', { className: 'vf-studio-create', onSubmit: handleCreateVideoJob }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Gerar Novo Vídeo' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Pipeline completo: Roteiro → TTS + BGM (-14 LUFS) → Remotion 2D/3D + Shaders GLSL + SFX + B-Rolls → Thumbnail 1280×720 + SEO.',
          }),
        ]),
        el('button', {
          type: 'submit',
          className: 'button lime',
          disabled: vfState.creatingJob || !vfState.channels.length,
        }, [vfIcon(vfState.creatingJob ? 'loader-circle' : 'clapperboard'), vfState.creatingJob ? 'Iniciando...' : 'Gerar Vídeo']),
      ]),

      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Formato do Vídeo *', formatSelect),
        buildFormField('Destinos de Publicação (filtrados pelo formato)', targetsHost),
      ]),

      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Canal *', channelSelect),
        buildFormField('Modelo de Vídeo *', templateSelect),
        forModes('universal', el('div', {}, [buildFormField(styleCountLabel(), studioStyleSelect), stylePreviewHost])),
        forModes('universal', buildFormField('Elenco do canal', el('button', {
          type: 'button',
          className: 'button secondary',
          disabled: !vfState.channels.length,
          onClick: () => {
            const id = String(form.querySelector('[name="channel_id"]')?.value || '');
            const chosen = vfState.channels.find((c) => String(c.id) === id) || vfState.channels[0];
            window.openCastPanel(chosen.slug, chosen.name || chosen.nome || chosen.slug);
          },
        }, [vfIcon('users-round'), 'Personagens fixos']), 'Aparência e modelo 3D que se repetem em todos os vídeos do canal')),
        forModes('pz classic', buildFormField('Filtro / Shader', presetSelect)),
        buildFormField('Voz da narração (Biblioteca)', studioVoiceSelect),
        forModes('pz', buildFormField('Renderizador 3D (Project Zomboid)', renderEngineSelect, 'Apenas para Project Zomboid; estilos 3D do Estúdio Multi-Estilo já rodam em Three.js.')),
        forModes('universal', buildFormField('Clipes por IA (Wan 2.2)', wanModeSelect, 'Só no Estúdio Multi-Estilo, com um ComfyUI aberto; sem ele o vídeo sai normalmente')),
      ]),

      buildFormField('Tema do vídeo *', temaInput),

      forModes('universal', el('div', { className: 'vf-grid-2' }, [
        buildFormField('Estrutura de Roteiro', structureSelect),
        profileField,
      ])),
      forModes('universal', buildFormField('Briefing de fatos (opcional)', briefingInput)),

      pzModeBox,

      forModes('pz classic', paletteHost),
      templateDesc,

      forModes('pz classic', el('details', {}, [
        el('summary', { className: 'vf-field-label', textContent: 'Ajuste Fino do Filtro / Shader (opcional)' }),
        slidersHost,
      ])),

      el('div', { className: 'vf-checks-row' }, [
        buildCheckboxField(
          'modo_teste_rapido',
          'Modo Teste Rápido (sem LLM, ~5s)',
          vfState.studioForm.modo_teste_rapido,
          (e) => { vfState.studioForm.modo_teste_rapido = Boolean(e.target.checked); }
        ),
        buildCheckboxField(
          'pause_after_script',
          'Pausar após roteiro (revisar antes de gastar voz e render)',
          vfState.studioForm.pause_after_script,
          (e) => { vfState.studioForm.pause_after_script = Boolean(e.target.checked); }
        ),
        buildCheckboxField(
          'anti_hallucination',
          'Proteção Anti-Alucinação & Checkpoints por cena',
          vfState.studioForm.anti_hallucination,
          (e) => { vfState.studioForm.anti_hallucination = Boolean(e.target.checked); }
        ),
      ]),

      el('details', {}, [
        el('summary', { className: 'vf-field-label', textContent: 'Roteiro JSON manual (opcional)' }),
        el('div', { style: 'margin-top: 8px;' }, [scriptTextarea]),
      ]),
    ]);

    syncVideoModeVisibility(form, vfState.studioForm.template_type);
    return el('section', { className: 'panel vf-panel', id: 'vf-studio-create-panel' }, [form]);
  }

  async function handleUpload3DModel(box, button) {
    const role = box.querySelector('[name="model3d_role"]')?.value || 'survivor';
    const fileInput = box.querySelector('input[type="file"]');
    const localPath = box.querySelector('[name="model3d_local_path"]')?.value?.trim() || '';
    const file = fileInput?.files?.[0];
    if (!file && !localPath) {
      notify('Selecione um arquivo .glb/.fbx ou informe o caminho local.');
      return;
    }
    button.disabled = true;
    const orig = button.textContent;
    button.textContent = 'Salvando...';
    try {
      let res;
      if (file) {
        const fd = new FormData();
        fd.append('role', role);
        fd.append('file', file);
        res = await apiJson(`/api/video-factory/3d/models/upload?role=${encodeURIComponent(role)}`, {
          method: 'POST',
          body: fd,
        });
      } else {
        res = await apiJson('/api/video-factory/3d/models/upload', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ role, local_path: localPath }),
        });
      }
      vfState.engine3dStatus = res.status || vfState.engine3dStatus;
      notify(`Modelo 3D "${res.model?.filename}" adicionado em "${role}".`);
      render3DEngineCard();
    } catch (error) {
      notify(`Falha ao adicionar modelo 3D: ${error.message}`);
    } finally {
      button.disabled = false;
      button.textContent = orig;
    }
  }

  async function handleDelete3DModel(role, filename) {
    if (!window.confirm(`Remover modelo 3D "${filename}" (${role})?`)) return;
    try {
      const res = await apiJson('/api/video-factory/3d/models/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role, filename }),
      });
      vfState.engine3dStatus = res.status || vfState.engine3dStatus;
      notify(`Modelo 3D "${filename}" removido.`);
      render3DEngineCard();
    } catch (error) {
      notify(`Erro ao remover modelo 3D: ${error.message}`);
    }
  }

  function render3DEngineCard() {
    const host = document.querySelector('#vf-3d-host');
    if (!host) return;
    const st = vfState.engine3dStatus || {
      blender_installed: false,
      blender_version: '',
      recommended_engine: 'threejs_glb',
      total_models: 0,
      glb_models_count: 0,
      models_by_role: {},
      install_hint: '',
    };
    const roleLabels = {
      survivor: 'Sobrevivente (survivor)',
      zombie: 'Zumbi / Inimigo (zombie)',
      vehicle: 'Veículo (vehicle)',
      building: 'Prédio / Safehouse (building)',
      prop: 'Objeto / Prop (prop)',
      environment: 'Cenário (environment)',
    };
    const formBox = el('div', { className: 'vf-form', style: 'margin-top: 10px;' });
    const uploadBtn = el('button', {
      type: 'button',
      className: 'button lime',
      onClick: () => handleUpload3DModel(formBox, uploadBtn),
    }, [vfIcon('box'), 'Adicionar Modelo 3D']);

    formBox.append(
      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Papel na cena 3D', el('select', { name: 'model3d_role' }, Object.entries(roleLabels).map(([val, lbl]) =>
          el('option', { value: val, textContent: lbl })
        ))),
        buildFormField('Enviar arquivo (.glb, .gltf, .fbx, .obj)', el('input', { type: 'file', accept: '.glb,.gltf,.fbx,.obj,.blend', className: 'vf-file-input' })),
        buildFormField('Ou caminho local no PC', el('input', { type: 'text', name: 'model3d_local_path', placeholder: 'C:\\modelos\\survivor.glb' })),
      ]),
      el('div', { className: 'vf-actions' }, [uploadBtn])
    );

    const allModels = [];
    Object.entries(st.models_by_role || {}).forEach(([role, items]) => {
      (items || []).forEach((it) => allModels.push({ ...it, role }));
    });

    const modelsList = allModels.length
      ? el('div', { className: 'vf-asset-list', style: 'margin-top: 10px;' }, allModels.map((m) =>
          el('div', { className: 'vf-ref-head' }, [
            el('div', { className: 'vf-actions' }, [
              el('span', { className: 'vf-badge vf-badge-ok', textContent: m.role }),
              el('strong', { textContent: m.filename }),
              el('span', { className: 'vf-muted', textContent: `${formatBytes(m.size_bytes)} · ${m.threejs_compatible ? 'Blender + Three.js' : 'Blender'}` }),
            ]),
            el('button', {
              type: 'button',
              className: 'button danger',
              onClick: () => handleDelete3DModel(m.role, m.filename),
            }, [vfIcon('trash-2'), 'Remover']),
          ])
        ))
      : el('p', { className: 'vf-muted', textContent: 'Nenhum modelo .glb/.fbx cadastrado ainda. Envie modelos gratuitos (Mixamo, Sketchfab CC0, Kenney) para substituir automaticamente os personagens e carros na cena 3D!' });

    host.replaceChildren(
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Motor 3D Híbrido (Blender EEVEE Next + Modelos .glb)' }),
          el('p', {
            className: 'vf-muted',
            textContent: st.blender_installed
              ? `Blender detectado (${st.blender_version || 'ok'}) · Render cinematográfico EEVEE Next ativo + fallback Three.js .glb.`
              : (st.install_hint || 'Blender não detectado; usando Three.js + modelos .glb automaticamente.'),
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
          el('span', {
            className: `vf-badge ${st.blender_installed ? 'vf-badge-ok' : 'vf-badge-warn'}`,
            textContent: st.blender_installed ? `Blender: ${st.blender_version || 'Pronto'}` : 'Blender: Não instalado (usando Three.js)',
          }),
          el('span', {
            className: `vf-badge ${st.total_models > 0 ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            textContent: `Modelos 3D: ${st.total_models || 0}`,
          }),
        ]),
      ]),
      el('details', {}, [
        el('summary', { className: 'vf-field-label', textContent: `Gerenciar Biblioteca de Modelos 3D (.glb / .fbx) (${allModels.length})` }),
        modelsList,
        formBox,
      ])
    );
    refreshLucide();
  }

  async function handleGenerateIsoSprites() {
    const form = vfState.isoForm;
    if (!form.model_path) {
      notify('Selecione um modelo 3D da biblioteca antes de gerar sprites.');
      return;
    }
    form.generating = true;
    form.error = '';
    form.open = true;
    renderIsoSpritesCard();
    try {
      const selectedModel = (vfState.library3d.models || []).find((m) => m.path === form.model_path);
      const baseName = (selectedModel ? selectedModel.name : 'sprite').replace(/[^a-zA-Z0-9_-]+/g, '_') || 'sprite';
      const batch = `${baseName}_${form.directions}dir_${Date.now().toString(36).slice(-5)}`;
      const isAnim = form.mode === 'animated';
      const payload = {
        batch,
        items: [
          {
            name: baseName,
            path: form.model_path,
            fit_height: 2.0,
          },
        ],
        directions: Number(form.directions) === 8 ? 8 : 4,
        action: isAnim ? String(form.action || '').trim() : '',
        anim_path: String(form.anim_path || '').trim(),
        strip_root_motion: Boolean(form.strip_root_motion),
        frames: isAnim ? Math.max(2, Number(form.frames || 4)) : 1,
        cell_width: 128,
        cell_height: 256,
        columns: 8,
        build_sheet: Boolean(form.build_sheet),
      };
      const res = await apiJson('/api/video-factory/3d/iso-sprites', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      form.result = { ...res, cacheBust: Date.now() };
      notify(`Sprites isométricos gerados com sucesso (${(res.directions || []).length} direções).`);
    } catch (error) {
      form.error = error.message || 'Erro desconhecido ao gerar sprites isométricos.';
      notify(`Falha ao gerar sprites isométricos: ${form.error}`);
    } finally {
      form.generating = false;
      renderIsoSpritesCard();
    }
  }

  function renderIsoSpritesCard() {
    const host = document.querySelector('#vf-iso-sprites-host');
    if (!host) return;
    const form = vfState.isoForm;
    const libModels = Array.isArray(vfState.library3d.models) ? vfState.library3d.models : [];
    const libAnims = Array.isArray(vfState.library3d.animations) ? vfState.library3d.animations : [];
    const groups = Array.from(new Set(libModels.map((m) => m.group || 'outros'))).sort();
    const filterText = String(form.filter || '').trim().toLowerCase();
    const filteredModels = libModels.filter((m) => {
      if (form.group !== 'all' && (m.group || 'outros') !== form.group) return false;
      if (filterText && !(`${m.name} ${m.rel_path || ''}`.toLowerCase().includes(filterText))) return false;
      return true;
    });
    if (filteredModels.length && !filteredModels.some((m) => m.path === form.model_path)) {
      form.model_path = filteredModels[0].path;
    }

    const blenderReady = Boolean((vfState.engine3dStatus || {}).blender_installed);
    const modelSelect = el('select', {
      className: 'vf-iso-select',
      value: form.model_path,
      onChange: (ev) => { form.model_path = ev.target.value; },
    }, filteredModels.length
      ? filteredModels.map((m) =>
          el('option', {
            value: m.path,
            selected: m.path === form.model_path,
            textContent: `[${m.group || 'geral'}] ${m.name}${m.ext || ''}`,
          })
        )
      : [el('option', { value: '', textContent: 'Nenhum modelo encontrado para o filtro atual' })]
    );

    const groupSelect = el('select', {
      className: 'vf-iso-select',
      onChange: (ev) => {
        form.group = ev.target.value;
        form.open = true;
        renderIsoSpritesCard();
      },
    }, [
      el('option', { value: 'all', selected: form.group === 'all', textContent: 'Todos os grupos' }),
      ...groups.map((g) => el('option', { value: g, selected: form.group === g, textContent: g })),
    ]);

    const filterInput = el('input', {
      type: 'text',
      placeholder: 'Filtrar modelo (ex.: Barrel, Car, survivor)...',
      value: form.filter,
      onInput: (ev) => {
        form.filter = ev.target.value;
        form.open = true;
        const pos = ev.target.selectionStart || 0;
        renderIsoSpritesCard();
        const nextInput = host.querySelector('.vf-iso-filter-input');
        if (nextInput) {
          nextInput.focus();
          try { nextInput.setSelectionRange(pos, pos); } catch (_) {}
        }
      },
      className: 'vf-iso-filter-input',
    });

    const dirSelect = el('select', {
      className: 'vf-iso-select',
      onChange: (ev) => { form.directions = Number(ev.target.value) === 8 ? 8 : 4; },
    }, [
      el('option', { value: '4', selected: Number(form.directions) === 4, textContent: '4 direções (S/W/N/E)' }),
      el('option', { value: '8', selected: Number(form.directions) === 8, textContent: '8 direções (N/NE/E/SE/S/SW/W/NW)' }),
    ]);

    const modeSelect = el('select', {
      className: 'vf-iso-select',
      onChange: (ev) => {
        form.mode = ev.target.value === 'animated' ? 'animated' : 'static';
        form.open = true;
        renderIsoSpritesCard();
      },
    }, [
      el('option', { value: 'static', selected: form.mode !== 'animated', textContent: 'Estático (1 frame)' }),
      el('option', { value: 'animated', selected: form.mode === 'animated', textContent: 'Animado (N frames da Action)' }),
    ]);

    const animSelect = el('select', {
      className: 'vf-iso-select',
      value: form.anim_path,
      onChange: (ev) => {
        form.anim_path = ev.target.value;
        if (form.anim_path && form.mode !== 'animated') {
          form.mode = 'animated';
          form.open = true;
          renderIsoSpritesCard();
        }
      },
    }, [
      el('option', { value: '', selected: !form.anim_path, textContent: 'Nenhuma (animação própria do modelo)' }),
      ...libAnims.map((a) =>
        el('option', {
          value: a.path,
          selected: a.path === form.anim_path,
          textContent: `[${a.category || 'other'}] ${a.name}`,
        })
      ),
    ]);

    const inPlaceCheckbox = el('label', { className: 'vf-check vf-iso-check' }, [
      el('input', {
        type: 'checkbox',
        checked: Boolean(form.strip_root_motion),
        onChange: (ev) => { form.strip_root_motion = Boolean(ev.target.checked); },
      }),
      el('span', { textContent: 'Travar no lugar (In Place automático — preserva balanço vertical)' }),
    ]);

    const animFields = form.mode === 'animated'
      ? el('div', { className: 'vf-grid-2', style: 'margin-top: 8px;' }, [
          buildFormField('Action (opcional / auto)', el('input', {
            type: 'text',
            value: form.action,
            placeholder: 'Ex.: walk, idle, run (vazio = automático)',
            onInput: (ev) => { form.action = ev.target.value; },
          })),
          buildFormField('Qtd. de frames por direção', el('input', {
            type: 'number',
            min: '2',
            max: '32',
            value: String(form.frames || 4),
            onInput: (ev) => { form.frames = Math.max(2, Math.min(32, Number(ev.target.value) || 4)); },
          })),
        ])
      : null;

    const sheetCheckbox = el('label', { className: 'vf-check vf-iso-check' }, [
      el('input', {
        type: 'checkbox',
        checked: Boolean(form.build_sheet),
        onChange: (ev) => { form.build_sheet = Boolean(ev.target.checked); },
      }),
      el('span', { textContent: 'Montar Spritesheet 128×256 (8 colunas) + Atlas JSON automaticamente' }),
    ]);

    const generateBtn = el('button', {
      type: 'button',
      className: 'button lime',
      disabled: form.generating || !blenderReady || !filteredModels.length,
      onClick: () => handleGenerateIsoSprites(),
    }, [vfIcon(form.generating ? 'loader' : 'grid'), form.generating ? 'Renderizando no Blender...' : 'Gerar Sprites Isométricos']);

    const progressEl = form.generating
      ? el('p', { className: 'vf-muted vf-iso-progress', textContent: 'Executando Blender headless (EEVEE ortográfico) e recortando sprites... aguarde.' })
      : null;

    const errorEl = form.error
      ? el('p', { className: 'vf-iso-error', textContent: `Erro: ${form.error}` })
      : null;

    let resultBlock = null;
    if (form.result) {
      const bust = `?t=${form.result.cacheBust || Date.now()}`;
      const entries = [];
      (form.result.sprites || []).forEach((item) => {
        if (Array.isArray(item.entries) && item.entries.length) {
          item.entries.forEach((ent) => entries.push({ ...ent, actionUsed: item.action_used || '' }));
        } else if (item.urls && typeof item.urls === 'object') {
          Object.entries(item.urls).forEach(([dir, url]) => {
            entries.push({ file: `${item.name}_${dir}.png`, direction: dir, frame: 1, url, w: 0, h: 0 });
          });
        }
      });

      const sheet = form.result.sheet;
      const sheetActions = sheet && isSafeHref(sheet.sheet_url) && isSafeHref(sheet.atlas_url)
        ? el('div', { className: 'vf-actions vf-iso-toolbar' }, [
            el('a', { href: `${sheet.sheet_url}${bust}`, target: '_blank', rel: 'noopener noreferrer', className: 'button secondary' }, [vfIcon('image'), 'Abrir sheet.png']),
            el('a', { href: `${sheet.sheet_url}${bust}`, download: `${form.result.batch || 'sprites'}_sheet.png`, className: 'button secondary' }, [vfIcon('download'), 'Baixar sheet.png']),
            el('a', { href: `${sheet.atlas_url}${bust}`, target: '_blank', rel: 'noopener noreferrer', className: 'button secondary' }, [vfIcon('braces'), 'Abrir atlas.json']),
            el('span', {
              className: 'vf-badge vf-badge-ok',
              textContent: `${sheet.sheet_width}×${sheet.sheet_height}px · ${sheet.count} sprites · ${sheet.columns} col`,
            }),
          ])
        : null;

      const contactBlock = sheet && isSafeHref(sheet.contact_sheet_url)
        ? el('div', { className: 'vf-iso-contact-wrap' }, [
            el('span', { className: 'vf-field-label', textContent: 'Folha de Contato (contact_sheet.png)' }),
            el('img', {
              src: `${sheet.contact_sheet_url}${bust}`,
              alt: 'Folha de contato dos sprites isométricos',
              className: 'vf-iso-contact-img',
            }),
          ])
        : null;

      const previewGrid = entries.length
        ? el('div', { className: 'vf-iso-grid' }, entries.filter((ent) => isSafeHref(ent.url)).map((ent) =>
            el('div', { className: 'vf-iso-sprite-card' }, [
              el('div', { className: 'vf-iso-sprite-thumb' }, [
                el('img', {
                  src: `${ent.url}${bust}`,
                  alt: `${ent.direction} f${ent.frame || 1}`,
                  loading: 'lazy',
                }),
              ]),
              el('div', { className: 'vf-iso-sprite-meta' }, [
                el('strong', { textContent: (ent.frame || 1) > 1 ? `${ent.direction} / f${String(ent.frame).padStart(2, '0')}` : (ent.direction || ent.file) }),
                ent.w && ent.h ? el('span', { className: 'vf-muted', textContent: `${ent.w}×${ent.h}px` }) : null,
              ]),
            ])
          ))
        : null;

      resultBlock = el('div', { className: 'vf-iso-result' }, [
        el('div', { className: 'vf-panel-head' }, [
          el('h3', { textContent: `Lote: ${form.result.batch}` }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: `${entries.length} sprite(s) recortado(s)` }),
        ]),
        sheetActions,
        contactBlock,
        previewGrid,
      ]);
    }

    const detailsEl = el('details', {
      className: 'vf-iso-details',
      open: Boolean(form.open),
      onToggle: (ev) => { form.open = Boolean(ev.target.open); },
    }, [
      el('summary', { className: 'vf-iso-summary' }, [
        el('span', { className: 'vf-field-label', textContent: 'Gerador de Sprites Isométricos & Tileset (Blender)' }),
        el('div', { className: 'vf-actions' }, [
          el('span', { className: `vf-badge ${blenderReady ? 'vf-badge-ok' : 'vf-badge-warn'}`, textContent: blenderReady ? 'Blender Pronto' : 'Blender Offline' }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: `${libModels.length} modelo(s) em biblioteca` }),
        ]),
      ]),
      el('div', { className: 'vf-form vf-iso-body' }, [
        el('p', {
          className: 'vf-muted',
          textContent: `Gere sprites PNG recortados (câmera ortográfica padrão PZ 60°/0°/45°) e monte automaticamente sheet.png (128×256, 8 col), contact_sheet.png e atlas.json. Pasta: ${vfState.library3d.root || 'I:\\modelos3d'}`,
        }),
        el('div', { className: 'vf-grid-3' }, [
          buildFormField('Buscar modelo', filterInput),
          buildFormField('Grupo', groupSelect),
          buildFormField('Modelo 3D (.glb/.gltf/.fbx/.obj)', modelSelect),
        ]),
        el('div', { className: 'vf-grid-2', style: 'margin-top: 8px;' }, [
          buildFormField('Direções', dirSelect),
          buildFormField('Modo de captura', modeSelect),
        ]),
        el('div', { className: 'vf-grid-2', style: 'margin-top: 8px;' }, [
          buildFormField(`Animação Mixamo (.fbx · ${libAnims.length})`, animSelect),
          el('div', { style: 'display:flex;align-items:flex-end;padding-bottom:6px;' }, [inPlaceCheckbox]),
        ]),
        animFields,
        el('div', { className: 'vf-iso-controls-footer' }, [sheetCheckbox, generateBtn]),
        progressEl,
        errorEl,
        resultBlock,
      ]),
    ]);

    host.replaceChildren(detailsEl);
    refreshLucide();
  }

  function drawFabricaEstudio() {
    const appView = document.querySelector('#app-view');
    if (!appView) return;

    const root = el('div', { className: 'view-card active vf-view' });

    const channelFilterSelect = el('select', {
      className: 'vf-select-inline',
      'aria-label': 'Filtrar jobs por canal',
      onChange: (event) => {
        vfState.jobsChannelFilter = event.target.value;
        renderStudioJobsContainer();
      },
    }, [
      el('option', { value: 'all', selected: vfState.jobsChannelFilter === 'all', textContent: 'Todos os canais' }),
      ...vfState.channels.map((ch) =>
        el('option', {
          value: String(ch.id),
          selected: String(vfState.jobsChannelFilter) === String(ch.id),
          textContent: ch.nome,
        })
      ),
    ]);

    root.appendChild(
      el('div', { className: 'page-header' }, [
        el('div', {}, [
          el('span', { className: 'eyebrow', textContent: 'Fábrica de vídeos / estúdio & fila' }),
          el('h1', { textContent: 'Estúdio, Shaders, SFX & Automação' }),
          el('p', { textContent: 'Organize sua biblioteca de SFX, aplique presets visuais/shaders GLSL e controle toda a produção multi-canal.' }),
        ]),
        el('div', { className: 'header-actions' }, [
          channelFilterSelect,
          el('button', {
            type: 'button',
            className: 'button secondary',
            onClick: () => loadStudioData(vfState.activeRenderToken, true),
          }, [vfIcon('refresh-cw'), 'Atualizar fila']),
        ]),
      ])
    );

    root.appendChild(el('section', { className: 'panel vf-panel', id: 'vf-scheduler-host' }));
    root.appendChild(el('section', { className: 'panel vf-panel', id: 'vf-sfx-host' }));
    root.appendChild(el('section', { className: 'panel vf-panel', id: 'vf-3d-host' }));
    root.appendChild(el('section', { className: 'panel vf-panel', id: 'vf-iso-sprites-host' }));
    root.appendChild(renderStudioCreatePanel());

    const jobsSection = el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('h2', { textContent: 'Fila e histórico de jobs' }),
      ]),
      el('div', { id: 'vf-studio-jobs-container' }),
    ]);

    root.appendChild(jobsSection);
    root.appendChild(el('div', { id: 'vf-regen-modal-host' }));
    root.appendChild(el('div', { id: 'vf-char-modal-host' }));
    appView.replaceChildren(root);
    renderSchedulerCard();
    renderSfxOrganizerCard();
    render3DEngineCard();
    renderIsoSpritesCard();
    renderStudioJobsContainer();
    renderRegenerateModal();
    renderPzCharModal();
    refreshLucide();
  }

  function openRegenerateModal(job) {
    vfState.regenModal = {
      job,
      mode: 'visual_only',
      force_blender: true,
      scene_mode: '',
      template_type: '',
      visual_preset: '',
      style_id: '',
      protagonist_character_id: null,
      submitting: false,
      error: '',
    };
    renderRegenerateModal();
  }

  function closeRegenerateModal() {
    vfState.regenModal = null;
    renderRegenerateModal();
  }

  async function handleConfirmRegenerate() {
    const m = vfState.regenModal;
    if (!m || !m.job || m.submitting) return;
    m.submitting = true;
    m.error = '';
    renderRegenerateModal();
    try {
      const payload = {
        mode: m.mode || 'visual_only',
        force_blender: Boolean(m.force_blender),
      };
      // Controles de PZ escondidos não viram override.
      const isPz = (m.template_type || m.job.template_type) === PZ_TEMPLATE_ID;
      if (isPz && m.scene_mode) payload.scene_mode = m.scene_mode;
      if (m.template_type) payload.template_type = m.template_type;
      if (m.visual_preset) payload.visual_preset = m.visual_preset;
      if (m.style_id) payload.style_id = m.style_id;
      if (isPz && m.protagonist_character_id !== null && m.protagonist_character_id !== undefined) {
        payload.protagonist_character_id = m.protagonist_character_id;
      }
      const res = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(m.job.job_id)}/regenerate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const note = res.fallback_reason ? ` (${res.fallback_reason})` : '';
      notify(`Nova geração iniciada: ${res.job_id}${note}`);
      vfState.regenModal = null;
      renderRegenerateModal();
      await loadStudioData(vfState.activeRenderToken, true);
    } catch (error) {
      m.submitting = false;
      m.error = error.message || 'Falha ao iniciar regeneração.';
      renderRegenerateModal();
    }
  }

  async function handleLoadJobIntoForm(job) {
    try {
      const detail = await apiJson(`/api/video-factory/jobs/${encodeURIComponent(job.job_id)}`, { cache: 'no-store' });
      const data = detail.job || detail;
      const fmt = data.format || data.video_format || 'long_16_9';
      vfState.studioForm.channel_id = String(data.channel_id || vfState.studioForm.channel_id || '');
      vfState.studioForm.tema = data.topic || data.tema || data.yt_title || '';
      vfState.studioForm.video_format = fmt;
      vfState.studioForm.publish_targets = Array.isArray(data.platforms || data.publish_targets) && (data.platforms || data.publish_targets).length
        ? [...(data.platforms || data.publish_targets)]
        : ['youtube'];
      vfState.studioForm.template_type = data.template || data.template_type || 'dna_2d';
      vfState.studioForm.visual_preset = data.visual_preset || '';
      vfState.studioForm.style_id = data.style_id || '';
      // Fora do PZ o job guarda `realistic` por padrão; isso não é uma escolha do usuário.
      vfState.studioForm.scene_mode = vfState.studioForm.template_type === PZ_TEMPLATE_ID && data.scene_mode ? data.scene_mode : 'pz_cutscene';
      const jobChannel = vfState.channels.find((c) => String(c.id) === vfState.studioForm.channel_id);
      if (jobChannel) vfState.studioForm.channel_signature = channelSignature(jobChannel);
      vfState.studioForm.protagonist_character_id = data.protagonist_character_id || '';
      vfState.studioForm.render_engine = data.render_engine || 'auto';
      vfState.studioForm.wan_mode = data.wan_mode || '';
      vfState.studioForm.voice_id = data.voice_id || '';
      vfState.studioForm.shader_overrides = {};
      vfState.studioForm.shader_dirty = false;
      const scriptObj = data.script || data.roteiro;
      vfState.studioForm.roteiro_manual = scriptObj ? JSON.stringify(scriptObj, null, 2) : '';
      drawFabricaEstudio();
      const panel = document.querySelector('#vf-studio-create-panel');
      if (panel) {
        if (scriptObj) {
          const detailsList = panel.querySelectorAll('details');
          if (detailsList.length) detailsList[detailsList.length - 1].open = true;
        }
        panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      notify(`Parâmetros e roteiro de ${job.job_id} carregados no formulário.`);
    } catch (error) {
      notify(`Erro ao carregar job no formulário: ${error.message}`);
    }
  }

  function renderRegenerateModal() {
    const host = document.querySelector('#vf-regen-modal-host');
    if (!host) return;
    const m = vfState.regenModal;
    if (!m || !m.job) {
      host.replaceChildren();
      return;
    }

    const modeOptions = [
      {
        id: 'visual_only',
        title: 'Só visual (rápido)',
        desc: 'Mantém roteiro e voz já gravada; re-renderiza Blender/Remotion/Capa.',
      },
      {
        id: 'audio_and_visual',
        title: 'Voz + Visual',
        desc: 'Mantém o mesmo roteiro; regrava áudio (VoxCPM2/TTS) e re-renderiza tudo.',
      },
      {
        id: 'full',
        title: 'Do zero',
        desc: 'Gera novo roteiro, áudio e visual com a mesma configuração.',
      },
    ];

    const radioCards = modeOptions.map((opt) =>
      el('label', { className: `vf-regen-option ${m.mode === opt.id ? 'is-selected' : ''}` }, [
        el('input', {
          type: 'radio',
          name: 'vf_regen_mode',
          value: opt.id,
          checked: m.mode === opt.id,
          onChange: () => {
            m.mode = opt.id;
            m.force_blender = opt.id === 'visual_only';
            renderRegenerateModal();
          },
        }),
        el('div', { className: 'vf-regen-option-text' }, [
          el('strong', { textContent: opt.title }),
          el('span', { className: 'vf-muted', textContent: opt.desc }),
        ]),
      ])
    );

    const sceneModeSelect = el('select', {
      className: 'vf-regen-select',
      onChange: (ev) => { m.scene_mode = ev.target.value; },
    }, [
      el('option', { value: '', selected: !m.scene_mode, textContent: `Manter atual (${formatSceneModeLabel(m.job.scene_mode)})` }),
      el('option', { value: 'diorama_pz', selected: m.scene_mode === 'diorama_pz', textContent: 'Diorama 2.5D (Tiles PZ)' }),
      el('option', { value: 'pz_cutscene', selected: m.scene_mode === 'pz_cutscene', textContent: 'PZ Cutscene (Diorama + Personagens Estilizados/Skins PZ)' }),
      el('option', { value: 'realistic', selected: m.scene_mode === 'realistic', textContent: '3D Realista (I:\\modelos3d)' }),
    ]);

    const templateSelect = el('select', {
      className: 'vf-regen-select',
      onChange: (ev) => {
        m.template_type = ev.target.value;
        if (m.style_id && m.template_type !== UNIVERSAL_TEMPLATE_ID) {
          m.style_id = '';
          regenStyleSelect.value = '';
        }
        syncVideoModeVisibility(card, m.template_type || m.job.template_type || 'dna_2d');
      },
    }, [
      el('option', { value: '', selected: !m.template_type, textContent: `Manter atual (${m.job.template_type || 'dna_2d'})` }),
      ...buildTemplateOptions(m.template_type),
    ]);

    const presetSelect = el('select', {
      className: 'vf-regen-select',
      onChange: (ev) => { m.visual_preset = ev.target.value; },
    }, [
      el('option', { value: '', selected: !m.visual_preset, textContent: `Manter atual (${m.job.visual_preset || 'padrão'})` }),
      ...vfState.presets.map((p) =>
        el('option', { value: p.id, selected: m.visual_preset === p.id, textContent: p.name || p.id })
      ),
    ]);

    const regenStyleSelect = buildStyleSelect({
      className: 'vf-regen-select',
      value: m.style_id || '',
      emptyLabel: `Manter atual (${(findStyle(m.job.style_id) || {}).nome || 'nenhum'})`,
      onPick: (styleId) => {
        m.style_id = styleId;
        if (styleId) {
          m.template_type = UNIVERSAL_TEMPLATE_ID;
          templateSelect.value = UNIVERSAL_TEMPLATE_ID;
          syncVideoModeVisibility(card, UNIVERSAL_TEMPLATE_ID);
        }
      },
    });

    const forceCheck = el('label', { className: 'vf-check' }, [
      el('input', {
        type: 'checkbox',
        checked: Boolean(m.force_blender),
        onChange: (ev) => { m.force_blender = Boolean(ev.target.checked); },
      }),
      el('span', { textContent: 'Forçar novo render do Blender (ignorar cache de cenas)' }),
    ]);

    const regenProtSelect = el('select', {
      className: 'vf-regen-select',
      onChange: (ev) => {
        m.protagonist_character_id = ev.target.value === '__keep__' ? null : ev.target.value;
      },
    }, [
      el('option', {
        value: '__keep__',
        selected: m.protagonist_character_id === null,
        textContent: `Manter atual (${m.job.protagonist_character_id || 'Automático'})`,
      }),
      el('option', {
        value: '',
        selected: m.protagonist_character_id === '',
        textContent: 'Automático (padrão)',
      }),
      ...vfState.pzCharacters.map((ch) =>
        el('option', {
          value: ch.id,
          selected: m.protagonist_character_id === ch.id,
          textContent: `${ch.name} (${ch.role === 'zombie' ? 'Zumbi' : 'Sobrevivente'} · ${ch.gender === 'female' ? 'Fem.' : 'Masc.'})`,
        })
      ),
    ]);

    const card = el('div', {
      className: 'vf-modal-card',
      onClick: (ev) => ev.stopPropagation(),
    }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h3', { textContent: 'Gerar vídeo novamente' }),
          el('p', { className: 'vf-muted', textContent: `Origem: ${m.job.yt_title || m.job.tema || m.job.job_id} (${m.job.job_id})` }),
        ]),
        el('button', { type: 'button', className: 'button secondary', onClick: closeRegenerateModal }, [vfIcon('x'), 'Fechar']),
      ]),
      el('div', { className: 'vf-regen-modes' }, radioCards),
      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Modelo de Vídeo *', templateSelect),
        forModes('universal', buildFormField(styleCountLabel(), regenStyleSelect)),
        forModes('pz classic', buildFormField('Filtro / Shader', presetSelect)),
      ]),
      forModes('pz', el('div', { className: 'vf-pz-mode-box' }, [
        el('h3', { className: 'vf-pz-mode-title', textContent: 'Configurações Project Zomboid' }),
        el('div', { className: 'vf-grid-2' }, [
          buildFormField('Modo de Cena PZ', sceneModeSelect),
          buildFormField('Protagonista PZ', regenProtSelect),
        ]),
        forceCheck,
      ])),
      m.fallbackReason ? el('p', { className: 'vf-muted', textContent: m.fallbackReason }) : null,
      m.error ? el('p', { className: 'vf-error-text', textContent: `Erro: ${m.error}` }) : null,
      el('div', { className: 'vf-modal-actions' }, [
        el('button', { type: 'button', className: 'button secondary', disabled: m.submitting, onClick: closeRegenerateModal }, ['Cancelar']),
        el('button', { type: 'button', className: 'button lime', disabled: m.submitting, onClick: handleConfirmRegenerate }, [
          vfIcon(m.submitting ? 'loader-circle' : 'refresh-cw'),
          m.submitting ? 'Iniciando...' : 'Iniciar nova geração',
        ]),
      ]),
    ]);

    const backdrop = el('div', {
      className: 'vf-modal-backdrop',
      onClick: closeRegenerateModal,
    }, [card]);

    syncVideoModeVisibility(card, m.template_type || m.job.template_type || 'dna_2d');
    host.replaceChildren(backdrop);
    refreshLucide();
  }

  // --- Criador de Personagens PZ ("Elenco PZ") + Viewer 3D Three.js ---

  let pzCharViewerInstance = null;
  let pzCharViewerHostEl = null;

  function findHairHex(colorId) {
    const colors = (vfState.pzCharacterOptions && vfState.pzCharacterOptions.hair_colors) || [];
    const hit = colors.find((c) => c.id === colorId);
    return hit ? hit.hex : '#3b2619';
  }

  function disposePzCharViewer() {
    if (pzCharViewerInstance) {
      try {
        pzCharViewerInstance.dispose();
      } catch (_) {
        // ignora erro de teardown
      }
      pzCharViewerInstance = null;
    }
    pzCharViewerHostEl = null;
  }

  async function loadPzViewerClass() {
    if (window.PzCharViewer) return window.PzCharViewer;
    try {
      const mod = await import('/pz_char_viewer.js?v=20261229-elenco-3d-v2');
      const cls = (mod && mod.PzCharViewer) || window.PzCharViewer || null;
      if (!cls) {
        throw new Error('Módulo pz_char_viewer.js carregou sem exportar PzCharViewer.');
      }
      return cls;
    } catch (err) {
      console.error('[PZ Viewer] Falha ao importar módulo Three.js:', err);
      throw err;
    }
  }

  async function ensurePzCharViewerMounted() {
    const m = vfState.pzCharModal;
    if (!m || m.viewMode !== '3d' || !pzCharViewerHostEl) {
      return { viewer: null, errorMsg: 'Container 3D indisponível.' };
    }
    if (pzCharViewerInstance && !pzCharViewerInstance.disposed) {
      return { viewer: pzCharViewerInstance, errorMsg: '' };
    }
    let ViewerClass = null;
    try {
      ViewerClass = await loadPzViewerClass();
    } catch (err) {
      return {
        viewer: null,
        errorMsg: (err && err.message) ? err.message : 'Falha ao carregar módulo Three.js.',
      };
    }
    // Aguarda 1 frame para o modal/container estar visível com dimensões calculadas
    await new Promise((resolve) => window.requestAnimationFrame(resolve));
    if (!vfState.pzCharModal || vfState.pzCharModal.viewMode !== '3d' || !pzCharViewerHostEl) {
      return { viewer: null, errorMsg: 'Modal fechado antes de iniciar o WebGL.' };
    }
    try {
      pzCharViewerInstance = new ViewerClass(pzCharViewerHostEl, {
        onClipsLoaded: (clipNames) => {
          if (!vfState.pzCharModal) return;
          vfState.pzCharModal.clips = Array.isArray(clipNames) ? clipNames : [];
          if (!vfState.pzCharModal.clips.includes(vfState.pzCharModal.activeClip)) {
            vfState.pzCharModal.activeClip = vfState.pzCharModal.clips[0] || '';
          }
          renderPzCharAnimBar();
        },
        onPlaybackTick: (state) => {
          const scrubber = document.querySelector('#vf-char-anim-scrubber');
          const timeLbl = document.querySelector('#vf-char-anim-time');
          if (scrubber && document.activeElement !== scrubber) {
            scrubber.value = String(Math.round((state.norm || 0) * 100));
          }
          if (timeLbl) {
            timeLbl.textContent = `${Number(state.time || 0).toFixed(2)}s / ${Number(state.duration || 0).toFixed(2)}s`;
          }
        },
      });
      pzCharViewerInstance.setShowGuides(Boolean(m.showGuides));
      pzCharViewerInstance.setModelYawDeg(Number(m.modelYawDeg) || 0);
      pzCharViewerInstance.setSpeed(Number(m.animSpeed) || 1);
      pzCharViewerInstance.setPlaying(Boolean(m.isPlaying));
      return { viewer: pzCharViewerInstance, errorMsg: '' };
    } catch (err) {
      console.error('[PZ Viewer] Falha ao iniciar WebGLRenderer:', err);
      return {
        viewer: null,
        errorMsg: (err && err.message) ? err.message : 'Falha ao iniciar WebGL.',
      };
    }
  }

  function updatePzCharMetaText(text) {
    if (vfState.pzCharModal) vfState.pzCharModal.previewMeta = text;
    const node = document.querySelector('#vf-char-preview-meta');
    if (node) node.textContent = text || '';
  }

  function updatePzCharOverlaySpinner(show, label = 'Carregando modelo 3D...') {
    const ov = document.querySelector('#vf-char-3d-overlay');
    if (!ov) return;
    ov.hidden = !show;
    const txt = ov.querySelector('span');
    if (txt) txt.textContent = label;
  }

  async function syncPzCharGlb(force = false) {
    const m = vfState.pzCharModal;
    if (!m || m.loading) return;
    if (m.webglFailed) {
      await handlePreviewPzChar(force);
      return;
    }
    const reqId = (m.glbReqSeq = (m.glbReqSeq || 0) + 1);
    m.viewMode = '3d';
    m.rendering = true;
    m.error = '';
    updatePzCharOverlaySpinner(true, force ? 'Re-exportando modelo 3D (.glb)...' : 'Montando modelo 3D e animações PZ...');
    renderPzCharModalLeft();
    try {
      const mountRes = await ensurePzCharViewerMounted();
      if (!vfState.pzCharModal || vfState.pzCharModal.glbReqSeq !== reqId) return;
      if (!mountRes.viewer) {
        const reason = mountRes.errorMsg || 'WebGL/Three.js indisponível';
        vfState.pzCharModal.webglFailed = true;
        vfState.pzCharModal.fallbackReason = `Modo 3D indisponível (${reason}) — exibindo Foto EEVEE.`;
        vfState.pzCharModal.rendering = false;
        updatePzCharOverlaySpinner(false);
        disposePzCharViewer();
        vfState.pzCharModal.viewMode = 'eevee';
        renderPzCharModalBody();
        await handlePreviewPzChar(false);
        return;
      }

      const res = await apiJson('/api/video-factory/pz/characters/glb', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: m.profile, force: Boolean(force) }),
      });
      if (!vfState.pzCharModal || vfState.pzCharModal.glbReqSeq !== reqId) return;
      const glbUrl = `${res.glb_url}?v=${encodeURIComponent(res.mesh_hash || Date.now())}`;
      const skinUrl = res.skin_url ? `${res.skin_url}?t=${Date.now()}` : '';
      await mountRes.viewer.loadGlb(glbUrl, {
        skinUrl,
        hairHex: findHairHex(m.profile.hair_color),
        beardHex: findHairHex(m.profile.beard_color),
        animationName: m.activeClip || undefined,
      });
      const animCount = Array.isArray(res.animations) ? res.animations.length : 0;
      vfState.pzCharModal.fallbackReason = '';
      updatePzCharMetaText(
        res.cached
          ? `3D em cache · ${animCount} animações (giro 360° e zoom ativos)`
          : `GLB exportado em ${Number(res.export_sec || 0).toFixed(1)}s · ${animCount} animações`
      );
    } catch (error) {
      console.error('[PZ Viewer] Erro em syncPzCharGlb:', error);
      if (vfState.pzCharModal && vfState.pzCharModal.glbReqSeq === reqId) {
        vfState.pzCharModal.error = error.message || 'Falha ao carregar modelo 3D (.glb).';
        updatePzCharMetaText('');
      }
    } finally {
      if (vfState.pzCharModal && vfState.pzCharModal.glbReqSeq === reqId && vfState.pzCharModal.viewMode === '3d') {
        vfState.pzCharModal.rendering = false;
        updatePzCharOverlaySpinner(false);
        renderPzCharModalLeft();
        renderPzCharAnimBar();
      }
    }
  }

  async function syncPzCharSkinOnly() {
    const m = vfState.pzCharModal;
    if (!m || m.loading) return;
    if (!pzCharViewerInstance || m.viewMode !== '3d') {
      await syncPzCharGlb(false);
      return;
    }
    const reqId = (m.skinReqSeq = (m.skinReqSeq || 0) + 1);
    try {
      const res = await apiJson('/api/video-factory/pz/characters/skin-texture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: m.profile }),
      });
      if (!vfState.pzCharModal || vfState.pzCharModal.skinReqSeq !== reqId) return;
      if (res.skin_url && pzCharViewerInstance) {
        await pzCharViewerInstance.setSkinTexture(`${res.skin_url}?t=${Date.now()}`);
        updatePzCharMetaText('Textura atualizada ao vivo (sem reabrir Blender)');
      }
    } catch (error) {
      if (vfState.pzCharModal) {
        vfState.pzCharModal.error = error.message || 'Falha ao atualizar textura da skin.';
        renderPzCharModalLeft();
      }
    }
  }

  function buildProtagonistSelect(selectedValue, onChange, extraAttrs = {}) {
    const cur = String(selectedValue || '');
    const opts = [
      el('option', { value: '', selected: !cur, textContent: 'Automático (padrão)' }),
      ...vfState.pzCharacters.map((ch) =>
        el('option', {
          value: ch.id,
          selected: cur === ch.id,
          textContent: `${ch.name} (${ch.role === 'zombie' ? 'Zumbi' : 'Sobrevivente'} · ${ch.gender === 'female' ? 'Fem.' : 'Masc.'})`,
        })
      ),
    ];
    const attrs = { className: 'vf-pz-select', ...extraAttrs };
    if (typeof onChange === 'function') {
      attrs.onChange = (ev) => onChange(ev.target.value);
    }
    return el('select', attrs, opts);
  }

  function defaultPzCharProfile(gender = 'male') {
    const g = gender === 'female' ? 'female' : 'male';
    return {
      id: '',
      name: '',
      role: 'survivor',
      gender: g,
      body_id: '',
      shirt_id: '',
      pants_id: '',
      shoes_id: '',
      hair_id: '',
      hair_color: 'castanho_escuro',
      beard_id: '',
      beard_color: 'castanho_escuro',
      hat_id: '',
      backpack_id: '',
      hand_item_id: 'auto',
      bloody: false,
      dirty: false,
    };
  }

  async function ensurePzCharacterOptions(forceRefresh = false) {
    if (vfState.pzCharacterOptions && !forceRefresh) return vfState.pzCharacterOptions;
    const data = await apiJson(
      `/api/video-factory/pz/character-options${forceRefresh ? '?refresh=1' : ''}`,
      { cache: 'no-store' }
    );
    vfState.pzCharacterOptions = data;
    return data;
  }

  async function openPzCharModal(initialCharId = '') {
    disposePzCharViewer();
    vfState.pzCharModal = {
      loading: true,
      rendering: false,
      saving: false,
      error: '',
      fallbackReason: '',
      previewUrl: '',
      previewMeta: '',
      viewMode: '3d',
      webglFailed: false,
      clips: [],
      activeClip: 'Idle',
      isPlaying: true,
      animSpeed: 1.0,
      showGuides: true,
      modelYawDeg: 0,
      glbReqSeq: 0,
      skinReqSeq: 0,
      profile: defaultPzCharProfile('male'),
    };
    renderPzCharModal();
    try {
      const [opts, charsData] = await Promise.all([
        ensurePzCharacterOptions(false),
        apiJson('/api/video-factory/pz/characters', { cache: 'no-store' }),
      ]);
      if (charsData && Array.isArray(charsData.characters)) {
        vfState.pzCharacters = charsData.characters;
      }
      if (!vfState.pzCharModal) return;
      vfState.pzCharModal.loading = false;
      const found = initialCharId
        ? vfState.pzCharacters.find((c) => c.id === initialCharId)
        : null;
      if (found) {
        vfState.pzCharModal.profile = { ...defaultPzCharProfile(found.gender), ...found };
      } else {
        const maleBodies = ((opts.by_gender || {}).male || {}).bodies || [];
        const survBody = maleBodies.find((b) => b.role === 'survivor') || maleBodies[0];
        vfState.pzCharModal.profile.body_id = survBody ? survBody.id : '';
        if ((opts.shirts || []).length) vfState.pzCharModal.profile.shirt_id = opts.shirts[0].id;
        if ((opts.pants || []).length) vfState.pzCharModal.profile.pants_id = opts.pants[0].id;
        if ((opts.shoes || []).length) vfState.pzCharModal.profile.shoes_id = opts.shoes[0].id;
      }
      renderPzCharModalBody();
      syncPzCharGlb(false);
    } catch (error) {
      if (!vfState.pzCharModal) return;
      vfState.pzCharModal.loading = false;
      vfState.pzCharModal.error = error.message || 'Falha ao carregar opções do Project Zomboid.';
      renderPzCharModalBody();
    }
  }

  function closePzCharModal() {
    disposePzCharViewer();
    vfState.pzCharModal = null;
    renderPzCharModal();
    if (document.querySelector('#vf-studio-jobs-container')) drawFabricaEstudio();
    else if (document.querySelector('.vf-channel-list')) drawFabricaCanais();
  }

  function handleRandomizePzChar() {
    const m = vfState.pzCharModal;
    const opts = vfState.pzCharacterOptions;
    if (!m || !opts) return;
    const pick = (arr) => (arr && arr.length ? arr[Math.floor(Math.random() * arr.length)] : null);
    const p = m.profile;
    const genderPool = (opts.by_gender || {})[p.gender] || {};
    const bodies = (genderPool.bodies || []).filter((b) => b.role === p.role || b.role === 'any');
    const bodyPick = pick(bodies.length ? bodies : genderPool.bodies || opts.bodies || []);
    const shirtPick = pick(opts.shirts || []);
    const pantsPick = pick(opts.pants || []);
    const shoesPick = pick(opts.shoes || []);
    const hairPick = Math.random() < 0.85 ? pick(genderPool.hairs || opts.hairs || []) : null;
    const beardPick = p.gender === 'male' && Math.random() < 0.55 ? pick(genderPool.beards || opts.beards || []) : null;
    const hatPick = Math.random() < 0.45 ? pick(genderPool.hats || opts.hats || []) : null;
    const bpPick = Math.random() < 0.65 ? pick(genderPool.backpacks || opts.backpacks || []) : null;
    const colorPick = pick(opts.hair_colors || []);

    p.body_id = bodyPick ? bodyPick.id : '';
    p.shirt_id = shirtPick ? shirtPick.id : '';
    p.pants_id = pantsPick ? pantsPick.id : '';
    p.shoes_id = shoesPick ? shoesPick.id : '';
    p.hair_id = hairPick ? hairPick.id : '';
    p.beard_id = beardPick ? beardPick.id : '';
    p.hat_id = hatPick ? hatPick.id : '';
    p.backpack_id = bpPick ? bpPick.id : '';
    if (colorPick) {
      p.hair_color = colorPick.id;
      p.beard_color = colorPick.id;
    }
    p.dirty = p.role === 'zombie' ? true : Math.random() < 0.35;
    p.bloody = p.role === 'zombie' ? true : Math.random() < 0.25;
    m.error = '';
    renderPzCharModalLeft();
    syncPzCharGlb(false);
  }

  async function handlePreviewPzChar(force = false) {
    const m = vfState.pzCharModal;
    if (!m || m.rendering) return;
    disposePzCharViewer();
    m.viewMode = 'eevee';
    m.rendering = true;
    m.error = '';
    renderPzCharModalBody();
    try {
      const res = await apiJson('/api/video-factory/pz/characters/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: m.profile, force: Boolean(force) }),
      });
      if (!vfState.pzCharModal) return;
      const rawUrl = res.preview_url || res.url || '';
      if (!rawUrl) {
        throw new Error('O servidor não retornou a URL da Foto EEVEE.');
      }
      vfState.pzCharModal.previewUrl = `${rawUrl}?t=${Date.now()}`;
      vfState.pzCharModal.previewMeta = res.cached
        ? 'Foto EEVEE em cache (instantâneo)'
        : `Foto EEVEE renderizada em ${Number(res.render_sec || 0).toFixed(1)}s`;
    } catch (error) {
      console.error('[PZ Viewer] Erro ao renderizar Foto EEVEE:', error);
      if (vfState.pzCharModal) vfState.pzCharModal.error = error.message || 'Falha ao renderizar Foto EEVEE.';
    } finally {
      if (vfState.pzCharModal) {
        vfState.pzCharModal.rendering = false;
        renderPzCharModalBody();
      }
    }
  }

  async function handleSavePzChar() {
    const m = vfState.pzCharModal;
    if (!m || m.saving) return;
    const name = String(m.profile.name || '').trim();
    if (!name) {
      m.error = 'Informe um nome para o personagem.';
      renderPzCharModalLeft();
      return;
    }
    m.saving = true;
    m.error = '';
    renderPzCharModalLeft();
    try {
      const res = await apiJson('/api/video-factory/pz/characters', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(m.profile),
      });
      if (Array.isArray(res.characters)) vfState.pzCharacters = res.characters;
      if (res.character) {
        m.profile = { ...defaultPzCharProfile(res.character.gender), ...res.character };
      }
      notify(`Personagem "${name}" salvo no Elenco PZ.`);
    } catch (error) {
      m.error = error.message || 'Erro ao salvar personagem.';
    } finally {
      if (vfState.pzCharModal) {
        vfState.pzCharModal.saving = false;
        renderPzCharModalLeft();
        renderPzCharSavedList();
      }
    }
  }

  function handleDuplicatePzChar(ch) {
    const m = vfState.pzCharModal;
    if (!m || !ch) return;
    m.profile = {
      ...defaultPzCharProfile(ch.gender),
      ...ch,
      id: '',
      name: `${ch.name} (cópia)`,
    };
    m.previewUrl = '';
    m.error = '';
    renderPzCharModalLeft();
    renderPzCharSavedList();
    syncPzCharGlb(false);
  }

  async function handleDeletePzChar(ch) {
    const m = vfState.pzCharModal;
    if (!m || !ch) return;
    try {
      const res = await apiJson(`/api/video-factory/pz/characters/${encodeURIComponent(ch.id)}`, {
        method: 'DELETE',
      });
      if (Array.isArray(res.characters)) vfState.pzCharacters = res.characters;
      if (m.profile.id === ch.id) m.profile.id = '';
      if (vfState.studioForm.protagonist_character_id === ch.id) {
        vfState.studioForm.protagonist_character_id = '';
      }
      notify(`Personagem "${ch.name}" removido do Elenco PZ.`);
      renderPzCharModalLeft();
      renderPzCharSavedList();
    } catch (error) {
      m.error = error.message || 'Erro ao excluir personagem.';
      renderPzCharModalLeft();
    }
  }

  function buildCharOptionSelect(items, selectedVal, emptyLabel, onChange) {
    const opts = [];
    if (emptyLabel !== null) {
      opts.push(el('option', {
        value: emptyLabel === 'Automático pelo roteiro' ? 'auto' : '',
        selected: !selectedVal || (emptyLabel === 'Automático pelo roteiro' && selectedVal === 'auto'),
        textContent: emptyLabel,
      }));
    }
    (items || []).forEach((it) => {
      opts.push(el('option', {
        value: it.id,
        selected: String(selectedVal || '') === String(it.id),
        textContent: it.label || it.id,
      }));
    });
    return el('select', {
      className: 'vf-char-select',
      onChange: (ev) => onChange(ev.target.value),
    }, opts);
  }

  function buildColorSwatches(colors, activeId, onPick) {
    return el('div', { className: 'vf-char-swatches' },
      (colors || []).map((c) =>
        el('button', {
          type: 'button',
          className: `vf-char-swatch ${activeId === c.id ? 'is-active' : ''}`,
          'data-color-id': c.id,
          title: c.label,
          style: `background-color: ${c.hex};`,
          onClick: (ev) => {
            const parent = ev.currentTarget.parentElement;
            if (parent) {
              parent.querySelectorAll('.vf-char-swatch').forEach((btn) => btn.classList.remove('is-active'));
            }
            ev.currentTarget.classList.add('is-active');
            onPick(c.id);
          },
        })
      )
    );
  }

  function renderPzCharModalLeft() {
    const slot = document.querySelector('#vf-char-left-slot');
    const m = vfState.pzCharModal;
    if (!slot || !m) return;
    const opts = vfState.pzCharacterOptions;
    const p = m.profile;
    const genderPool = (opts && opts.by_gender && opts.by_gender[p.gender]) || {};
    const bodyList = ((genderPool.bodies || []).filter((b) => b.role === p.role || b.role === 'any'));
    const effectiveBodies = bodyList.length ? bodyList : (genderPool.bodies || (opts && opts.bodies) || []);

    const officialPresets = (opts && Array.isArray(opts.official_presets)) ? opts.official_presets : [];
    const applyOfficialPreset = (presetId) => {
      if (!presetId) return;
      const preset = officialPresets.find((x) => String(x.id) === String(presetId));
      if (!preset) return;
      // Nunca altera p.id para jamais sobrescrever o personagem salvo (ex.: Diaz)
      if (!p.id && !String(p.name || '').trim()) {
        p.name = preset.label || preset.id;
      }
      if (preset.gender) p.gender = preset.gender;
      p.shirt_id = preset.shirt_id || '';
      p.pants_id = preset.pants_id || '';
      p.shoes_id = preset.shoes_id || '';
      p.hat_id = preset.hat_id || '';
      p.hair_id = preset.hair_id || '';
      p.beard_id = preset.beard_id || '';
      p.backpack_id = preset.backpack_id || '';
      if (preset.hair_color) p.hair_color = preset.hair_color;
      if (preset.beard_color) p.beard_color = preset.beard_color;
      m.error = '';
      renderPzCharModalLeft();
      syncPzCharGlb(false);
    };

    const content = m.loading
      ? el('div', { className: 'vf-char-loading' }, [vfIcon('loader-circle'), el('span', { textContent: 'Carregando catálogo do Project Zomboid...' })])
      : el('div', { className: 'vf-char-controls' }, [
          officialPresets.length
            ? buildFormField('Preset Oficial do PZ (Profissão/Outfit)', el('select', {
                className: 'vf-char-select',
                onChange: (ev) => applyOfficialPreset(ev.target.value),
              }, [
                el('option', { value: '', selected: true, textContent: '— Escolher profissão oficial do PZ —' }),
                ...officialPresets.map((pr) =>
                  el('option', { value: pr.id, textContent: pr.label || pr.id })
                ),
              ]))
            : null,
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Nome do personagem', el('input', {
              type: 'text',
              className: 'vf-char-input',
              value: p.name || '',
              placeholder: 'Ex.: Marcos (Líder)',
              onInput: (ev) => { p.name = ev.target.value; },
            })),
            buildFormField('Papel', el('select', {
              className: 'vf-char-select',
              onChange: (ev) => {
                p.role = ev.target.value;
                p.body_id = '';
                renderPzCharModalLeft();
                syncPzCharGlb(false);
              },
            }, [
              el('option', { value: 'survivor', selected: p.role === 'survivor', textContent: 'Sobrevivente' }),
              el('option', { value: 'zombie', selected: p.role === 'zombie', textContent: 'Zumbi' }),
            ])),
          ]),
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Sexo', el('select', {
              className: 'vf-char-select',
              onChange: (ev) => {
                p.gender = ev.target.value;
                p.body_id = '';
                p.hair_id = '';
                p.hat_id = '';
                p.backpack_id = '';
                if (p.gender === 'female') p.beard_id = '';
                renderPzCharModalLeft();
                syncPzCharGlb(false);
              },
            }, [
              el('option', { value: 'male', selected: p.gender === 'male', textContent: 'Masculino' }),
              el('option', { value: 'female', selected: p.gender === 'female', textContent: 'Feminino' }),
            ])),
            buildFormField('Pele / Corpo', buildCharOptionSelect(effectiveBodies, p.body_id, 'Automático do gênero', (v) => {
              p.body_id = v;
              syncPzCharSkinOnly();
            })),
          ]),
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Cabelo', buildCharOptionSelect(genderPool.hairs || [], p.hair_id, 'Careca / Nenhum', (v) => {
              p.hair_id = v;
              syncPzCharGlb(false);
            })),
            buildFormField('Cor do cabelo', buildColorSwatches((opts && opts.hair_colors) || [], p.hair_color, (cid) => {
              p.hair_color = cid;
              if (pzCharViewerInstance && m.viewMode === '3d') {
                pzCharViewerInstance.setHairColor(findHairHex(cid));
                updatePzCharMetaText('Cor do cabelo atualizada em 0 ms');
              }
            })),
          ]),
          p.gender === 'male'
            ? el('div', { className: 'vf-grid-2' }, [
                buildFormField('Barba', buildCharOptionSelect(genderPool.beards || [], p.beard_id, 'Sem barba', (v) => {
                  p.beard_id = v;
                  syncPzCharGlb(false);
                })),
                buildFormField('Cor da barba', buildColorSwatches((opts && opts.hair_colors) || [], p.beard_color, (cid) => {
                  p.beard_color = cid;
                  if (pzCharViewerInstance && m.viewMode === '3d') {
                    pzCharViewerInstance.setBeardColor(findHairHex(cid));
                    updatePzCharMetaText('Cor da barba atualizada em 0 ms');
                  }
                })),
              ])
            : null,
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Camisa / Jaqueta', buildCharOptionSelect((opts && opts.shirts) || [], p.shirt_id, 'Sem camisa', (v) => {
              p.shirt_id = v;
              syncPzCharSkinOnly();
            })),
            buildFormField('Calça', buildCharOptionSelect((opts && opts.pants) || [], p.pants_id, 'Sem calça', (v) => {
              p.pants_id = v;
              syncPzCharSkinOnly();
            })),
          ]),
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Botas / Calçado', buildCharOptionSelect((opts && opts.shoes) || [], p.shoes_id, 'Descalço / Nenhum', (v) => {
              p.shoes_id = v;
              syncPzCharSkinOnly();
            })),
            buildFormField('Chapéu / Capacete', buildCharOptionSelect(genderPool.hats || [], p.hat_id, 'Nenhum', (v) => {
              p.hat_id = v;
              syncPzCharGlb(false);
            })),
          ]),
          el('div', { className: 'vf-grid-2' }, [
            buildFormField('Mochila', buildCharOptionSelect(genderPool.backpacks || [], p.backpack_id, 'Nenhuma', (v) => {
              p.backpack_id = v;
              syncPzCharGlb(false);
            })),
            buildFormField('Item na mão', buildCharOptionSelect((opts && opts.hand_items) || [], p.hand_item_id || 'auto', 'Automático pelo roteiro', (v) => {
              p.hand_item_id = v || 'auto';
              syncPzCharGlb(false);
            })),
          ]),
          el('div', { className: 'vf-checks-row' }, [
            el('label', { className: 'vf-check' }, [
              el('input', {
                type: 'checkbox',
                checked: Boolean(p.bloody),
                onChange: (ev) => {
                  p.bloody = Boolean(ev.target.checked);
                  syncPzCharSkinOnly();
                },
              }),
              el('span', { textContent: 'Ensanguentado' }),
            ]),
            el('label', { className: 'vf-check' }, [
              el('input', {
                type: 'checkbox',
                checked: Boolean(p.dirty),
                onChange: (ev) => {
                  p.dirty = Boolean(ev.target.checked);
                  syncPzCharSkinOnly();
                },
              }),
              el('span', { textContent: 'Sujo / Empoeirado' }),
            ]),
          ]),
          m.fallbackReason ? el('p', { className: 'vf-muted', textContent: m.fallbackReason }) : null,
      m.error ? el('p', { className: 'vf-error-text', textContent: `Erro: ${m.error}` }) : null,
          el('div', { className: 'vf-char-actions' }, [
            el('button', { type: 'button', className: 'button secondary', onClick: handleRandomizePzChar }, [vfIcon('shuffle'), 'Aleatorizar']),
            m.viewMode === 'eevee' && !m.webglFailed
              ? el('button', {
                  type: 'button',
                  className: 'button secondary',
                  disabled: m.rendering,
                  onClick: () => {
                    m.viewMode = '3d';
                    renderPzCharModalBody();
                    syncPzCharGlb(false);
                  },
                }, [vfIcon('box'), 'Voltar ao 3D ao vivo'])
              : el('button', {
                  type: 'button',
                  className: 'button secondary',
                  disabled: m.rendering,
                  onClick: () => syncPzCharGlb(false),
                }, [vfIcon(m.rendering ? 'loader-circle' : 'rotate-cw'), 'Recarregar 3D']),
            el('button', {
              type: 'button',
              className: 'button secondary',
              disabled: m.rendering,
              onClick: () => handlePreviewPzChar(false),
            }, [vfIcon('camera'), 'Foto EEVEE']),
            el('button', { type: 'button', className: 'button lime', disabled: m.saving, onClick: handleSavePzChar }, [
              vfIcon(m.saving ? 'loader-circle' : 'save'),
              m.saving ? 'Salvando...' : (p.id ? 'Atualizar Personagem' : 'Salvar Personagem'),
            ]),
          ]),
        ]);
    slot.replaceChildren(content);
    refreshLucide();
  }

  function renderPzCharAnimBar() {
    const slot = document.querySelector('#vf-char-anim-slot');
    const m = vfState.pzCharModal;
    if (!slot || !m) return;
    if (m.viewMode !== '3d') {
      slot.replaceChildren();
      return;
    }

    const clips = Array.isArray(m.clips) ? m.clips : [];
    const animSelect = el('select', {
      className: 'vf-char-select vf-char-anim-select',
      disabled: !clips.length,
      onChange: (ev) => {
        m.activeClip = ev.target.value;
        if (pzCharViewerInstance) pzCharViewerInstance.setAnimation(m.activeClip);
      },
    }, clips.length
      ? clips.map((name) => el('option', { value: name, selected: name === m.activeClip, textContent: name }))
      : [el('option', { value: '', textContent: 'Sem animações carregadas' })]);

    const speedSelect = el('select', {
      className: 'vf-char-select vf-char-speed-select',
      onChange: (ev) => {
        m.animSpeed = Number(ev.target.value) || 1.0;
        if (pzCharViewerInstance) pzCharViewerInstance.setSpeed(m.animSpeed);
      },
    }, [0.25, 0.5, 1, 1.5, 2].map((spd) =>
      el('option', { value: String(spd), selected: Number(m.animSpeed) === spd, textContent: `${spd}x` })
    ));

    const playBtn = el('button', {
      type: 'button',
      className: 'button secondary vf-char-anim-btn',
      title: m.isPlaying ? 'Pausar' : 'Reproduzir',
      onClick: () => {
        m.isPlaying = !m.isPlaying;
        if (pzCharViewerInstance) pzCharViewerInstance.setPlaying(m.isPlaying);
        renderPzCharAnimBar();
      },
    }, [vfIcon(m.isPlaying ? 'pause' : 'play')]);

    const scrubber = el('input', {
      type: 'range',
      id: 'vf-char-anim-scrubber',
      className: 'vf-char-range',
      min: '0',
      max: '100',
      value: '0',
      onInput: (ev) => {
        m.isPlaying = false;
        if (pzCharViewerInstance) {
          pzCharViewerInstance.setPlaying(false);
          pzCharViewerInstance.seekNormalized(Number(ev.target.value) / 100);
        }
      },
    });

    const yawSlider = el('input', {
      type: 'range',
      className: 'vf-char-range',
      min: '-180',
      max: '180',
      value: String(m.modelYawDeg || 0),
      onInput: (ev) => {
        m.modelYawDeg = Number(ev.target.value) || 0;
        if (pzCharViewerInstance) pzCharViewerInstance.setModelYawDeg(m.modelYawDeg);
        const yLbl = document.querySelector('#vf-char-yaw-lbl');
        if (yLbl) yLbl.textContent = `${m.modelYawDeg}°`;
      },
    });

    slot.replaceChildren(el('div', { className: 'vf-char-anim-panel' }, [
      el('div', { className: 'vf-char-cam-row' }, [
        el('button', { type: 'button', className: 'button secondary vf-char-mini-btn', onClick: () => pzCharViewerInstance && pzCharViewerInstance.setCameraPreset('full') }, ['Corpo inteiro']),
        el('button', { type: 'button', className: 'button secondary vf-char-mini-btn', onClick: () => pzCharViewerInstance && pzCharViewerInstance.setCameraPreset('face') }, ['Close no rosto']),
        el('button', { type: 'button', className: 'button secondary vf-char-mini-btn', onClick: () => pzCharViewerInstance && pzCharViewerInstance.setCameraPreset('back') }, ['Costas/Mochila']),
        el('button', { type: 'button', className: 'button secondary vf-char-mini-btn', onClick: () => {
          m.modelYawDeg = 0;
          if (pzCharViewerInstance) {
            pzCharViewerInstance.setModelYawDeg(0);
            pzCharViewerInstance.setCameraPreset('reset');
          }
          renderPzCharAnimBar();
        } }, ['Resetar câmera']),
        el('button', {
          type: 'button',
          className: `button secondary vf-char-mini-btn ${m.showGuides ? 'is-active' : ''}`,
          onClick: () => {
            m.showGuides = !m.showGuides;
            if (pzCharViewerInstance) pzCharViewerInstance.setShowGuides(m.showGuides);
            renderPzCharAnimBar();
          },
        }, ['Eixos / Grade']),
      ]),
      el('div', { className: 'vf-char-axis-row' }, [
        el('span', { className: 'vf-muted', textContent: 'Girar eixo Y' }),
        yawSlider,
        el('span', { id: 'vf-char-yaw-lbl', className: 'vf-char-mono', textContent: `${m.modelYawDeg || 0}°` }),
      ]),
      el('div', { className: 'vf-char-anim-row' }, [playBtn, animSelect, speedSelect]),
      el('div', { className: 'vf-char-axis-row' }, [
        el('span', { className: 'vf-muted', textContent: 'Timeline' }),
        scrubber,
        el('span', { id: 'vf-char-anim-time', className: 'vf-char-mono', textContent: '0.00s' }),
      ]),
    ]));
    refreshLucide();
  }

  function renderPzCharSavedList() {
    const slot = document.querySelector('#vf-char-saved-slot');
    const m = vfState.pzCharModal;
    if (!slot || !m) return;
    const p = m.profile;
    const savedList = el('div', { className: 'vf-char-saved-list' },
      vfState.pzCharacters.length
        ? vfState.pzCharacters.map((ch) =>
            el('div', { className: `vf-char-saved-item ${p.id === ch.id ? 'is-active' : ''}` }, [
              el('div', { className: 'vf-char-saved-info' }, [
                el('strong', { textContent: ch.name }),
                el('span', {
                  className: 'vf-muted',
                  textContent: `${ch.role === 'zombie' ? 'Zumbi' : 'Sobrevivente'} · ${ch.gender === 'female' ? 'Feminino' : 'Masculino'}`,
                }),
              ]),
              el('div', { className: 'vf-char-saved-btns' }, [
                el('button', {
                  type: 'button',
                  className: 'button secondary',
                  title: 'Carregar / Editar',
                  onClick: () => {
                    m.profile = { ...defaultPzCharProfile(ch.gender), ...ch };
                    m.error = '';
                    renderPzCharModalLeft();
                    renderPzCharSavedList();
                    if (m.viewMode === '3d') syncPzCharGlb(false);
                    else handlePreviewPzChar(false);
                  },
                }, [vfIcon('pencil')]),
                el('button', {
                  type: 'button',
                  className: 'button secondary',
                  title: 'Duplicar',
                  onClick: () => handleDuplicatePzChar(ch),
                }, [vfIcon('copy')]),
                el('button', {
                  type: 'button',
                  className: 'button secondary',
                  title: 'Excluir',
                  onClick: () => handleDeletePzChar(ch),
                }, [vfIcon('trash-2')]),
              ]),
            ])
          )
        : [el('p', { className: 'vf-muted', textContent: 'Nenhum personagem salvo ainda.' })]
    );
    slot.replaceChildren(
      el('div', { className: 'vf-char-saved-head' }, [
        el('strong', { textContent: `Personagens salvos (${vfState.pzCharacters.length})` }),
        el('button', {
          type: 'button',
          className: 'button secondary',
          onClick: () => {
            m.profile = defaultPzCharProfile(p.gender);
            m.previewUrl = '';
            renderPzCharModalLeft();
            renderPzCharSavedList();
            if (m.viewMode === '3d') syncPzCharGlb(false);
          },
        }, [vfIcon('plus'), 'Novo']),
      ]),
      savedList
    );
    refreshLucide();
  }

  function renderPzCharModalBody() {
    const rightSlot = document.querySelector('#vf-char-right-slot');
    const m = vfState.pzCharModal;
    if (!rightSlot || !m) return;

    if (m.viewMode === '3d') {
      if (!pzCharViewerHostEl) {
        pzCharViewerHostEl = el('div', { id: 'vf-char-3d-host', className: 'vf-char-3d-host' });
      }
      const stage = el('div', { className: 'vf-char-preview-stage vf-char-3d-stage' }, [
        pzCharViewerHostEl,
        el('div', { id: 'vf-char-3d-overlay', className: 'vf-char-3d-overlay', hidden: !m.rendering }, [
          el('div', { className: 'vf-char-spinner' }),
          el('span', { textContent: 'Montando modelo 3D...' }),
        ]),
        el('div', { className: 'vf-char-3d-hint', textContent: 'Arraste p/ girar · Scroll zoom · Botão direito pan' }),
      ]);
      rightSlot.replaceChildren(
        stage,
        el('span', { id: 'vf-char-preview-meta', className: 'vf-muted vf-char-preview-meta', textContent: m.previewMeta || '' }),
        el('div', { id: 'vf-char-anim-slot' }),
        el('div', { id: 'vf-char-saved-slot' })
      );
    } else {
      disposePzCharViewer();
      const stage = el('div', { className: 'vf-char-preview-stage' }, [
        m.rendering
          ? el('div', { className: 'vf-char-preview-placeholder' }, [
              el('div', { className: 'vf-char-spinner' }),
              el('span', { textContent: 'Renderizando Foto EEVEE no Blender...' }),
            ])
          : (m.previewUrl
              ? el('img', {
                  src: m.previewUrl,
                  alt: 'Preview EEVEE do personagem PZ',
                  className: 'vf-char-preview-img',
                  onError: () => {
                    if (vfState.pzCharModal) {
                      vfState.pzCharModal.error = 'Falha ao carregar imagem da Foto EEVEE retornada pelo servidor.';
                      vfState.pzCharModal.previewUrl = '';
                      renderPzCharModalBody();
                    }
                  },
                })
              : el('div', { className: 'vf-char-preview-placeholder' }, [
                  vfIcon('user-round'),
                  el('span', { textContent: 'Clique em "Foto EEVEE" para renderizar.' }),
                ])),
      ]);
      rightSlot.replaceChildren(
        stage,
        el('span', { id: 'vf-char-preview-meta', className: 'vf-muted vf-char-preview-meta', textContent: m.previewMeta || '' }),
        el('div', { id: 'vf-char-anim-slot' }),
        el('div', { id: 'vf-char-saved-slot' })
      );
    }
    renderPzCharModalLeft();
    renderPzCharAnimBar();
    renderPzCharSavedList();
  }

  function renderPzCharModal() {
    const host = document.querySelector('#vf-char-modal-host');
    if (!host) return;
    const m = vfState.pzCharModal;
    if (!m) {
      disposePzCharViewer();
      host.replaceChildren();
      return;
    }

    // Se o modal já está montado, atualiza apenas os slots preservando o canvas WebGL
    if (document.querySelector('#vf-char-left-slot') && document.querySelector('#vf-char-right-slot')) {
      renderPzCharModalBody();
      return;
    }

    const card = el('div', {
      className: 'vf-modal-card vf-char-modal-card',
      onClick: (ev) => ev.stopPropagation(),
    }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h3', { textContent: 'Criador de Personagens PZ (Elenco)' }),
          el('p', { className: 'vf-muted', textContent: 'Viewer 3D interativo em tempo real com animações reais do Project Zomboid.' }),
        ]),
        el('button', { type: 'button', className: 'button secondary', onClick: closePzCharModal }, [vfIcon('x'), 'Fechar']),
      ]),
      el('div', { className: 'vf-char-grid' }, [
        el('div', { id: 'vf-char-left-slot' }),
        el('div', { id: 'vf-char-right-slot', className: 'vf-char-right' }),
      ]),
    ]);

    const backdrop = el('div', {
      className: 'vf-modal-backdrop',
      onClick: closePzCharModal,
    }, [card]);

    host.replaceChildren(backdrop);
    renderPzCharModalBody();
    refreshLucide();
  }

  function renderFabricaEstudio() {
    stopVideoFactoryPolling();
    const token = vfState.activeRenderToken;
    vfState.lastJobsSignature = '';
    drawFabricaEstudio();
    loadStudioData(token, true);
  }

  // Peças que o painel de elenco (`video_factory_cast.js`) reaproveita.
  window.vfUi = { el, vfIcon, refreshLucide, notify, apiJson, buildFormField };
  window.renderFabricaCanais = renderFabricaCanais;
  window.renderFabricaEstudio = renderFabricaEstudio;
  window.stopVideoFactoryPolling = stopVideoFactoryPolling;
})();
