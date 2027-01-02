"use strict";
const $ = (id) => document.getElementById(id);
let personas = [];
let selected = null; // nome do arquivo escolhido na galeria

// Todo texto vindo de bancos, CSVs ou metadados entra por textContent, nunca por innerHTML.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, body) {
  const options = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const response = await fetch(`api/${path}`, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || response.statusText);
  return data;
}

const say = (text) => { $("status").textContent = text; };
const guard = (fn) => async (...args) => { try { await fn(...args); } catch (error) { say(`Erro: ${error.message}`); } };
const persona = () => personas.find((p) => p.id === $("persona").value);

function slider(id, label, min, max, step, value) {
  const output = el("output", { textContent: value });
  const input = el("input", { type: "range", min, max, step, value });
  input.dataset.slider = id;
  input.addEventListener("input", () => { output.textContent = input.value; });
  return el("label", { className: "slider" }, el("span", { textContent: label }), input, output);
}

function renderPersona() {
  const current = persona();
  if (!current) return;
  $("family").value = current.model_family;
  const saved = current.generation || {};
  $("prompt").value = saved.prompt || "";
  $("negative").value = saved.negative || "";
  $("seed").value = saved.seed ?? "";
  $("sliders").replaceChildren(
    ...Object.entries(current.proportion_sliders).map(([id, value]) => slider(id, id, -2, 2, 0.1, value)),
    ...current.custom_lora_sliders.map((s) => slider(s.id, `${s.label} (${s.category})`, s.min, s.max, s.step, s.default)),
  );
  $("regions").replaceChildren(...current.region_detailers.map((region) => {
    const box = el("input", { type: "checkbox", checked: region.enabled, value: region.id });
    return el("label", { className: "row" }, box, region.label);
  }));
}

async function loadBanks() {
  const banks = await api(`banks?tier=${$("tier").value}`);
  const hidden = ["negative", "turnaround", "camera_motion"];
  $("banks").replaceChildren(...Object.entries(banks).filter(([name]) => !hidden.includes(name)).map(([name, items]) => {
    const select = el("select", {}, el("option", { value: "", textContent: `${name}: —` }),
      ...items.map((item) => el("option", { value: item.tags, textContent: item.label })));
    select.dataset.category = name;
    return select;
  }));
  $("camera").replaceChildren(el("option", { value: "", textContent: "livre" }),
    ...(banks.camera_motion || []).map((item) => el("option", { value: item.tags, textContent: item.label })));
}

async function loadGallery() {
  const items = await api(`gallery?persona=${encodeURIComponent($("persona").value)}`);
  $("gallery").replaceChildren(...items.map((item) => {
    const src = `api/file?persona=${encodeURIComponent($("persona").value)}&name=${encodeURIComponent(item.name)}`;
    const media = item.video ? el("video", { src, controls: true }) : el("img", { src, loading: "lazy", alt: item.name });
    const approve = el("button", { textContent: item.approved ? "Aprovada ✓" : "Aprovar" });
    const card = el("div", { className: item.name === selected ? "card selected" : "card", title: `${item.name}\nseed ${item.seed}` }, media, approve);
    approve.addEventListener("click", guard(async (event) => {
      event.stopPropagation();
      await api("gallery/approve", { persona_id: $("persona").value, name: item.name, approved: !item.approved });
      await loadGallery();
    }));
    card.addEventListener("click", () => {
      if (item.video) return;
      selected = item.name;
      document.querySelectorAll(".card").forEach((c) => c.classList.toggle("selected", c === card));
    });
    return card;
  }));
}

function request() {
  return {
    persona_id: $("persona").value,
    model_family: $("family").value,
    preset_tier: $("tier").value,
    sliders: Object.fromEntries([...document.querySelectorAll("[data-slider]")].map((i) => [i.dataset.slider, Number(i.value)])),
    regions: [...$("regions").querySelectorAll("input:checked")].map((i) => i.value),
    selections: [...$("banks").querySelectorAll("select")].filter((s) => s.value)
      .map((s) => ({ category: s.dataset.category, tags: s.value })),
    prompt: $("prompt").value,
    negative: $("negative").value,
    seed: $("seed").value === "" ? null : Number($("seed").value),
    batch: Number($("batch").value),
    refine: $("refine").checked,
  };
}

