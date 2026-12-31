/* Elenco fixo do canal: fichas de aparência, modelos 3D e ponte com o criador local (vrm-avatar-maker). */
(() => {
  const LABELS = {
    skin_tone: 'Pele', hair_color: 'Cor do cabelo', facial_hair_color: 'Cor da barba', eye_color: 'Cor dos olhos', top_color: 'Cor de cima', bottom_color: 'Cor de baixo', shoes_color: 'Cor do sapato',
    build: 'Corpo', hair_style: 'Cabelo', facial_hair: 'Barba e bigode', eye_style: 'Olhos', glasses: 'Óculos', hat: 'Chapéu', top: 'Parte de cima', bottom: 'Parte de baixo',
  };
  const NAMES = {
    slim: 'Magro', average: 'Médio', athletic: 'Atlético', heavy: 'Robusto', bald: 'Careca', buzz: 'Raspado', short: 'Curto', medium: 'Médio', long: 'Longo', curly: 'Cacheado', bun: 'Coque', ponytail: 'Rabo de cavalo',
    none: 'Sem', stubble: 'Por fazer', goatee: 'Cavanhaque', full_beard: 'Barba cheia', mustache: 'Bigode', handlebar: 'Bigode curvo', normal: 'Normais', narrow: 'Estreitos', wide: 'Grandes', round: 'Redondos', square: 'Quadrados',
    sunglasses: 'Escuros', cap: 'Boné', beanie: 'Gorro', fedora: 'Chapéu', tshirt: 'Camiseta', hoodie: 'Moletom', jacket: 'Jaqueta', suit: 'Terno', shirt: 'Camisa', tank: 'Regata', jeans: 'Jeans', trousers: 'Calça', shorts: 'Bermuda', skirt: 'Saia',
  };
  const HANDOFF = 'avatar-handoff:';
  const state = { slug: '', title: '', data: null, draft: null, maker: null, busy: '', host: null };

  const api = (path, options) => window.vfUi.apiJson(`/api/video-factory/cast${path}${path.includes('?') ? '&' : '?'}channel=${encodeURIComponent(state.slug)}`, { cache: 'no-store', ...options });
  const asJson = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const blank = () => ({ actor_id: '', name: '', appearance: {} });
  const saved = () => state.data?.actors.find((a) => a.actor_id === state.draft?.actor_id);

  async function run(label, work) {
    state.busy = label;
    draw();
    try {
      await work();
    } catch (error) {
      window.vfUi.notify(error.message || 'Não foi possível concluir.');
    }
    state.busy = '';
    draw();
  }

  function take(result) {
    state.data.actors = result.actors;
    if (result.actor || result.profile) state.draft = structuredClone(result.actor || result.profile);
  }

  // Mesma regra de `actor_key` no servidor: o id sai do nome.
  const actorKey = (name) => String(name).trim().toLowerCase().normalize('NFD').replace(/\p{Mn}/gu, '').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24).replace(/_+$/, '');

  async function save() {
    if (!state.draft.name.trim()) throw new Error('Dê um nome ao personagem.');
    const twin = !state.draft.actor_id && state.data.actors.find((a) => a.actor_id === actorKey(state.draft.name));
    if (twin) throw new Error(`Já existe ${twin.name} no elenco com o mesmo id (${twin.actor_id}). Edite essa ficha ou use outro nome.`);
    take(await api('', asJson(state.draft)));
  }

  const upload = async (actorId, body) => take(await api(`/model?actor=${encodeURIComponent(actorId)}`, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body }));

  /** Abre o criador numa janela e recebe o avatar por `postMessage`, só da origem local dele. */
  function openMaker() {
    const { origin, url } = state.maker;
    const actor = saved();
    const popup = window.open(`${url}?host=${encodeURIComponent(window.location.origin)}`, 'avatar-maker', 'width=1200,height=820');
    if (!popup) {
      window.vfUi.notify('O navegador bloqueou a janela do criador 3D. Libere pop-ups desta página.');
      return;
    }
    let started = false;
    const reply = (type, extra) => popup.postMessage({ type: HANDOFF + type, version: 1, ...extra }, origin);
    const listen = async (event) => {
      if (event.origin !== origin || event.source !== popup || typeof event.data?.type !== 'string') return;
      const type = event.data.type;
      if (type === `${HANDOFF}ready` && !started) {
        started = true;
        reply('start', { name: actor.name, label: `elenco: ${actor.name}`.slice(0, 40) });
      } else if (type === `${HANDOFF}avatar`) {
        try {
          await upload(actor.actor_id, event.data.vrm);
          reply('received', { ok: true });
          window.vfUi.notify(`Modelo 3D salvo em ${actor.name}.`);
        } catch (error) {
          reply('received', { ok: false, error: error.message });
        }
        draw();
      } else if (type === `${HANDOFF}closed`) window.removeEventListener('message', listen);
    };
    window.addEventListener('message', listen);
  }

  function editor() {
    const { el, vfIcon, buildFormField } = window.vfUi;
    const { draft, data, busy } = state;
    const look = draft.appearance;
    const set = (key, value) => { if (value) look[key] = value; else delete look[key]; };
    const choices = Object.entries(data.options).map(([key, values]) => buildFormField(LABELS[key], el('select', { onChange: (e) => set(key, e.target.value) }, [
      el('option', { value: '', textContent: 'Padrão do estilo', selected: !look[key] }),
      ...values.map((v) => el('option', { value: v, textContent: NAMES[v] || v, selected: look[key] === v })),
    ])));
    const colors = data.colors.map((key) => {
      const input = el('input', { type: 'color', value: look[key] || '#888888', 'aria-label': LABELS[key], onInput: (e) => { set(key, e.target.value.toUpperCase()); toggle.checked = true; } });
      const toggle = el('input', { type: 'checkbox', checked: Boolean(look[key]), 'aria-label': `Usar ${LABELS[key].toLowerCase()} própria`, onChange: (e) => set(key, e.target.checked ? input.value.toUpperCase() : '') });
      return buildFormField(LABELS[key], el('div', { className: 'vf-cast-color' }, [toggle, input]));
    });
    const height = el('input', {
      type: 'range', min: data.height[0], max: data.height[1], step: 0.01, value: look.height_scale || 1,
      onInput: (e) => { const v = Number(e.target.value); if (v === 1) delete look.height_scale; else look.height_scale = v; heightText.textContent = `${Math.round(v * 100)}%`; },
    });
    const heightText = el('small', { className: 'vf-help', textContent: `${Math.round((look.height_scale || 1) * 100)}%` });
    const ready = Boolean(saved());
    const file = el('input', { type: 'file', accept: '.glb,.vrm', hidden: true, onChange: (e) => { const f = e.target.files[0]; if (f) run('Importando modelo...', async () => upload(draft.actor_id, f)); } });
    const act = (icon, text, onClick, disabled = false, kind = 'secondary') => el('button', { type: 'button', className: `button ${kind}`, disabled: Boolean(busy) || disabled, onClick }, [vfIcon(icon), text]);
    return el('div', {}, [
      el('div', { className: 'vf-grid-2' }, [
        buildFormField('Nome *', el('input', { type: 'text', maxlength: 60, value: draft.name, onInput: (e) => { draft.name = e.target.value; } }), ready ? `No roteiro: ${draft.actor_id}` : 'O nome vira o id usado no roteiro'),
        buildFormField('Altura', el('div', {}, [height, heightText])),
      ]),
      el('div', { className: 'vf-grid-3' }, [...choices, ...colors]),
      el('p', { className: 'vf-muted', textContent: draft.model_glb ? `Modelo 3D: ${draft.model_glb.split('/').pop()}` : 'Sem modelo 3D: usa o corpo do estilo, vestido com esta ficha.' }),
      el('div', { className: 'vf-modal-actions vf-cast-actions' }, [
        act('save', 'Salvar ficha', () => run('Salvando...', save), false, 'lime'),
        act('person-standing', 'Abrir Criador 3D (vrm-avatar-maker)', openMaker, !ready || !state.maker),
        act('wand-sparkles', 'Gerar modelo pela ficha', () => run('Gerando modelo...', async () => {
          await save();
          const result = await api('/generate', asJson({ actor_id: state.draft.actor_id }));
          take(result);
          if (!result.generated) throw new Error(`Sem modelo 3D: ${result.reasons.join('; ')}. O corpo do estilo continua valendo.`);
        }), !ready),
        act('upload', 'Importar .glb ou .vrm', () => file.click(), !ready),
        ready ? act('trash-2', 'Excluir', () => { if (window.confirm(`Excluir ${draft.name} do elenco? O modelo 3D dele também será apagado.`)) run('Excluindo...', async () => { take(await api(`?actor=${encodeURIComponent(draft.actor_id)}`, { method: 'DELETE' })); state.draft = blank(); }); }) : null,
        file,
      ]),
      ready ? null : el('small', { className: 'vf-help', textContent: 'Salve a ficha para ligar um modelo 3D.' }),
    ]);
  }

  function close() {
    state.host?.remove();
    state.host = null;
    document.removeEventListener('keydown', onKey);
  }
  const onKey = (event) => { if (event.key === 'Escape') close(); };

  function draw() {
    if (!state.host) return;
    const { el, vfIcon, refreshLucide } = window.vfUi;
    const body = !state.data ? el('p', { className: 'vf-muted', textContent: 'Carregando elenco...' }) : el('div', { className: 'vf-cast-grid' }, [
      el('div', { className: 'vf-cast-list' }, [
        ...state.data.actors.map((a) => el('button', { type: 'button', className: `button ${a.actor_id === state.draft.actor_id ? 'lime' : 'secondary'}`, onClick: () => { state.draft = structuredClone(a); draw(); } }, [vfIcon(a.model_glb ? 'box' : 'user-round'), a.name])),
        el('button', { type: 'button', className: 'button secondary', onClick: () => { state.draft = blank(); draw(); } }, [vfIcon('plus'), 'Novo personagem']),
      ]),
      editor(),
    ]);
    state.host.replaceChildren(el('div', { className: 'vf-modal-backdrop', onClick: close }, [
      el('div', { className: 'vf-modal-card vf-cast-card', role: 'dialog', 'aria-label': 'Elenco do canal', onClick: (e) => e.stopPropagation() }, [
        el('div', { className: 'vf-panel-head' }, [
          el('div', {}, [el('h3', { textContent: `Elenco de ${state.title}` }), el('p', { className: 'vf-muted', role: 'status', textContent: state.busy || 'O roteiro que citar o id de um personagem usa sempre esta aparência.' })]),
          el('button', { type: 'button', className: 'button secondary', onClick: close }, [vfIcon('x'), 'Fechar']),
        ]),
        body,
      ]),
    ]));
    refreshLucide();
  }

  window.openCastPanel = async (slug, title) => {
    close();
    Object.assign(state, { slug, title, data: null, draft: blank(), maker: null, busy: '', host: document.body.appendChild(document.createElement('div')) });
    document.addEventListener('keydown', onKey);
    draw();
    try {
      state.data = await api('');
      if (state.data.actors.length) state.draft = structuredClone(state.data.actors[0]);
      draw();
      // Ligado antes do clique: o navegador só deixa abrir a janela na hora em que a pessoa aperta o botão.
      if (state.data.maker_available) state.maker = await api('/maker', { method: 'POST' });
    } catch (error) {
      window.vfUi.notify(error.message);
      if (!state.data) close();
    }
    draw();
  };
})();
