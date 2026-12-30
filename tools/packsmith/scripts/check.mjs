// One command for the agent's loop:  node scripts/check.mjs <style> <theme> [light|standard|rich]
//   renders the sheet to out/<style>-wide-theme-<theme>.png and prints, one line per asset, its
//   triangles against its kind's budget at the detail level, the showcase scene's triangles against
//   the scene budget, the rule it breaks and the lint warnings
//   (src/lint.js). Exits 1 on any error, so a broken pack cannot pass for a finished one.
import { writeFileSync } from 'node:fs';
import { OUT, SIZES, openPage, tag } from './chrome.mjs';

const [style = 'meadow', theme = 'village', detail = 'standard'] = process.argv.slice(2);
if (![style, theme, detail].every((s) => /^[a-z0-9_-]+$/.test(s))) throw new Error('style, theme and detail: lowercase letters, digits, dashes');

const sheet = `${OUT}${style}-wide-${tag(`theme=${theme}`)}.png`;
// draft: broken assets are drawn too, marked, so the sheet is never missing or left from an earlier run
const page = await openPage(`scene=${style}&theme=${theme}&draft=1`, SIZES.wide);
let r;
try {
  writeFileSync(sheet, await page.screenshot());
  r = await page.evaluate(`pack.report(${JSON.stringify(detail)})`);
} finally {
  page.close();
}

const pad = Math.max(...r.assets.map((a) => a.name.length));
let errors = 0;
let warnings = r.palette.length + r.overlaps.length;
for (const a of r.assets) {
  if (a.error) {
    errors++;
    console.log(`${a.name.padEnd(pad)}  ERROR  ${a.error}`);
    continue;
  }
  const over = a.tris > a.budget * 1.2 ? `  OVER (budget ~${a.budget})` : '';
  console.log(`${a.name.padEnd(pad)}  ${String(a.tris).padStart(6)} tris  ${a.size.join('×')} m${over}`);
  for (const w of a.warnings) console.log(`${''.padEnd(pad)}  ! ${w}`);
  warnings += a.warnings.length;
}
if (r.layout) {
  errors++;
  console.log(`layout  ERROR  ${r.layout}`);
}
for (const w of [...r.palette, ...r.overlaps]) console.log(`! ${w}`);
const over = r.scene > r.budget * 1.1 ? ` OVER the ${r.detail} budget (~${r.budget})` : ` (${r.detail} budget ~${r.budget})`;
console.log(`\n${r.assets.length} assets · ${r.tris} tris in the pack · showcase scene ${r.scene} tris${over} · ${errors} errors · ${warnings} warnings`);
console.log(`sheet: ${sheet}`);
process.exitCode = errors ? 1 : 0;
