"use strict";
// Aba "Biblioteca & Downloads" e a seção de provedores do Editor. Usa os utilitários de app.js.
const GB = (bytes) => (bytes ? `${(bytes / 1073741824).toFixed(2)} GB` : "tamanho ?");
const MB = (bytes) => (bytes && bytes < 104857600 ? `${(bytes / 1048576).toFixed(1)} MB` : GB(bytes));
const TOKEN_NAMES = ["HF_TOKEN", "CIVITAI_API_KEY", "SKETCHFAB_TOKEN"];
let queueTimer = null;

const button = (text, action, props = {}) => {
  const node = el("button", { textContent: text, ...props });
  node.addEventListener("click", guard(action));
  return node;
};

async function download(body) {
  await api("hub/download", { kind: $("h_kind").value, disk: $("h_disk").value, ...body });
  say("Adicionado à fila.");
  await refreshQueue();
}

async function showFiles(item, box) {
  box.replaceChildren(el("span", { textContent: "lendo arquivos…" }));
  const files = await api(`hub/files?provider=${item.provider}&id=${encodeURIComponent(item.id)}&kind=${item.kind}`);
  box.replaceChildren(...(files.length ? files.map((f) => el("div", { className: "row" },
    el("span", { textContent: `${f.name} · ${MB(f.size)}` }),
    button("Baixar", () => download({ provider: item.provider, item_id: item.id, file: f.file, kind: item.kind,
      label: item.provider === "civitai" ? `${item.name} · ${f.name}` : f.name }))))
    : [el("span", { textContent: "Nenhum arquivo compatível com este tipo." })]));
}

async function searchHub() {
  say("buscando…");
  const query = new URLSearchParams({ provider: $("h_provider").value, q: $("h_query").value, kind: $("h_kind").value });
  const found = await api(`hub/search?${query}`);
  const filter = $("h_filter").value.trim().toLowerCase();
  const limit = Number($("h_maxgb").value) * 1073741824;
  const shown = found.results.filter((r) => (!limit || !r.size || r.size <= limit)
    && (!filter || [r.name, ...r.tags].join(" ").toLowerCase().includes(filter)));
  $("h_results").replaceChildren(...shown.map((item) => {
    const box = el("div", {});
    return el("div", { className: "entry" },
      el("strong", { textContent: item.name }),
      el("span", { className: "hint", textContent: `${MB(item.size)} · ${item.tags.join(", ")}` }),
      button("Arquivos…", () => showFiles(item, box)), box);
  }));
  say(`${shown.length} resultado(s)${found.blocked ? `, ${found.blocked} barrado(s) pelas travas (pessoa real, ou menor com conteúdo adulto)` : ""}.`);
}

function applyControls(job) {
  if (!job.targets.length) return [];
  const select = el("select", {}, ...job.targets.map((t) => el("option", { value: t.id, textContent: t.label })));
  return [select, button("Aplicar na Persona / Settings", async () => {
    const done = await api("hub/apply", { job_id: job.id, target: select.value, persona_id: $("persona").value });
    await loadSettings();
    await reloadPersonas();
    say(`Aplicado: ${done.applied} = ${done.value}`);
  })];
}

function queueRow(job) {
  const progress = el("progress", { max: 100, value: job.status === "done" ? 100 : job.percent || 0 });
  const detail = [job.status, job.kind, job.disk, `${MB(job.done_bytes)} / ${MB(job.total_bytes)}`,
    job.status === "running" ? `${job.speed} MB/s · ETA ${job.eta ?? "?"}s` : "", job.error || "", ...job.warnings]
    .filter(Boolean).join(" · ");
  const command = (name) => async () => { await api(`hub/queue/${name}`, { id: job.id }); await refreshQueue(); };
  const actions = [];
  if (job.status === "queued" || job.status === "running") actions.push(button("Cancelar", command("cancel")));
  else {
    if (job.status !== "done") actions.push(button("Retomar", command("resume")));
    actions.push(button("Remover", command("remove")));
  }
  return el("div", { className: "entry" }, el("strong", { textContent: job.label }), progress,
    el("span", { className: "hint", textContent: detail }), el("div", { className: "row" }, ...actions, ...applyControls(job)));
}

