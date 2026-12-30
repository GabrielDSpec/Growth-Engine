// The studio: pick a theme and a style, move the knobs, watch the pack follow, download it.
// The preview is view.html in an iframe given the edited style as ?style=<json>. Each change loads
// a new iframe behind the current one and fades it in when it is ready, so the scene never blanks;
// the live scene keeps its camera across reloads (src/live.js). The state lives in the URL hash,
// so a link brings back the same pack.
import { surface } from './surface.js';
import { zip } from './zip.js';

const KNOBS = [
  ['round', 'Roundness', 0, 0.6, 0.05],
  ['facets', 'Facets', 5, 16, 1],
  ['chunk', 'Chunkiness', 0.7, 1.4, 0.05],
  ['jitter', 'Hand-made wobble', 0, 1, 0.05],
  ['roofPitch', 'Roof pitch', 0.6, 1.6, 0.05],
  // baked into the files (src/shade.js); the last value is the default for styles that leave it out
  ['ao', 'Contact shadows', 0, 1, 0.05, 0.5],
  ['gradient', 'Light from above', 0, 0.6, 0.05, 0.25],
  ['vary', 'Colour variation', 0, 0.2, 0.01, 0.06],
  ['warmth', 'Shadow warmth', -1, 1, 0.1, 0],
];
// One line under each option: what it changes, and whether it ships in the files.
const HELP = {
  round: 'How soft the edges of boxes are, from sharp to pillowy.',
  facets: 'Sides on every round shape, from low-poly to smooth. More facets, more triangles.',
  chunk: 'Thickness of posts, beams and trunks, from slender to chunky.',
  jitter: 'How crooked and hand-made the parts sit. 0 is machined.',
  roofPitch: 'How steep roofs rise, and how tall tents and domes stand. Hidden in themes that never use it.',
  ao: 'Darkens creases, corners and the foot of each asset. Baked into the files.',
  gradient: 'Darker toward the base, lighter on top. Baked into the files.',
  vary: 'Each part a slightly different shade of its colour, so no two planks match.',
  warmth: 'Baked shadows lean blue (left) or red (right). Baked into the files.',
  hue: 'Turns every colour of the pack around the colour wheel at once.',
  sat: 'Every colour more muted (left) or more vivid (right).',
  light: 'Every colour darker or lighter. Picking a single colour below keeps these and resets them.',
  flat: 'One flat shade per face, for a low-poly look.',
  texture: 'Procedural wood, stone, shingle and ground textures, in the files as small JPEGs: heavier files.',
  toon: 'Cel shading: unlit flat colours in light and shadow bands, and an ink outline. Doubles the triangles.',
  material: 'The role to tune. Its surface ships in the files; engines light it with their own lights. Toon ignores it.',
  roughness: 'Glossy (left) to matte (right). Glossy roles reflect the sky.',
  metalness: 'Plain (left) to metal (right): metal takes its colour from what it reflects.',
  opacity: 'See-through (left) to solid (right). For thin parts: glass, water, ice.',
};
const MATERIAL = [
  ['roughness', 'Roughness'],
  ['metalness', 'Metalness'],
  ['opacity', 'Opacity'],
];
const help = (key) => {
  const id = `help-${key}`;
  return [Object.assign(document.createElement('small'), { id, className: 'help', textContent: HELP[key] }), id];
};
const $ = (id) => document.getElementById(id);
const stage = $('stage');
const status = $('status');
const panel = $('panel');
const toolbar = $('toolbar');
const menu = $('menu');
const themes = await (await fetch('themes/index.json')).json();
const narrow = matchMedia('(max-width: 760px), (max-height: 480px) and (pointer: coarse)');

const state = { theme: 'village', scene: 'meadow', view: 'scene' };
let base; // the style file as loaded
let edits; // { knob: value, flat, toon, palette: { role: colour } } on top of it
let frame = null; // the iframe on show
let role = null; // the role the material sliders tune

function chips(el, values, selected, pick) {
  el.replaceChildren(...values.map((v) => {
    const b = Object.assign(document.createElement('button'), { textContent: v, onclick: () => pick(v) });
    b.setAttribute('aria-pressed', v === selected);
    return b;
  }));
}

