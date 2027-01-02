"use strict";
// Editor de persona e de settings.json. Usa os utilitários de app.js.
let draft = null; // persona em edição
let originalId = null; // null = persona nova
let currentSettings = null;
const changes = new Map(); // "a.b.c" -> valor

const FAMILIES = ["sdxl_tags", "chroma_gguf", "z_image", "flux_dev"];
const blank = () => ({ id: "", name: "", declared_age: null, visual_profile: "", model_family: "sdxl_tags", base_checkpoint: "",
  style_lora: null, character_lora: null, face_reference_image: null, trigger: "", character_model: "", generation: {},
  proportion_sliders: {}, slider_loras: {}, custom_lora_sliders: [], region_detailers: [], morph_sliders: {},
  rig_properties: {}, bone_scales: {} });

const field = (label, node) => el("label", { className: "field" }, el("span", { textContent: label }), node);

// Campo ligado a obj[key]; number vazio vira null.
function bind(obj, key, type = "text", label = key) {
  if (type === "checkbox") {
    const box = el("input", { type, checked: Boolean(obj[key]) });
    box.addEventListener("change", () => { obj[key] = box.checked; });
    return field(label, box);
  }
  const input = type === "area" ? el("textarea", { rows: 3 }) : el("input", { type: type === "number" ? "number" : "text", step: "any" });
  input.value = obj[key] ?? "";
  input.dataset.key = key;
  input.addEventListener("input", () => {
    obj[key] = type !== "number" ? input.value : input.value === "" ? null : Number(input.value);
  });
  return field(label, input);
}

function choose(obj, key, values) {
  const select = el("select", {}, ...values.map((v) => el("option", { value: v, textContent: v || "—" })));
  if (obj[key] && !values.includes(obj[key])) select.append(el("option", { value: obj[key], textContent: obj[key] }));
  select.value = obj[key] || "";
  select.addEventListener("change", () => { obj[key] = select.value; });
  return field(key, select);
}

const removeButton = (action) => {
  const button = el("button", { textContent: "Remover" });
  button.addEventListener("click", () => { action(); renderForm(); });
  return button;
};

function section(title, children, onAdd) {
  const add = el("button", { textContent: `+ ${title}` });
  add.addEventListener("click", () => { onAdd(); renderForm(); });
  return el("details", { open: true }, el("summary", { textContent: title }), ...children, add);
}

function listEditor(title, key, fields, template) {
  const rows = draft[key].map((entry, index) => el("div", { className: "entry" },
    ...fields.map(([name, type]) => bind(entry, name, type)), removeButton(() => draft[key].splice(index, 1))));
  return section(title, rows, () => draft[key].push(structuredClone(template)));
}

// Dicionários nome -> valor. `pairs` mantém nomes vazios ou repetidos até salvar.
function mapEditor(title, key, type) {
  const pairs = draft.pairs[key];
  const rows = pairs.map((pair, index) => el("div", { className: "entry" },
    bind(pair, "name", "text", "nome"), bind(pair, "value", type, "valor"),
    ...(key === "proportion_sliders" ? [bind(pair, "lora", "text", "LoRA (vazio = padrão do settings)")] : []),
    removeButton(() => pairs.splice(index, 1))));
  return section(title, rows, () => pairs.push({ name: "", value: type === "number" ? 0 : "", lora: "" }));
}

const MAPS = ["proportion_sliders", "morph_sliders", "bone_scales", "rig_properties"];

function startDraft(source, id) {
  originalId = id;
  draft = structuredClone({ ...blank(), ...source });
  draft.generation ||= {};
  draft.pairs = Object.fromEntries(MAPS.map((key) => [key, Object.entries(draft[key] || {})
    .map(([name, value]) => ({ name, value, lora: (draft.slider_loras || {})[name] || "" }))]));
  draft.style = { file: "", weight: 1, ...(draft.style_lora || {}) };
  draft.character = { file: "", weight: 1, ...(draft.character_lora || {}) };
  $("p_mode").textContent = id ? `editando ${id}` : "persona nova";
  renderForm();
}

function parseValue(text) {
  if (typeof text !== "string") return text;
  if (text === "true" || text === "false") return text === "true";
  return text !== "" && !Number.isNaN(Number(text)) ? Number(text) : text;
}

function collect() {
  const data = structuredClone(draft);
  const pairs = data.pairs;
  const lora = (value) => (value.file ? value : null);
  data.style_lora = lora(data.style);
  data.character_lora = lora(data.character);
  for (const key of MAPS) {
    const named = pairs[key].filter((p) => p.name.trim());
    if (new Set(named.map((p) => p.name.trim())).size !== named.length) throw new Error(`${key}: nome repetido.`);
    data[key] = Object.fromEntries(named.map((p) => [p.name.trim(), key === "rig_properties" ? parseValue(p.value) : Number(p.value)]));
  }
  data.slider_loras = Object.fromEntries(pairs.proportion_sliders.filter((p) => p.name.trim() && p.lora)
    .map((p) => [p.name.trim(), p.lora]));
  delete data.pairs;
  delete data.style;
  delete data.character;
  return data;
}

