(function () {
  'use strict';

  const vfState = {
    channels: [],
    templates: [],
    selectedChannelId: null,
    isCreating: false,
    loadingChannels: false,
    savingChannel: false,
    dnaJob: null,
    dnaPollingTimer: null,
    jobs: [],
    jobsChannelFilter: 'all',
    loadingJobs: false,
    creatingJob: false,
    jobsPollingTimer: null,
    activeRenderToken: 0,
    dnaTab: 'markdown',
    expandedJobs: new Set(),
    lastJobsSignature: '',
    studioForm: {
      channel_id: '',
      template_type: 'dna_2d',
      tema: '',
      modo_teste_rapido: false,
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
      aguardando_aprovacao: { label: 'Aguardando aprovação', cls: 'vf-badge-ok' },
      completed: { label: 'Concluído', cls: 'vf-badge-ok' },
      concluido: { label: 'Concluído', cls: 'vf-badge-ok' },
      failed: { label: 'Erro', cls: 'vf-badge-err' },
      erro: { label: 'Erro', cls: 'vf-badge-err' },
    };
    return map[String(status || '').toLowerCase()] || { label: status || 'Desconhecido', cls: 'vf-badge-muted' };
  }

  function isJobFinishedSuccess(status) {
    return ['completed', 'concluido', 'aguardando_aprovacao'].includes(String(status || '').toLowerCase());
  }

  function isJobActive(status) {
    return ['queued', 'running', 'em_progresso'].includes(String(status || '').toLowerCase());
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

  async function loadChannels(preserveSelection = true) {
    const token = vfState.activeRenderToken;
    vfState.loadingChannels = true;
    try {
      const data = await apiJson('/api/video-factory/channels', { cache: 'no-store' });
      if (token !== vfState.activeRenderToken) return;
      vfState.channels = Array.isArray(data.channels) ? data.channels : [];
      if (!vfState.isCreating) {
        const stillExists = preserveSelection && vfState.channels.some((c) => Number(c.id) === Number(vfState.selectedChannelId));
        if (!stillExists) {
          vfState.selectedChannelId = vfState.channels.length ? vfState.channels[0].id : null;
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

    vfState.savingChannel = true;
    drawFabricaCanais();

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
      await loadChannels(true);
    } catch (error) {
      notify(`Erro ao salvar canal: ${error.message}`);
    } finally {
      vfState.savingChannel = false;
      drawFabricaCanais();
    }
  }

  async function handleDeleteChannel(channel) {
    if (!channel) return;
    const confirmed = window.confirm(
      `Excluir o canal "${channel.nome}"? Esta ação remove as configurações, referências e jobs vinculados a este canal.`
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

    const form = el('form', { className: 'vf-form', onSubmit: handleSaveChannel }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: isNew ? 'Novo canal da fábrica' : `Configurações — ${draft.nome}` }),
          el('p', {
            className: 'vf-muted',
            textContent: isNew
              ? 'Preencha os parâmetros editoriais, de voz e publicação. O slug será gerado automaticamente se ficar vazio.'
              : `Slug: ${draft.slug} · Pasta: ${draft.channel_dir || `media/video_factory/${draft.slug}`}`,
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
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

      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Nome do canal *', el('input', { type: 'text', name: 'nome', value: draft.nome || '', placeholder: 'Ex.: Curiosidades Históricas', required: 'true' })),
        buildFormField('Slug (opcional)', el('input', { type: 'text', name: 'slug', value: draft.slug || '', placeholder: 'Gerado automaticamente do nome' }), 'Usado na pasta media/video_factory/<slug>/'),
      ]),

      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Nicho', el('input', { type: 'text', name: 'nicho', value: draft.nicho || '', placeholder: 'Ex.: História, Finanças, Ciência' })),
        buildFormField('Público-alvo', el('input', { type: 'text', name: 'publico_alvo', value: draft.publico_alvo || '', placeholder: 'Ex.: Adultos 18–35 interessados em...' })),
        buildFormField('Tom de voz', el('input', { type: 'text', name: 'tom_de_voz', value: draft.tom_de_voz || '', placeholder: 'Ex.: Dinâmico, investigativo, direto' })),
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

      el('div', { className: 'vf-checks-row' }, [
        buildCheckboxField('ativo', 'Canal ativo', draft.ativo),
        buildCheckboxField('usar_publish_at', 'Agendar com publishAt', draft.usar_publish_at),
        buildCheckboxField('aprovacao_manual', 'Exigir aprovação manual', draft.aprovacao_manual),
        buildCheckboxField('declarar_conteudo_sintetico', 'Declarar conteúdo sintético/IA', draft.declarar_conteudo_sintetico),
      ]),
    ]);

    return el('section', { className: 'panel vf-panel' }, [form]);
  }

  function renderRefsAndDnaPanels(channel) {
    const refs = channel.refs || {};
    const slots = ['ref1', 'ref2', 'ref3'];

    const refCards = slots.map((slot, idx) => {
      const info = refs[slot] || { exists: false, size_bytes: 0 };
      const fileInput = el('input', {
        type: 'file',
        accept: 'video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm',
        className: 'vf-file-input',
      });
      const uploadBtn = el('button', {
        type: 'button',
        className: 'button secondary',
        onClick: () => handleUploadRefFile(channel.id, slot, fileInput, uploadBtn),
      }, [vfIcon('upload'), 'Enviar arquivo']);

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

      return el('article', { className: 'vf-ref-card' }, [
        el('div', { className: 'vf-ref-head' }, [
          el('strong', { textContent: `Referência ${idx + 1} (${slot}.mp4)` }),
          el('span', {
            className: `vf-badge ${info.exists ? 'vf-badge-ok' : 'vf-badge-muted'}`,
            textContent: info.exists ? `Pronto · ${formatBytes(info.size_bytes)}` : 'Não enviado',
          }),
        ]),
        el('div', { className: 'vf-ref-controls' }, [fileInput, uploadBtn]),
        el('div', { className: 'vf-ref-controls' }, [pathInput, copyBtn]),
      ]);
    });

    const activeDnaJob =
      vfState.dnaJob && Number(vfState.dnaJob.channel_id) === Number(channel.id)
        ? vfState.dnaJob
        : null;
    const isExtracting = activeDnaJob && isJobActive(activeDnaJob.status);

    const extractBtn = el('button', {
      type: 'button',
      className: 'button lime',
      disabled: Boolean(isExtracting || !channel.refs_count),
      onClick: () => handleStartDnaExtraction(channel),
    }, [vfIcon(isExtracting ? 'loader-circle' : 'sparkles'), isExtracting ? 'Extraindo DNA...' : 'Extrair DNA de Animação']);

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
          el('h2', { textContent: 'Vídeos de referência & Extração de DNA' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Envie até 3 vídeos de referência (por upload ou caminho local) para medir cortes/ASL via FFmpeg e gerar o DNA de animação.',
          }),
        ]),
        extractBtn,
      ]),
      el('div', { className: 'vf-refs-grid' }, refCards),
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

    const dnaEditorPanel = el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'Visualizador / Editor de DNA' }),
          el('p', { className: 'vf-muted', textContent: 'Sincronizado com DNA_ANIMACAO.md e dna_config.json na pasta do canal.' }),
        ]),
        el('div', { className: 'vf-actions' }, [mdTabBtn, jsonTabBtn, saveDnaBtn]),
      ]),
      mdWrap,
      jsonWrap,
    ]);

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

    const oauthPanel = el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('div', {}, [
          el('h2', { textContent: 'YouTube OAuth individual do canal' }),
          el('p', {
            className: 'vf-muted',
            textContent: 'Salve o client_secret.json do Google Cloud e autorize este canal individualmente (gera youtube_token.json na pasta do canal).',
          }),
        ]),
        el('div', { className: 'vf-actions' }, [
          el('span', { className: `vf-badge ${ytBadge.cls}`, textContent: ytBadge.text }),
          connectYtBtn,
        ]),
      ]),
      el('div', { className: 'vf-oauth-body' }, [
        el('div', { className: 'vf-ref-controls' }, [secretFileInput, saveSecretBtn]),
        secretJsonArea,
      ]),
    ]);

    return [refsPanel, dnaEditorPanel, oauthPanel];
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
          el('p', { textContent: 'Gerencie perfis independentes de canais, vídeos de referência, extração automática de DNA visual e credenciais YouTube OAuth.' }),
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
      return el('button', {
        type: 'button',
        className: `vf-channel-item ${selected ? 'is-selected' : ''}`,
        onClick: () => {
          vfState.isCreating = false;
          vfState.selectedChannelId = ch.id;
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
          el('span', { textContent: `${ch.formato || '16:9'} · ${ch.nicho || 'Sem nicho'}` }),
          el('span', { textContent: `${ch.refs_count || 0}/3 refs · ${ch.youtube_connected ? 'YT OK' : 'Sem YT'}` }),
        ]),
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
          el('p', { textContent: 'Crie o primeiro canal da Fábrica de Vídeos para configurar referências, DNA de animação e OAuth do YouTube.' }),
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

    appView.replaceChildren(root);
    refreshLucide();
  }

  function renderFabricaCanais() {
    stopVideoFactoryPolling();
    drawFabricaCanais();
    loadChannels(true);
  }

  // --- Estúdio & Fila (Fase 2) ---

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
        (j.preview_urls || []).length,
        j.atualizado_em,
      ])
    );
  }

  async function loadStudioData(token, forceFullDraw = false) {
    if (token !== vfState.activeRenderToken) return;
    if (vfState.jobsPollingTimer) {
      window.clearTimeout(vfState.jobsPollingTimer);
      vfState.jobsPollingTimer = null;
    }
    vfState.loadingJobs = true;
    try {
      const [jobsData, channelsData, templatesData] = await Promise.all([
        apiJson('/api/video-factory/jobs', { cache: 'no-store' }),
        apiJson('/api/video-factory/channels', { cache: 'no-store' }),
        apiJson('/api/video-factory/templates', { cache: 'no-store' }),
      ]);
      if (token !== vfState.activeRenderToken) return;

      const prevChannelCount = vfState.channels.length;
      const prevTemplateCount = vfState.templates.length;
      vfState.jobs = Array.isArray(jobsData.jobs) ? jobsData.jobs : [];
      vfState.channels = Array.isArray(channelsData.channels) ? channelsData.channels : [];
      vfState.templates = Array.isArray(templatesData.templates) ? templatesData.templates : [];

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

      // Auto-expande o job mais recente concluído com vídeo se ainda não expandido manualmente
      vfState.jobs.forEach((job) => {
        if (isJobFinishedSuccess(job.status) && job.has_video && vfState.expandedJobs.size === 0) {
          vfState.expandedJobs.add(job.job_id);
        }
      });

      const nextSig = computeJobsSignature(vfState.jobs);
      const structureChanged =
        forceFullDraw ||
        prevChannelCount !== vfState.channels.length ||
        prevTemplateCount !== vfState.templates.length ||
        !document.querySelector('#vf-studio-jobs-container');

      if (structureChanged) {
        vfState.lastJobsSignature = nextSig;
        drawFabricaEstudio();
      } else if (nextSig !== vfState.lastJobsSignature) {
        vfState.lastJobsSignature = nextSig;
        renderStudioJobsContainer();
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
    const templateType = vfState.studioForm.template_type || 'dna_2d';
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
          template_type: templateType,
          tema,
          modo_teste_rapido: modoTesteRapido,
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

  function renderJobCard(job) {
    const badge = statusBadgeMeta(job.status);
    const progress = Math.max(0, Math.min(100, Math.round(Number(job.progresso || 0))));
    const finishedOk = isJobFinishedSuccess(job.status);
    const isExpanded = vfState.expandedJobs.has(job.job_id);

    const toggleExpandBtn = finishedOk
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
        }, [vfIcon(isExpanded ? 'chevron-up' : 'chevron-down'), isExpanded ? 'Recolher detalhes' : 'Ver vídeo e roteiro'])
      : null;

    const deleteBtn = el('button', {
      type: 'button',
      className: 'button danger',
      onClick: () => handleDeleteJob(job),
    }, [vfIcon('trash-2'), 'Excluir']);

    let detailsBlock = null;
    if (finishedOk && isExpanded) {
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

      const previews = Array.isArray(job.preview_urls) ? job.preview_urls : [];
      if (previews.length) {
        mediaChildren.push(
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

      const scriptText = job.roteiro
        ? JSON.stringify(job.roteiro, null, 2)
        : (job.roteiro_json || '');

      detailsBlock = el('div', { className: 'vf-job-details' }, [
        mediaChildren.length ? el('div', { className: 'vf-media-grid' }, mediaChildren) : null,
        scriptText
          ? el('details', { open: previews.length === 0 ? 'true' : null }, [
              el('summary', { className: 'vf-field-label', textContent: 'Visualizar roteiro JSON gerado' }),
              el('pre', { className: 'vf-script-pre', textContent: scriptText }),
            ])
          : null,
      ]);
    }

    return el('article', { className: 'vf-job-card', 'data-job-id': job.job_id }, [
      el('div', { className: 'vf-job-top' }, [
        el('div', { className: 'vf-job-title' }, [
          el('strong', { textContent: job.titulo || job.tema || job.channel_nome || `Canal #${job.channel_id}` }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: job.channel_nome || `Canal #${job.channel_id}` }),
          el('span', { className: 'vf-badge vf-badge-muted', textContent: (job.template_type || job.tipo || 'dna').toUpperCase() }),
          el('code', { className: 'vf-job-id', textContent: job.job_id }),
        ]),
        el('div', { className: 'vf-job-actions' }, [
          el('span', { className: `vf-badge ${badge.cls}`, textContent: badge.label }),
          toggleExpandBtn,
          deleteBtn,
        ]),
      ]),
      el('div', { className: 'vf-job-meta' }, [
        el('span', { textContent: `Etapa: ${job.etapa || '—'}` }),
        el('span', { textContent: `Progresso: ${progress}%` }),
        job.duration_sec ? el('span', { textContent: `Duração: ${Number(job.duration_sec).toFixed(1)}s` }) : null,
        job.gl_renderer ? el('span', { textContent: `WebGL: ${job.gl_renderer}` }) : null,
        el('span', { textContent: `Criado em: ${formatDate(job.criado_em)}` }),
        job.concluido_em ? el('span', { textContent: `Concluído em: ${formatDate(job.concluido_em)}` }) : null,
      ]),
      el('div', { className: 'progress-track vf-job-bar' }, [
        el('span', { style: `width:${progress}%` }),
      ]),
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
          el('p', { textContent: 'Use o painel "Gerar Novo Vídeo" acima ou extraia o DNA de um canal para acompanhar a fila aqui.' }),
        ])
      );
    } else {
      const list = el('div', { className: 'vf-jobs-list' }, filteredJobs.map(renderJobCard));
      container.replaceChildren(list);
    }
    refreshLucide();
  }

  function renderStudioCreatePanel() {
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

    const channelSelect = el('select', {
      name: 'channel_id',
      disabled: !vfState.channels.length,
      onChange: (e) => { vfState.studioForm.channel_id = e.target.value; },
    }, vfState.channels.length
      ? vfState.channels.map((ch) =>
          el('option', {
            value: String(ch.id),
            selected: String(vfState.studioForm.channel_id) === String(ch.id),
            textContent: `${ch.nome} (${ch.formato || '16:9'})`,
          })
        )
      : [el('option', { value: '', textContent: 'Nenhum canal cadastrado — crie em Canais & DNA' })]);

    const templateSelect = el('select', {
      name: 'template_type',
      onChange: (e) => {
        vfState.studioForm.template_type = e.target.value;
        const tpl = vfState.templates.find((t) => t.id === e.target.value);
        if (tpl) templateDesc.textContent = `${tpl.nome}: ${tpl.descricao}`;
      },
    }, (vfState.templates.length
      ? vfState.templates
      : [
          { id: 'dna_2d', nome: 'DNA 2D Motion' },
          { id: 'pz_3d_isometric', nome: 'Project Zomboid 3D Isométrico' },
        ]
    ).map((tpl) =>
      el('option', {
        value: tpl.id,
        selected: vfState.studioForm.template_type === tpl.id,
        textContent: tpl.nome,
      })
    ));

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
            textContent: 'Pipeline completo: Roteiro → Narração edge-tts + Timestamps → Renderização Remotion (2D ou 3D Three.js) → MP4 + Previews.',
          }),
        ]),
        el('button', {
          type: 'submit',
          className: 'button lime',
          disabled: vfState.creatingJob || !vfState.channels.length,
        }, [vfIcon(vfState.creatingJob ? 'loader-circle' : 'clapperboard'), vfState.creatingJob ? 'Iniciando...' : 'Gerar Vídeo']),
      ]),

      el('div', { className: 'vf-grid-3' }, [
        buildFormField('Canal *', channelSelect),
        buildFormField('Template visual *', templateSelect),
        buildFormField('Tema do vídeo *', temaInput),
      ]),

      templateDesc,

      el('div', { className: 'vf-checks-row' }, [
        buildCheckboxField(
          'modo_teste_rapido',
          'Modo Teste Rápido (sem LLM, ~5s)',
          vfState.studioForm.modo_teste_rapido,
          (e) => { vfState.studioForm.modo_teste_rapido = Boolean(e.target.checked); }
        ),
      ]),

      el('details', {}, [
        el('summary', { className: 'vf-field-label', textContent: 'Roteiro JSON manual (opcional)' }),
        el('div', { style: 'margin-top: 8px;' }, [scriptTextarea]),
      ]),
    ]);

    return el('section', { className: 'panel vf-panel' }, [form]);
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
          el('h1', { textContent: 'Estúdio & Fila de Produção' }),
          el('p', { textContent: 'Dispare produções 2D ou 3D isométricas, acompanhe o progresso em tempo real e assista aos vídeos renderizados.' }),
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

    root.appendChild(renderStudioCreatePanel());

    const jobsSection = el('section', { className: 'panel vf-panel' }, [
      el('div', { className: 'vf-panel-head' }, [
        el('h2', { textContent: 'Fila e histórico de jobs' }),
      ]),
      el('div', { id: 'vf-studio-jobs-container' }),
    ]);

    root.appendChild(jobsSection);
    appView.replaceChildren(root);
    renderStudioJobsContainer();
    refreshLucide();
  }

  function renderFabricaEstudio() {
    stopVideoFactoryPolling();
    const token = vfState.activeRenderToken;
    vfState.lastJobsSignature = '';
    drawFabricaEstudio();
    loadStudioData(token, true);
  }

  window.renderFabricaCanais = renderFabricaCanais;
  window.renderFabricaEstudio = renderFabricaEstudio;
  window.stopVideoFactoryPolling = stopVideoFactoryPolling;
})();
