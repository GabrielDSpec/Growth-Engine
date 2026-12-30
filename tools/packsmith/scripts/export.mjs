// Export assets as binary glTF: node scripts/export.mjs <style> [theme=village] [--parts] [--asset <file> ...]
//   → out/pack/<theme>-<style>/<asset>.glb and pack.json (sizes, layout), each re-imported in the page to check it survived export.
// --parts: every part stays a mesh of its own, named, for moving them one by one; the default joins
// the still ones per material, about a third of the meshes to draw.
import { chmodSync, mkdirSync, mkdtempSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { parseArgs } from 'node:util';
import { OUT, openPage } from './chrome.mjs';

const { values: { parts = false, asset: requested = [] }, positionals } = parseArgs({
  allowPositionals: true,
  options: { parts: { type: 'boolean' }, asset: { type: 'string', multiple: true } },
});
const [style = 'meadow', theme = 'village'] = positionals;
if (positionals.length > 2 || ![style, theme, ...requested].every((s) => /^[a-z0-9_-]+$/.test(s)))
  throw new Error('usage: export.mjs [style] [theme] [--parts] [--asset <file stem> ...] (lowercase letters, digits, dashes)');
const selective = requested.length > 0;
const root = `${OUT}${selective ? 'selection' : 'pack'}/`;
const dir = `${root}${theme}-${style}`;
mkdirSync(root, { recursive: true });
const staging = mkdtempSync(`${root}.${theme}-${style}-`);
let bytes = 0;
let tris = 0;
try {
  const page = await openPage(`scene=${style}&theme=${theme}&view=none`, [400, 300]);
  try {
    const available = await page.evaluate('pack.names');
    const names = selective ? [...new Set(requested)] : available;
    for (const name of names) if (!available.includes(name)) throw new Error(`no asset file "${name}" in ${theme}`);
    for (const name of names) {
      const r = await page.evaluate(`pack.glb(${JSON.stringify(name)}, { parts: ${parts} })`);
      if (!r.verified) throw new Error(`${name}: re-imported file does not match the asset`);
      const buf = Buffer.from(r.b64, 'base64');
      writeFileSync(`${staging}/${name}.glb`, buf, { flag: 'wx' });
      bytes += buf.length;
      tris += r.tris;
      console.log(`${name}.glb\t${r.tris} tris\t${(buf.length / 1024).toFixed(1)} KB\tre-imported: ok`);
    }
    // Sizes, colliders, variants and the showcase layout.
    if (selective) {
      const selection = { theme, style, files: names.map((name) => `${name}.glb`) };
      writeFileSync(`${staging}/selection.json`, JSON.stringify(selection, null, 1));
    } else {
      const meta = await page.evaluate('pack.meta()');
      writeFileSync(`${staging}/pack.json`, JSON.stringify(meta, null, 1));
    }
  } finally {
    page.close();
  }
  chmodSync(staging, 0o777 & ~process.umask()); // match the old mkdir permissions on the published pack
  publishPack(staging, dir);
} finally {
  rmSync(staging, { recursive: true, force: true });
}
console.log(`${dir}/ · ${tris} tris · ${(bytes / 1024).toFixed(0)} KB`);

function publishPack(staging, dir) {
  // Node cannot rename over a non-empty directory. Keep the old pack for rollback,
  // and serialize the two renames against other exporters for this destination.
  const lock = `${dir}.publish`;
  const backup = `${lock}/previous`;
  try {
    mkdirSync(lock);
  } catch (err) {
    if (err.code !== 'EEXIST') throw err;
    throw new Error(`publication is locked at ${lock}`, { cause: err });
  }
  let keepBackup = false;
  try {
    let hadPack = false;
    try {
      renameSync(dir, backup);
      hadPack = true;
    } catch (err) {
      if (err.code !== 'ENOENT') throw err;
    }
    try {
      renameSync(staging, dir);
    } catch (err) {
      if (hadPack) {
        try {
          renameSync(backup, dir);
        } catch (rollbackError) {
          keepBackup = true;
          throw new AggregateError([err, rollbackError], `publication failed, previous pack saved at ${backup}`);
        }
      }
      throw err;
    }
  } finally {
    if (!keepBackup) rmSync(lock, { recursive: true, force: true });
  }
}
