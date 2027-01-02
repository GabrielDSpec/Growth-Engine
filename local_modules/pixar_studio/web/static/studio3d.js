"use strict";
// Aba "3D Real & Híbrido". Usa os utilitários de app.js.
const touched = new Map(); // morph -> valor mexido na tela
let last3d = null; // nome na galeria do último render

const passUrl = (path) => `api/3d/pass?path=${encodeURIComponent(path)}`;
const options = (values, label = (v) => v) => values.map((v) => el("option", { value: v, textContent: label(v) }));

function renderMorphs(catalog) {
  const saved = persona()?.morph_sliders || {};
  const byName = new Map();
  for (const key of catalog.shape_keys.filter((k) => !k.is_basis)) {
    if (!byName.has(key.name)) byName.set(key.name, { ...key, meshes: [] });
    byName.get(key.name).meshes.push(key.mesh);
  }
  const groups = new Map();
  for (const item of byName.values()) {
    if (!groups.has(item.category)) groups.set(item.category, []);
    groups.get(item.category).push(item);
  }
  $("morphcount").textContent = `${byName.size} morphs em ${catalog.meshes.length} malhas`;
  $("morphs").replaceChildren(...[...groups].sort(([a], [b]) => a.localeCompare(b)).map(([category, items]) => {
    const rows = items.map((item) => {
      const value = saved[item.name] ?? item.value;
      const output = el("output", { textContent: value });
      const input = el("input", { type: "range", min: item.slider_min, max: item.slider_max, step: 0.01, value });
      input.addEventListener("input", () => { output.textContent = input.value; touched.set(item.name, Number(input.value)); });
      const row = el("label", { className: "slider", title: item.meshes.join(", ") }, el("span", { textContent: item.name }), input, output);
      row.dataset.morph = item.name.toLowerCase();
      return row;
    });
    return el("details", { open: groups.size < 8 }, el("summary", { textContent: `${category} (${items.length})` }), ...rows);
  }));
  filterMorphs();
}

function filterMorphs() {
  const query = $("morphsearch").value.toLowerCase();
  for (const group of $("morphs").children) {
    let visible = 0;
    for (const row of group.querySelectorAll("[data-morph]")) {
      row.hidden = !row.dataset.morph.includes(query);
      if (!row.hidden) visible += 1;
    }
    group.hidden = !visible;
    if (query && visible) group.open = true;
  }
}

async function loadCatalog(rescan) {
  touched.clear();
  const character = $("character").value;
  if (!character) { $("morphs").replaceChildren(); return; }
  $("morphcount").textContent = "lendo no Blender…";
  renderMorphs(rescan ? await api("3d/scan", { character }) : await api(`3d/catalog?character=${encodeURIComponent(character)}`));
}

function renderRegions3d() {
  $("regions3d").replaceChildren(...(persona()?.region_detailers || []).map((region) => {
    const box = el("input", { type: "checkbox", checked: region.enabled, value: region.id });
    return el("label", { className: "row" }, box, region.label);
  }));
}

async function load3d() {
  const data = await api("3d/options");
  $("character").replaceChildren(...options(data.characters));
  if (data.characters.includes(persona()?.character_model)) $("character").value = persona().character_model;
  $("pose").replaceChildren(el("option", { value: "", textContent: "do arquivo" }),
    ...data.poses.map((p) => el("option", { value: p.id, textContent: p.label || p.id })));
  if (!$("cam_preset").options.length) {
    $("cam_preset").replaceChildren(...options(data.cameras));
    $("cam_preset").value = "full_body_35mm";
    $("cam_aspect").replaceChildren(...options(data.aspects));
    $("denoise").value = data.hybrid.denoise;
    $("denoise_out").textContent = data.hybrid.denoise;
  }
  renderRegions3d();
  await loadCatalog(false);
}

const optional = (id) => ($(id).value === "" ? null : Number($(id).value));

function request3d() {
  const base = request(); // persona, tier, família e prompt da aba Estúdio
  return {
    ...base,
    character: $("character").value,
    morphs: Object.fromEntries(touched),
    pose: $("pose").value,
    camera: { preset: $("cam_preset").value, aspect: $("cam_aspect").value, yaw: optional("cam_yaw"),
      pitch: optional("cam_pitch"), distance: optional("cam_distance") },
    frames: Number($("cam_frames").value || 1),
    denoise: Number($("denoise").value),
    use_normal: $("use_normal").checked,
    regions: [...$("regions3d").querySelectorAll("input:checked")].map((i) => i.value),
  };
}

const basename = (path) => path.split(/[\\/]/).pop();

function galleryMedia(name) {
  const src = `api/file?persona=${encodeURIComponent($("persona").value)}&name=${encodeURIComponent(name)}`;
  return name.endsWith(".mp4") ? el("video", { src, controls: true }) : el("img", { src, alt: name, className: "face-preview" });
}

function showResult(result) {
  last3d = basename(result.files[0]);
  const nodes = [...result.files.map((f) => galleryMedia(basename(f)))];
  if (result.frames) {
    const passes = result.frames[0].passes;
    nodes.push(el("div", { className: "passes" }, ...["depth", "normal", "silhouette_mask"]
      .map((n) => el("img", { src: passUrl(passes[n]), alt: n, title: n }))));
  }
  $("result3d").replaceChildren(...nodes, el("p", { className: "hint", textContent: result.render_dir || "" }));
}

$("character").addEventListener("change", guard(() => loadCatalog(false)));
$("rescan").addEventListener("click", guard(() => loadCatalog(true)));
$("morphsearch").addEventListener("input", filterMorphs);
$("denoise").addEventListener("input", () => { $("denoise_out").textContent = $("denoise").value; });
$("render3d").addEventListener("click", guard(async () => showResult(await runJob("3d/render", request3d()))));
$("hybrid").addEventListener("click", guard(async () => showResult(await runJob("3d/hybrid", request3d()))));
$("animate3d").addEventListener("click", guard(async () => {
  if (!last3d) throw new Error("Faça um render antes de animar.");
  const result = await runJob("animate", { persona_id: $("persona").value, image: last3d, prompt: $("motion3d").value,
    duration: 5, audio: $("audio3d").checked });
  $("result3d").replaceChildren(...result.files.map((f) => galleryMedia(basename(f))));
}));
document.addEventListener("persona-loaded", guard(async () => { last3d = null; $("result3d").replaceChildren(); await load3d(); }));