function facePicker() {
  const input = bind(draft, "face_reference_image", "text", "face_reference_image");
  const select = el("select", {}, el("option", { value: "", textContent: "escolher da galeria ou de assets/…" }));
  guard(async () => {
    const found = await api(`face-candidates?persona=${encodeURIComponent(originalId || "")}`);
    select.append(...found.map((c) => el("option", { value: c.path, textContent: c.label })));
  })();
  select.addEventListener("change", () => {
    if (!select.value) return;
    draft.face_reference_image = select.value;
    input.querySelector("input").value = select.value;
  });
  return el("div", {}, input, select,
    el("p", { className: "hint", textContent: "Acima de tier_0 só vale imagem gerada pelo estúdio (inclui renders 3D)." }));
}

function renderForm() {
  const gen = draft.generation;
  $("persona_form").replaceChildren(
    bind(draft, "id"), bind(draft, "name"), bind(draft, "declared_age", "number"),
    bind(draft, "visual_profile", "area"), choose(draft, "model_family", FAMILIES), bind(draft, "base_checkpoint"),
    bind(draft, "trigger"), bind(draft, "character_model", "text", "character_model (arquivo em assets/3d/characters)"),
    el("div", { className: "entry" }, bind(draft.style, "file", "text", "style_lora"), bind(draft.style, "weight", "number", "peso")),
    el("div", { className: "entry" }, bind(draft.character, "file", "text", "character_lora"), bind(draft.character, "weight", "number", "peso")),
    facePicker(),
    el("details", { open: true }, el("summary", { textContent: "Geração (vazio = padrão da família)" }),
      bind(gen, "prompt", "area", "prompt positivo livre"), bind(gen, "negative", "area", "negativo livre"),
      el("div", { className: "entry" }, ...["seed", "width", "height", "steps", "cfg"].map((k) => bind(gen, k, "number")))),
    mapEditor("proportion_sliders", "proportion_sliders", "number"),
    listEditor("custom_lora_sliders", "custom_lora_sliders",
      [["id"], ["label"], ["category"], ["lora_file"], ["min", "number"], ["max", "number"], ["step", "number"], ["default", "number"]],
      { id: "", label: "", category: "geral", lora_file: "", min: -2, max: 2, step: 0.1, default: 0 }),
    listEditor("region_detailers", "region_detailers",
      [["id"], ["label"], ["detector_model"], ["denoise", "number"], ["prompt_override", "area"], ["enabled", "checkbox"]],
      { id: "", label: "", detector_model: "bbox/face_yolov8m.pt", denoise: 0.4, prompt_override: "", enabled: true }),
    mapEditor("morph_sliders", "morph_sliders", "number"),
    mapEditor("bone_scales", "bone_scales", "number"),
    mapEditor("rig_properties", "rig_properties", "text"),
  );
}

async function saveDraft() {
  const data = collect();
  const saved = await api("persona/save", { persona: data, original_id: originalId });
  await reloadPersonas(saved.id); // o painel reflete na hora e o editor recarrega
  say(`Persona ${saved.id} salva.`);
}

function flatten(object, prefix = []) {
  return Object.entries(object).flatMap(([key, value]) => (value && typeof value === "object" && !Array.isArray(value)
    ? flatten(value, [...prefix, key]) : [[[...prefix, key], value]]));
}

function renderSettings() {
  const query = $("s_filter").value.toLowerCase();
  $("settings_form").replaceChildren(...flatten(currentSettings)
    .filter(([path]) => path[0] !== "extra_query_params" && path.join(".").toLowerCase().includes(query))
    .map(([path, value]) => {
      const name = path.join(".");
      const list = Array.isArray(value); // listas aparecem separadas por ";"
      const raw = changes.has(name) ? changes.get(name).value : value;
      const shown = list ? raw.join("; ") : raw;
      const input = el("input", { type: typeof value === "boolean" ? "checkbox" : typeof value === "number" ? "number" : "text", step: "any" });
      if (typeof value === "boolean") input.checked = shown; else input.value = shown;
      input.addEventListener("input", () => {
        const next = list ? input.value.split(";").map((v) => v.trim()).filter(Boolean)
          : typeof value === "boolean" ? input.checked : typeof value === "number" ? Number(input.value) : input.value;
        changes.set(name, { path, value: next });
      });
      return el("label", { className: "setting" }, el("span", { textContent: name }), input);
    }));
}

async function loadSettings() {
  currentSettings = await api("settings");
  changes.clear();
  renderSettings();
}

$("p_new").addEventListener("click", () => startDraft(blank(), null));
$("p_dup").addEventListener("click", () => {
  const copy = collect();
  startDraft({ ...copy, id: `${copy.id}_copia`, name: `${copy.name} (cópia)` }, null);
});
$("p_save").addEventListener("click", guard(saveDraft));
$("s_filter").addEventListener("input", renderSettings);
$("s_save").addEventListener("click", guard(async () => {
  const body = {};
  for (const { path, value } of changes.values()) {
    let node = body;
    for (const key of path.slice(0, -1)) node = node[key] ||= {};
    node[path[path.length - 1]] = value;
  }
  await api("settings", body);
  await loadSettings();
  await reloadPersonas();
  say("settings salvos.");
}));
document.addEventListener("persona-loaded", guard(async () => {
  const current = persona();
  startDraft(current || blank(), current ? current.id : null);
  if (!currentSettings) await loadSettings();
}));
