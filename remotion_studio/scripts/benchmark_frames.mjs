// Mede ms/quadro de `UniversalStyleVideo`: `node scripts/benchmark_frames.mjs <quadros> <gl> <props.json> [...]`.
// Um bundle só; o relógio começa no primeiro quadro pronto, então abrir o navegador e carregar a cena não contam.
import { bundle } from '@remotion/bundler';
import { renderFrames, selectComposition } from '@remotion/renderer';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

const [frames, gl, ...files] = process.argv.slice(2);
const count = Number(frames);
const out = mkdtempSync(path.join(tmpdir(), 'vf-bench-'));
const serveUrl = await bundle({ entryPoint: path.resolve('src/index.ts'), outDir: path.join(out, 'bundle') });

try {
  for (const file of files) {
    const inputProps = JSON.parse(readFileSync(file, 'utf8'));
    const composition = await selectComposition({ serveUrl, id: 'UniversalStyleVideo', inputProps, chromiumOptions: { gl } });
    let first = 0;
    let last = 0;
    await renderFrames({
      serveUrl, composition, inputProps, concurrency: 1, frameRange: [0, count - 1], imageFormat: 'jpeg',
      outputDir: path.join(out, path.basename(file, '.json')), chromiumOptions: { gl }, logLevel: 'error',
      onStart: () => {},
      onFrameUpdate: () => { last = performance.now(); if (!first) first = last; },
    });
    console.log(JSON.stringify({ file: path.basename(file, '.json'), msPerFrame: (last - first) / (count - 1) }));
  }
} finally {
  rmSync(out, { recursive: true, force: true });
}