async function load({ theme, scene, view, style } = {}) {
  state.theme = theme in themes ? theme : 'village';
  state.scene = themes[state.theme].includes(scene) ? scene : themes[state.theme][0];
  state.view = view === 'sheet' ? 'sheet' : 'scene';
  chips($('themes'), Object.keys(themes), state.theme, (t) => load({ theme: t, view: state.view }));
  chips($('styles'), themes[state.theme], state.scene, (s) => load({ theme: state.theme, scene: s, view: state.view }));
  for (const b of document.querySelectorAll('[data-view]')) b.setAttribute('aria-pressed', b.dataset.view === state.view);
  base = await (await fetch(`styles/${state.scene}.json`)).json();
  $('style-help').textContent = `${base.description} The options below start from it.`;
  try {
    edits = style ? JSON.parse(style) : {};
  } catch {
    edits = {};
  }
  edits.palette ??= {};
  document.body.style.background = edits.palette.background ?? base.palette.background;
  controls();
  render();
}

/** One slider row: label, value, a line of help, the range. */
function slider(k, label, min, max, step, value, set) {
  const fill = (input) => input.style.setProperty('--p', `${((input.value - input.min) / (input.max - input.min)) * 100}%`);
  const row = Object.assign(document.createElement('label'), { className: 'knob' });
  row.dataset.key = k;
  const input = Object.assign(document.createElement('input'), { type: 'range', min, max, step, value });
  const out = Object.assign(document.createElement('output'), { value });
  fill(input);
  input.oninput = () => {
    out.value = input.value;
    fill(input);
    set(Number(input.value));
  };
  const [note, id] = help(k);
  input.setAttribute('aria-describedby', id);
  row.append(Object.assign(document.createElement('span'), { textContent: label }), out, note, input);
  return Object.assign(row, { input, out });
}

// Turn the whole palette at once: hue around the wheel, saturation and brightness. Applied on top
// of each colour (background excepted: it is the stage, not the pack); picking one colour bakes it.
const TUNE = [
  ['hue', 'Hue shift', -180, 180, 5],
  ['sat', 'Saturation', -1, 1, 0.05],
  ['light', 'Brightness', -0.3, 0.3, 0.02],
];
const tuned = () => TUNE.some(([k]) => edits.tune?.[k]);
function adjust(hex) {
  const t = edits.tune ?? {};
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  let h = 0;
  let s = 0;
  let l = (max + min) / 2;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = (max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4) / 6;
  }
  h = (((h + (t.hue ?? 0) / 360) % 1) + 1) % 1;
  s = Math.min(1, Math.max(0, s * (1 + (t.sat ?? 0))));
  l = Math.min(1, Math.max(0, l + (t.light ?? 0)));
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const ch = (x) => {
    x = (x + 1) % 1;
    const v = x < 1 / 6 ? p + (q - p) * 6 * x : x < 1 / 2 ? q : x < 2 / 3 ? p + (q - p) * (2 / 3 - x) * 6 : p;
    return Math.round(v * 255).toString(16).padStart(2, '0');
  };
  return `#${ch(h + 1 / 3)}${ch(h)}${ch(h - 1 / 3)}`;
}
/** A role's colour as the pack shows it: its edit or the style's, then the palette tuning. */
const colourOf = (role) => {
  const c = edits.palette[role] ?? base.palette[role];
  return role === 'background' || !tuned() ? c : adjust(c);
};
/** The edits the preview gets: the tuning already applied to every colour. */
const pageEdits = () => {
  if (!tuned()) return edits;
  const { tune, ...rest } = edits;
  return { ...rest, palette: Object.fromEntries(Object.keys(base.palette).map((r) => [r, colourOf(r)])) };
};
/** A standalone style file: baked tuning plus explicit overrides, ready for scripts/export.mjs. */
const styleFile = () => {
  const { palette = {}, ...overrides } = pageEdits();
  const file = { ...base, ...overrides, palette: { ...base.palette, ...palette } };
  for (const k of ['toon', 'texture']) if (!file[k]) delete file[k]; // switched off: no key, as in a style written without it
  // the sliders' values over the file's, role by role
  const materials = { ...base.materials };
  for (const [r, m] of Object.entries(overrides.materials ?? {})) materials[r] = { ...materials[r], ...m };
  if (Object.keys(materials).length) file.materials = materials;
  else delete file.materials;
  return file;
};