let lastQueue = "";
async function refreshQueue() {
  clearTimeout(queueTimer);
  const jobs = await api("hub/queue");
  const snapshot = JSON.stringify(jobs);
  // só redesenha quando muda, para não desfazer a escolha do select
  if (snapshot !== lastQueue) {
    lastQueue = snapshot;
    $("h_queue").replaceChildren(...jobs.map(queueRow));
  }
  if (jobs.some((j) => j.status === "queued" || j.status === "running")) queueTimer = setTimeout(guard(refreshQueue), 1000);
}

async function loadLibrary() {
  const info = await api("hub/paths");
  if (!$("h_kind").options.length) {
    $("h_kind").replaceChildren(...info.kinds.map((k) => el("option", { value: k, textContent: k })));
  }
  $("h_disks").textContent = `SSD: ${info.ssd} · HD: ${info.hd} ${info.hd_mounted ? "" : "(não montado: cai para o SSD)"}\nextra_model_paths.yaml: ${info.yaml}`;
  const packs = await api("hub/packs");
  $("h_packs").replaceChildren(...packs.map((pack) => el("div", { className: "entry" },
    el("strong", { textContent: pack.name }), el("span", { className: "hint", textContent: pack.description }),
    button("Instalar (1 clique)", async () => {
      const result = await api("hub/packs/install", { id: pack.id });
      say(`${result.added} arquivo(s) na fila.`);
      await refreshQueue();
    }))));
  await refreshQueue();
}

// "Baixar" ao lado de cada arquivo ausente do diagnóstico
const KIND_BY_FOLDER = { bbox: "detector", sliders: "lora_slider", style: "lora_style", character: "lora_character", motion: "lora_motion" };

document.addEventListener("diagnostics", (event) => {
  $("diagmissing").replaceChildren(...event.detail.missing_models.map((path) => {
    const parts = path.replaceAll("\\", "/").split("/");
    const name = parts.pop();
    return el("div", { className: "row" }, el("span", { textContent: `ausente: ${path}` }), button("Baixar", async () => {
      document.querySelector('nav button[data-tab="tab-library"]').click();
      await loadLibrary();
      $("h_kind").value = KIND_BY_FOLDER[parts[0]] || "lora_style";
      $("h_provider").value = "huggingface";
      $("h_query").value = name.replace(/\.[^.]+$/, "");
      $("h_urlname").value = name;
      await searchHub();
    }));
  }));
});

async function loadProviders() {
  const config = await api("hub/config");
  const inputs = TOKEN_NAMES.map((name) => {
    const state = config.tokens[name];
    const input = el("input", { type: "password", autocomplete: "off",
      placeholder: state.set ? `definido (${state.source}); vazio mantém` : "não definido" });
    input.dataset.token = name;
    const clear = button("Apagar", async () => { await api("hub/config", { tokens: { [name]: "" } }); await loadProviders(); });
    return el("div", { className: "row" }, el("label", { className: "setting" }, el("span", { textContent: name }), input), clear);
  });
  $("tokens").replaceChildren(...inputs);
  $("qparams").value = JSON.stringify(config.extra_query_params, null, 2);
}

$("h_save").addEventListener("click", guard(async () => {
  const tokens = Object.fromEntries([...document.querySelectorAll("[data-token]")]
    .filter((i) => i.value).map((i) => [i.dataset.token, i.value]));
  await api("hub/config", { tokens, extra_query_params: JSON.parse($("qparams").value || "{}") });
  await loadProviders();
  await loadSettings();
  say("Provedores salvos.");
}));
$("h_search").addEventListener("click", guard(searchHub));
$("h_query").addEventListener("keydown", (event) => { if (event.key === "Enter") guard(searchHub)(); });
$("h_urlgo").addEventListener("click", guard(() => download({
  provider: "url", item_id: $("h_url").value.trim(), filename: $("h_urlname").value.trim(), sha256: $("h_sha").value.trim(),
})));
document.querySelector('nav button[data-tab="tab-library"]').addEventListener("click", guard(loadLibrary));
window.addEventListener("load", guard(loadProviders));