async function runJob(path, body) {
  let job = await api(path, body);
  while (job.status === "queued" || job.status === "running") {
    say(`${job.kind}: ${job.status} ${job.total ? `${job.done}/${job.total}` : ""}`);
    await new Promise((resolve) => setTimeout(resolve, 1500));
    job = await api(`jobs/${job.id}`);
  }
  if (job.status === "error") throw new Error(job.error);
  say(JSON.stringify(job.result, null, 2));
  await loadGallery();
  return job.result;
}

function motionLoras() {
  return $("loras").value.split("\n").map((line) => line.split(",").map((p) => p.trim())).filter((p) => p[0])
    .map(([high, low, weight]) => ({ high, low: low || high, weight: weight ? Number(weight) : 1 }));
}

$("persona").addEventListener("change", guard(async () => { selected = null; renderPersona(); await loadGallery(); }));
$("tier").addEventListener("change", guard(loadBanks));
$("preview").addEventListener("click", guard(async () => {
  const plan = await api("compose", request());
  say([plan.positive, `\nNegativo: ${plan.negative}`, ...plan.warnings].join("\n"));
}));
$("generate").addEventListener("click", guard(() => runJob("generate", request())));
$("dataset").addEventListener("click", guard(() => runJob("dataset", request())));
$("consistency").addEventListener("click", guard(() => runJob("consistency", { ...request(), face_image: selected })));
$("animate").addEventListener("click", guard(async () => {
  if (!selected) throw new Error("Selecione uma imagem na galeria.");
  await runJob("animate", {
    persona_id: $("persona").value, image: selected, prompt: $("motion").value, camera: $("camera").value,
    duration: Number($("duration").value), motion_loras: motionLoras(), audio: $("audio").checked,
    audio_prompt: $("audioprompt").value,
  });
}));
$("free").addEventListener("click", guard(async () => { await api("free-vram", {}); say("VRAM liberada."); }));
$("diag").addEventListener("click", guard(async () => {
  const report = await api("diagnostics");
  $("diagout").textContent = JSON.stringify(report, null, 2);
  document.dispatchEvent(new CustomEvent("diagnostics", { detail: report }));
}));

let tagTimer;
$("tagq").addEventListener("input", () => {
  clearTimeout(tagTimer);
  tagTimer = setTimeout(guard(async () => {
    const found = await api(`tags?q=${encodeURIComponent($("tagq").value)}&tier=${$("tier").value}`);
    $("tags").replaceChildren(...found.map((t) => {
      const button = el("button", { textContent: `${t.tag} (${t.count})` });
      button.addEventListener("click", () => { $("prompt").value = [$("prompt").value, t.tag].filter(Boolean).join(", "); });
      return button;
    }));
  }), 120);
});

async function reloadPersonas(selectId) {
  const all = await api("personas");
  personas = all.filter((p) => !p.error);
  const wanted = selectId || $("persona").value;
  $("persona").replaceChildren(...personas.map((p) => el("option", { value: p.id, textContent: p.name })));
  if (personas.some((p) => p.id === wanted)) $("persona").value = wanted;
  renderPersona();
  document.dispatchEvent(new Event("persona-loaded"));
}

document.querySelectorAll("nav button").forEach((button) => button.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b === button));
  document.querySelectorAll("main.tab").forEach((tab) => { tab.hidden = tab.id !== button.dataset.tab; });
}));
$("persona").addEventListener("change", () => document.dispatchEvent(new Event("persona-loaded")));

// os outros scripts registram os seus ouvintes antes da primeira carga
window.addEventListener("load", guard(async () => {
  await reloadPersonas();
  await loadBanks();
  await loadGallery();
}));
