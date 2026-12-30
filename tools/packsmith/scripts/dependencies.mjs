import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = new URL('../', import.meta.url);
const viewer = readFileSync(new URL('view.html', root), 'utf8');
const cdn = /https:\/\/cdn\.jsdelivr\.net\/npm\/([\w-]+)@(\d+\.\d+\.\d+)\/[^"\s]+/g;
const packages = [...new Set([...viewer.matchAll(cdn)].map(([, name, version]) => `${name}@${version}`))];
const cache = `out/deps/${packages.join('+')}`;
const path = fileURLToPath(new URL(cache, root));

export function localViewer() {
  if (existsSync(`${path}/node_modules`)) {
    return viewer.replaceAll(cdn, (url, name, version) =>
      `/${cache}/node_modules/${name}/${url.split(`${name}@${version}/`)[1]}`);
  }
  if (process.env.PACKSMITH_OFFLINE === '1') throw new Error('Offline dependencies missing. Run node scripts/dependencies.mjs while connected.');
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!packages.length) throw new Error('No pinned dependencies found in view.html');
  if (!existsSync(`${path}/node_modules`)) {
    mkdirSync(fileURLToPath(new URL('out/deps/', root)), { recursive: true });
    const staging = mkdtempSync(fileURLToPath(new URL('out/deps/.install-', root)));
    try {
      writeFileSync(`${staging}/package.json`, '{"private":true}');
      const { status, error } = spawnSync('npm', [
        'install', '--ignore-scripts', '--no-audit', '--no-fund', '--no-package-lock', ...packages,
      ], { cwd: staging, stdio: 'inherit', shell: process.platform === 'win32' });
      if (error) throw error;
      if (status !== 0) throw new Error(`npm install failed (exit ${status})`);
      try {
        renameSync(staging, path);
      } catch (err) {
        // Another installer may have published the same versions first.
        if (!['EEXIST', 'ENOTEMPTY', 'EPERM'].includes(err.code) || !existsSync(`${path}/node_modules`)) throw err;
      }
    } finally {
      rmSync(staging, { recursive: true, force: true });
    }
  }
  console.log(`Dependencies ready in ${cache}`);
}
