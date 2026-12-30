// Carrega módulos puros do estúdio (sem React nem three) no Node, para os testes em Python.
const fs = require('fs');
const path = require('path');
const ts = require('typescript');

const SRC = path.join(__dirname, '..', 'src');
const cache = new Map();

function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const module = { exports: {} };
  cache.set(file, module);
  const js = ts.transpileModule(fs.readFileSync(file, 'utf8'), { compilerOptions: { module: 'commonjs', target: 'es2020' } }).outputText;
  const local = (id) => {
    if (!id.startsWith('.')) return require(id);
    const base = path.join(path.dirname(file), id);
    return load([`${base}.ts`, `${base}.tsx`, path.join(base, 'index.ts')].find((p) => fs.existsSync(p)));
  };
  new Function('module', 'exports', 'require', js)(module, module.exports, local);
  return module.exports;
}

module.exports = (relative) => load(path.join(SRC, relative));
