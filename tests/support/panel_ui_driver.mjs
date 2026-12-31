// Dirige o painel "Estúdio & Fila" num Chromium headless via DevTools Protocol
// (sem dependências). Uso: node panel_ui_driver.mjs <chrome> <url> <perfil_temp>
// Imprime um JSON com rótulos, payload enviado, selos das etapas e erros.
import {spawn} from 'node:child_process';

const [chromePath, baseUrl, userDataDir] = process.argv.slice(2);

const chrome = spawn(chromePath, [
	'--headless', '--disable-gpu', '--no-first-run', '--remote-debugging-port=0',
	`--user-data-dir=${userDataDir}`, 'about:blank',
]);

const wsUrl = await new Promise((resolve, reject) => {
	let log = '';
	const timer = setTimeout(() => reject(new Error(`Chromium não abriu: ${log}`)), 30000);
	chrome.stderr.on('data', (chunk) => {
		log += chunk;
		const found = log.match(/DevTools listening on (ws:\S+)/);
		if (found) {
			clearTimeout(timer);
			resolve(found[1]);
		}
	});
});

const socket = new WebSocket(wsUrl);
await new Promise((resolve, reject) => {
	socket.onopen = resolve;
	socket.onerror = reject;
});

let nextId = 0;
let sessionId;
const pending = new Map();
const errors = [];
let createPayload = null;

const send = (method, params = {}, session = sessionId) =>
	new Promise((resolve, reject) => {
		const id = ++nextId;
		pending.set(id, {resolve, reject});
		socket.send(JSON.stringify({id, method, params, sessionId: session}));
	});

// Terceiros (ícones e fontes) são trocados por stubs: o teste não depende de rede.
const stub = (url) =>
	url.includes('unpkg.com')
		? ['application/javascript', 'window.lucide = {createIcons() {}};']
		: ['text/css', ''];

socket.onmessage = ({data}) => {
	const message = JSON.parse(data);
	if (message.id) {
		const entry = pending.get(message.id);
		pending.delete(message.id);
		if (message.error) entry.reject(new Error(message.error.message));
		else entry.resolve(message.result);
		return;
	}
	const {method, params} = message;
	if (method === 'Runtime.exceptionThrown') {
		const details = params.exceptionDetails;
		errors.push(`page: ${details.exception?.description || details.text}`);
	} else if (method === 'Runtime.consoleAPICalled' && params.type === 'error') {
		errors.push(`console: ${params.args.map((a) => a.value ?? a.description).join(' ')}`);
	} else if (method === 'Log.entryAdded' && params.entry.level === 'error') {
		errors.push(`log: ${params.entry.text} ${params.entry.url || ''}`);
	} else if (method === 'Fetch.requestPaused') {
		const [type, body] = stub(params.request.url);
		send('Fetch.fulfillRequest', {
			requestId: params.requestId,
			responseCode: 200,
			responseHeaders: [
				{name: 'Content-Type', value: type},
				{name: 'Access-Control-Allow-Origin', value: '*'},
			],
			body: Buffer.from(body).toString('base64'),
		}).catch(() => {});
	} else if (method === 'Network.requestWillBeSent' && params.request.url.endsWith('/api/video-factory/jobs/create')) {
		createPayload = JSON.parse(params.request.postData || 'null');
	}
};

const evaluate = async (expression) => {
	const {result, exceptionDetails} = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
	if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
	return result.value;
};

const waitFor = async (expression, what) => {
	for (let attempt = 0; attempt < 150; attempt += 1) {
		if (await evaluate(expression)) return;
		await new Promise((resolve) => setTimeout(resolve, 100));
	}
	throw new Error(`Tempo esgotado esperando: ${what}`);
};

