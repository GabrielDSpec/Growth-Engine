// Static server for the repo root (ES modules do not load from file://).
import { createReadStream, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { localViewer } from './dependencies.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.svg': 'image/svg+xml', '.wasm': 'application/wasm' };

export function serve(port = 4500) {
  const viewer = localViewer();
  const server = createServer((req, res) => {
    const path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    if (path === '/view.html' && viewer) return void res.writeHead(200, { 'content-type': TYPES['.html'] }).end(viewer);
    const file = normalize(join(ROOT, path.endsWith('/') ? `${path}index.html` : path));
    // Never serve anything outside the repo.
    if (!file.startsWith(ROOT) || file.includes(`${sep}.git${sep}`)) return void res.writeHead(403).end();
    try {
      if (!statSync(file).isFile()) throw new Error('not a file');
    } catch {
      return void res.writeHead(404).end();
    }
    res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
    createReadStream(file).pipe(res);
  });
  return new Promise((resolve) => server.listen(port, '127.0.0.1', () => resolve(server)));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT ?? 4500);
  await serve(port);
  console.log(`packsmith studio → http://localhost:${port}/`);
}
