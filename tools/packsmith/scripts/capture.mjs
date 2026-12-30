// Render a style to PNG:  node scripts/capture.mjs [style] [size] [extra query]
//   e.g.  node scripts/capture.mjs meadow wide 'theme=village&view=scene'
import { writeFileSync } from 'node:fs';
import { OUT, SIZES, openPage, tag } from './chrome.mjs';

const [arg = 'meadow', size = 'wide', extra = ''] = process.argv.slice(2);
if (!/^[a-z0-9_-]+$/.test(arg)) throw new Error(`bad style: ${arg} (lowercase letters, digits, dashes)`);
if (!SIZES[size]) throw new Error(`size must be one of ${Object.keys(SIZES).join(', ')}`);
const out = `${OUT}${[arg, size, tag(extra)].filter(Boolean).join('-')}.png`;

// draft: a broken asset is drawn as far as it goes and named, so the rest can still be looked at
const page = await openPage(`scene=${arg}&${extra}&draft=1`, SIZES[size]);
try {
  writeFileSync(out, await page.screenshot());
  for (const p of JSON.parse(await page.evaluate("document.body.dataset.broken ?? '[]'"))) {
    console.error(`ERROR  ${p}`);
    process.exitCode = 1;
  }
} finally {
  page.close();
}
console.log(out);