function controls() {
  const value = (k) => edits[k] ?? base[k] ?? KNOBS.find(([key]) => key === k)?.[5];
  $('knobs').replaceChildren(...KNOBS.map(([k, label, min, max, step]) => slider(k, label, min, max, step, value(k), (v) => ((edits[k] = v), render()))));
  // toon on keeps the style's own ink and line, if it has them
  for (const [key, label, on] of [['flat', 'Faceted shading', (c) => c], ['toon', 'Toon', (c) => c && (base.toon || {})], ['texture', 'Textures', (c) => c && (base.texture || true)]]) {
    const row = Object.assign(document.createElement('label'), { className: 'toggle' });
    row.dataset.key = key;
    const box = Object.assign(document.createElement('input'), { type: 'checkbox', checked: Boolean(value(key)) });
    box.onchange = () => {
      edits[key] = on(box.checked);
      render();
    };
    const [note, id] = help(key);
    box.setAttribute('aria-describedby', id);
    row.append(label, box);
    $('knobs').append(row, note);
  }

  materials();

  const swatches = {};
  const repaint = () => {
    for (const [role, input] of Object.entries(swatches)) input.value = colourOf(role);
  };
  const tuners = TUNE.map(([k, label, min, max, step]) =>
    slider(k, label, min, max, step, edits.tune?.[k] ?? 0, (v) => {
      edits.tune = { ...edits.tune, [k]: v };
      repaint();
      render();
    }),
  );
  $('tune').replaceChildren(...tuners);
  $('palette').replaceChildren(...Object.keys(base.palette).map((role) => {
    const row = Object.assign(document.createElement('label'), { className: 'role' });
    const dot = Object.assign(document.createElement('span'), { className: 'swatch' });
    const input = Object.assign(document.createElement('input'), { type: 'color', value: colourOf(role) });
    input.setAttribute('aria-label', role);
    swatches[role] = input;
    input.oninput = () => {
      if (tuned()) {
        // picking one colour bakes the tuning into all of them, so what you pick is what you get
        for (const r of Object.keys(base.palette)) if (r !== role) edits.palette[r] = colourOf(r);
        delete edits.tune;
        for (const t of tuners) (t.input.value = 0), (t.out.value = 0), t.input.style.setProperty('--p', '50%'); // 0 is mid-range
      }
      edits.palette[role] = input.value;
      if (role === 'background') document.body.style.background = input.value;
      render();
    };
    dot.append(input);
    row.append(dot, Object.assign(document.createElement('span'), { textContent: role }));
    return row;
  }));
}

/** A role picker and its three sliders, starting from the file's values or the name's defaults. */
function materials() {
  const roles = Object.keys(base.palette).filter((r) => r !== 'background');
  if (!roles.includes(role)) role = roles.find((r) => surface(r).roughness < 0.6) ?? roles[0];
  const pick = Object.assign(document.createElement('select'), { className: 'pick' });
  pick.append(...roles.map((r) => Object.assign(document.createElement('option'), { value: r, textContent: r, selected: r === role })));
  pick.setAttribute('aria-label', 'Material role');
  const [note, id] = help('material');
  pick.setAttribute('aria-describedby', id);
  const value = (k) => edits.materials?.[role]?.[k] ?? base.materials?.[role]?.[k] ?? (k === 'opacity' ? 1 : surface(role)[k]);
  const sliders = () => MATERIAL.map(([k, label]) => slider(k, label, 0, 1, 0.05, value(k), (v) => {
    edits.materials = { ...edits.materials, [role]: { ...edits.materials?.[role], [k]: v } };
    render();
  }));
  const box = document.createElement('div');
  box.replaceChildren(...sliders());
  pick.onchange = () => {
    role = pick.value;
    box.replaceChildren(...sliders());
  };
  $('materials').replaceChildren(pick, note, box);
}

const edited = () => Object.keys(edits).length > 1 || Object.keys(edits.palette).length > 0;
const pad = () => {
  const top = Math.ceil(toolbar.getBoundingClientRect().bottom + 8);
  if (panel.classList.contains('closed')) return { left: 0, bottom: 0, top };
  const css = getComputedStyle(panel);
  return narrow.matches
    ? { left: 0, bottom: panel.offsetHeight + parseFloat(css.bottom), top }
    : { left: panel.offsetWidth + parseFloat(css.left), bottom: 0, top };
};

