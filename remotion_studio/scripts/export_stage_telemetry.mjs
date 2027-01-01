// Movimento e câmera de cada cena, calculados pelas mesmas funções puras do motor, sem Remotion.
// stdin: {"aspect":"9:16","scenes":[{"stage":{...},"duration":5.2,"words":[["fala",0.4]]}]}  →  stdout: {"scenes":[...]}
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const bundle = require('esbuild').buildSync({
  entryPoints: [join(root, 'scripts', 'telemetry_entry.ts')],
  bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent',
});
const module = { exports: {} };
new Function('module', 'exports', 'require', bundle.outputFiles[0].text)(module, module.exports, require);

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { input += chunk; });
process.stdin.on('end', () => process.stdout.write(JSON.stringify(module.exports.telemetry(JSON.parse(input)))));