const report = {errors};
try {
	const {targetId} = await send('Target.createTarget', {url: 'about:blank'}, undefined);
	({sessionId} = await send('Target.attachToTarget', {targetId, flatten: true}, undefined));
	await send('Runtime.enable');
	await send('Log.enable');
	await send('Page.enable');
	await send('Network.enable');
	await send('Fetch.enable', {patterns: [{urlPattern: '*unpkg.com*'}, {urlPattern: '*fonts.g*'}]});
	await send('Page.navigate', {url: baseUrl});

	await waitFor(`typeof window.renderFabricaEstudio === 'function' && document.readyState === 'complete'`, 'scripts do painel');
	await evaluate(`document.querySelector('[data-view="fabrica-estudio"]').click()`);
	// Antes de os canais chegarem, o formulário é desenhado com o botão desativado.
	await waitFor(`document.querySelector('.vf-studio-create button[type="submit"]')?.disabled === false`, 'formulário com canal');

	const fill = (name, value, event) =>
		evaluate(`(() => {
			const field = document.querySelector('.vf-studio-create [name="${name}"]');
			field.value = ${JSON.stringify(value)};
			field.dispatchEvent(new Event('${event}', {bubbles: true}));
			return field.value;
		})()`);

	await fill('template_type', 'universal_styles', 'change');
	await waitFor(`!!document.querySelector('.vf-studio-create [name="script_structure"]')`, 'controles de roteiro');
	report.form = await evaluate(`(() => {
		const form = document.querySelector('.vf-studio-create');
		const options = (name) => [...form.querySelector('[name="' + name + '"]').options].map((o) => o.value);
		return {
			text: form.textContent,
			structures: options('script_structure'),
			profiles: options('duration_profile'),
			briefing: form.querySelector('[name="briefing"]').tagName,
		};
	})()`);
	await fill('script_structure', 'retention_8_steps', 'change');
	await fill('duration_profile', 'short_full_8', 'change');
	await fill('tema', 'O telefone que tocava no orelhão', 'input');
	await fill('briefing', '  O orelhão foi desligado em 1998.  ', 'input');
	await evaluate(`document.querySelector('.vf-studio-create button[type="submit"]').click()`);

	await waitFor(`document.querySelectorAll('[data-vf-scene-step]').length >= 8`, 'selos das 8 etapas');
	report.badges = await evaluate(`[...document.querySelectorAll('[data-vf-scene-step]')].map((n) => n.textContent)`);
	report.editorSummary = await evaluate(`document.querySelector('[data-vf-scene-editor]').closest('details')?.querySelector('summary')?.textContent || ''`);

	const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
	const click = (scope, text) =>
		evaluate(`(() => {
			const button = [...document.querySelectorAll(${JSON.stringify(scope)} + ' button')].find((b) => !b.disabled && b.textContent.includes(${JSON.stringify(text)}));
			button?.click();
			return Boolean(button);
		})()`);
	const type = (selector, value) =>
		evaluate(`(() => {
			const field = document.querySelector(${JSON.stringify(selector)});
			field.focus();
			field.value = ${JSON.stringify(value)};
			field.dispatchEvent(new Event('input', {bubbles: true}));
		})()`);
	const read = (selector) => evaluate(`document.querySelector(${JSON.stringify(selector)}).value`);

	// Texto digitado no roteiro pausado sobrevive à atualização automática da fila.
	const narration = '[data-vf-scene-editor] [name="scene_narration"]';
	const running = `[...document.querySelectorAll('#vf-studio-jobs-container article')].find((card) => card.textContent.includes('vid_rodando'))?.textContent.match(/Progresso: ([0-9]+)%/)[1]`;
	await waitFor(`document.querySelector('#vf-studio-jobs-container')?.textContent.includes('vid_rodando')`, 'job em andamento');
	await type(narration, 'Texto ainda não salvo');
	const before = await evaluate(running);
	await waitFor(`${running} !== '${before}'`, 'atualização automática');
	report.draft = await evaluate(`(() => {
		const field = document.querySelector(${JSON.stringify(narration)});
		return {value: field.value, focused: document.activeElement === field};
	})()`);

	// Nome que gera o mesmo id não substitui a ficha existente.
	await click('.vf-studio-create', 'Personagens fixos');
	await waitFor(`!!document.querySelector('.vf-cast-card input[type="text"]')`, 'elenco');
	for (const name of ['Dona Lúcia', 'dona lucia']) {
		await click('.vf-cast-card', 'Novo personagem');
		await type('.vf-cast-card input[type="text"]', name);
		await click('.vf-cast-card', 'Salvar ficha');
		await pause(800);
	}
	report.cast = await evaluate(`[...document.querySelectorAll('.vf-cast-list button')].map((b) => b.textContent)`);
	await click('.vf-cast-card', 'Fechar');

	// Salvamento que falha não apaga o que foi digitado.
	await evaluate(`document.querySelector('[data-view="fabrica-canais"]').click()`);
	await waitFor(`!!document.querySelector('[name="nicho"]')`, 'formulário do canal');
	await pause(1000);
	await evaluate(`(() => {
		const real = window.fetch;
		window.fetch = (url, options) => String(url).endsWith('/update')
			? Promise.resolve(new Response('{"error": "banco ocupado"}', {status: 500, headers: {'Content-Type': 'application/json'}}))
			: real(url, options);
	})()`);
	await type('[name="nicho"]', 'Nicho digitado');
	await click('.vf-view', 'Salvar alterações');
	await pause(800);
	report.nicho = await read('[name="nicho"]');
} catch (error) {
	errors.push(`driver: ${error.message}`);
}
report.payload = createPayload;
console.log(JSON.stringify(report));
socket.close();
chrome.kill();
process.exit(0);