// Colours, contact shadows, light from above, colour variation and shadow warmth change no shape: the scene on
// show recolours itself (window.restyle in src/main.js) instead of being built again.
const INSTANT = ['ao', 'gradient', 'vary', 'warmth'];
const shapeOf = () => JSON.stringify({ ...state, ...Object.fromEntries(Object.entries(edits).filter(([k]) => !['palette', 'tune', ...INSTANT].includes(k))) });
let shape = null; // shapeOf() for the frame on show
let timer;
let loading = 0;
let shown = 0; // the load id on show: loading === shown when nothing is on its way
const keepHash = () => {
  const hash = new URLSearchParams({ theme: state.theme, scene: state.scene, view: state.view, ...(edited() && { style: JSON.stringify(edits) }) });
  history.replaceState(null, '', `#${hash}`);
};
function render() {
  clearTimeout(timer);
  if (state.view === 'scene' && loading === shown && shape === shapeOf() && frame?.contentWindow.restyle) {
    frame.contentWindow.restyle(pageEdits());
    keepHash();
    return;
  }
  say('Rendering…', false, true); // now, while the page can still paint it: the rebuild may hold it
  timer = setTimeout(() => {
    keepHash();
    const nextShape = shapeOf();
    const q = new URLSearchParams({ scene: state.scene, theme: state.theme, view: state.view, ...(edited() && { style: JSON.stringify(pageEdits()) }) });
    const { left, bottom, top } = pad();
    if (state.view === 'scene') {
      q.set('live', '1');
      q.set('pad', left);
      q.set('padb', bottom);
      q.set('padt', narrow.matches ? top : 0);
    } else if (narrow.matches) q.set('scroll', '1');
    const next = Object.assign(document.createElement('iframe'), { title: 'Asset pack preview', src: `view.html?${q}` });
    if (state.view === 'sheet') Object.assign(next.style, {
      left: `${left + 8}px`, top: `${top}px`,
      width: `calc(100% - ${left + 16}px)`, height: `calc(100% - ${top + bottom}px)`,
    });
    stage.append(next);
    show(++loading, next, nextShape);
  }, 200);
}

/** Wait until the new preview is ready, then fade it in over the old one; or say why it failed. */
async function show(id, next, nextShape) {
  $('download').disabled = true;
  for (;;) {
    await new Promise((r) => setTimeout(r, 60));
    if (id !== loading) return next.remove();
    const body = next.contentDocument?.body;
    if (body?.dataset.error) {
      shown = id;
      next.remove();
      say(`This style breaks a rule: ${body.dataset.error}`, true);
      $('download').disabled = !frame;
      return;
    }
    if (body?.dataset.ready === '1') break;
  }
  next.classList.add('shown');
  const old = frame;
  frame = next;
  fitScene();
  shown = id;
  shape = nextShape;
  setTimeout(() => old?.remove(), 400);
  say('');
  summarize();
  tools();
  $('download').disabled = false;
  document.body.dataset.ready = '1'; // for headless captures of the studio
}

// What the showcase scene costs, against SKILL.md's scene budgets (smooth style), and which shape
// knobs the theme reads: a knob it never reads (roof pitch in a theme of flat roofs) would move and change nothing.
const BUDGETS = [['light', 40000], ['standard', 80000], ['rich', 160000]];
const OPTIONAL = ['round', 'facets', 'chunk', 'jitter', 'roofPitch'];
function summarize() {
  const s = frame?.contentWindow.pack?.summary();
  if (!s) return;
  const fit = BUDGETS.find(([, n]) => s.scene <= n);
  $('tris').textContent = `scene ${s.scene.toLocaleString('en')} triangles · ${fit ? `within the ${fit[0]} budget (${fit[1] / 1000}k)` : 'over the rich budget (160k)'} · pack ${s.tris.toLocaleString('en')}`;
  $('tris').classList.toggle('over', !fit || fit[0] === 'rich');
  for (const row of document.querySelectorAll('#knobs [data-key]')) row.hidden = OPTIONAL.includes(row.dataset.key) && !s.uses.includes(row.dataset.key);
}

let hint = true;
function say(text, error = false, busy = false) {
  status.className = `glass${error ? ' error' : ''}${busy ? ' busy' : ''}${text ? '' : ' hide'}`;
  if (text) status.textContent = text;
}

/** The toolbar works on the live scene; the sheet is a still. */
function tools() {
  const viewer = frame?.contentWindow.viewer;
  for (const id of ['spin', 'sky', 'walk', 'home']) $(id).disabled = !viewer;
  $('spin').setAttribute('aria-pressed', Boolean(viewer?.spinning));
  $('walk').setAttribute('aria-pressed', Boolean(viewer?.walking));
  $('sky').setAttribute('aria-pressed', Boolean(viewer?.cycling));
  if (viewer && hint && !narrow.matches) {
    hint = false;
    say('Drag to rotate · scroll or pinch to zoom · right-drag to pan');
    setTimeout(() => status.textContent.startsWith('Drag') && say(''), 4500);
  }
}

for (const b of document.querySelectorAll('[data-view]')) b.onclick = () => load({ ...state, view: b.dataset.view, style: edited() ? JSON.stringify(edits) : undefined });
$('spin').onclick = () => {
  const viewer = frame.contentWindow.viewer;
  viewer.spin(!viewer.spinning);
  tools();
};
$('sky').onclick = () => {
  const viewer = frame.contentWindow.viewer;
  viewer.cycle(!viewer.cycling);
  tools();
};
$('walk').onclick = () => {
  const viewer = frame.contentWindow.viewer;
  viewer.walk(!viewer.walking);
  if (viewer.walking) {
    if (narrow.matches) togglePanel(false);
    frame.contentWindow.focus(); // the keys go to the scene's page
    say(`${matchMedia('(pointer: coarse)').matches ? 'Drag the pad to walk' : 'WASD or arrows to walk'} · the same colliders as the files`);
    setTimeout(() => / to walk · /.test(status.textContent) && say(''), 4500);
  }
  tools();
};
$('home').onclick = () => frame.contentWindow.viewer.home();
$('snap').onclick = () => {
  const win = frame.contentWindow;
  const url = win.viewer ? win.viewer.snapshot() : win.document.querySelector('canvas').toDataURL('image/png');
  Object.assign(document.createElement('a'), { href: url, download: `${state.theme}-${state.scene}.png` }).click();
};
$('full').onclick = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
$('full').hidden = !document.fullscreenEnabled;

function fitScene() {
  const { left, bottom, top } = pad();
  frame?.contentWindow.viewer?.setPad(left, bottom, narrow.matches ? top : 0);
}

let lastPreviewSize = '';
function updatePreviewLayout() {
  const toolbarBottom = Math.ceil(toolbar.getBoundingClientRect().bottom);
  document.documentElement.style.setProperty('--toolbar-bottom', `${toolbarBottom}px`);
  const { left, bottom, top } = pad();
  const size = [stage.clientWidth, stage.clientHeight, left, bottom, top, narrow.matches].join();
  if (size === lastPreviewSize) return;
  lastPreviewSize = size;
  if (base && state.view === 'sheet') render();
  else fitScene();
}

function togglePanel(open) {
  if (open === !panel.classList.contains('closed')) return;
  const returnFocus = !open && panel.contains(document.activeElement);
  panel.classList.toggle('closed', !open);
  panel.inert = !open;
  menu.setAttribute('aria-expanded', open);
  menu.title = open ? 'Hide settings' : 'Show settings';
  menu.setAttribute('aria-label', menu.title);
  if (returnFocus) menu.focus();
  if (open && !narrow.matches) $('hide').focus();
  updatePreviewLayout();
}
$('hide').onclick = () => togglePanel(false);
menu.onclick = () => togglePanel(panel.classList.contains('closed'));
const previewObserver = new ResizeObserver(updatePreviewLayout);
for (const el of [stage, toolbar, panel]) previewObserver.observe(el);
narrow.addEventListener('change', updatePreviewLayout);
updatePreviewLayout();
$('reset').onclick = () => load({ theme: state.theme, scene: state.scene, view: state.view });
$('save-style').onclick = () => {
  const bytes = new Blob([`${JSON.stringify(styleFile(), null, 2)}\n`], { type: 'application/json' });
  Object.assign(document.createElement('a'), {
    href: URL.createObjectURL(bytes), download: `${state.scene}-custom.json`,
  }).click();
};
$('share').onclick = async () => {
  await navigator.clipboard.writeText(location.href);
  $('share').textContent = 'Link copied';
  setTimeout(() => ($('share').textContent = 'Copy link'), 1500);
};
$('download').onclick = async () => {
  const button = $('download');
  button.disabled = true;
  const { pack } = frame.contentWindow;
  try {
    const files = [];
    for (const [i, name] of pack.names.entries()) {
      button.textContent = `Exporting ${i + 1} / ${pack.names.length}…`;
      const r = await pack.glb(name);
      // same rule as scripts/export.mjs: never ship a file that lost part of the asset
      if (!r.verified) throw new Error(`${name}: the exported file does not match the asset`);
      files.push({ name: `${name}.glb`, bytes: Uint8Array.from(atob(r.b64), (c) => c.charCodeAt(0)) });
    }
    files.push({ name: 'pack.json', bytes: new TextEncoder().encode(JSON.stringify(pack.meta(), null, 1)) });
    const a = Object.assign(document.createElement('a'), {
      href: URL.createObjectURL(new Blob([zip(files)], { type: 'application/zip' })),
      download: `${state.theme}-${state.scene}.zip`,
    });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
  } catch (err) {
    say(`Export failed: ${err.message}`, true);
  } finally {
    button.textContent = 'Download .glb pack';
    button.disabled = false;
  }
};

load(Object.fromEntries(new URLSearchParams(location.hash.slice(1))));
