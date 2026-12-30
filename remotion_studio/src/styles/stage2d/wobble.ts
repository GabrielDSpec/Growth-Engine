import type { Pt } from './pose';

/** Tremor do traço à mão num ponto: um campo suave, então formas que se encostam tremem juntas e não abrem fresta. */
export function shake(x: number, y: number, amp: number, take: number): Pt {
  const s = take * 2.4;
  return [
    x + amp * (0.62 * Math.sin(x * 0.027 + y * 0.041 + s) + 0.38 * Math.sin(y * 0.083 - x * 0.019 + s * 1.7)),
    y + amp * (0.62 * Math.sin(y * 0.029 - x * 0.037 + s * 1.3) + 0.38 * Math.sin(x * 0.079 + y * 0.023 + s * 2.1)),
  ];
}

const COUNT: Record<string, number> = { M: 2, L: 2, H: 1, V: 1, C: 6, Q: 4, T: 2, A: 7, Z: 0 };
/** Retas são quebradas nestes trechos: sem pontos no meio elas não teriam onde tremer. */
const STEP = 130;

/** Redesenha um caminho SVG com o traço tremido, sem filtro de imagem. */
export function wobblePath(d: string, amp: number, take: number): string {
  const tokens = d.match(/[a-zA-Z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?/g) || [];
  const out: string[] = [];
  const put = (x: number, y: number) => shake(x, y, amp, take).map((v) => v.toFixed(1)).join(',');
  let i = 0;
  let cmd = '';
  let [x, y, x0, y0] = [0, 0, 0, 0];
  const line = (tx: number, ty: number) => {
    const n = Math.max(1, Math.min(40, Math.round(Math.hypot(tx - x, ty - y) / STEP)));
    // Uma curva por trecho: o meio treme mais que as pontas e o traço sai arqueado, sem quinas para o render resolver.
    for (let k = 1; k <= n; k += 1) {
      const m = k - 0.5;
      const [mx, my] = [x + ((tx - x) * m) / n, y + ((ty - y) * m) / n];
      const [qx, qy] = shake(mx, my, amp * 1.6, take);
      out.push(`Q${qx.toFixed(1)},${qy.toFixed(1)} ${put(x + ((tx - x) * k) / n, y + ((ty - y) * k) / n)}`);
    }
    [x, y] = [tx, ty];
  };
  while (i < tokens.length) {
    if (/[a-zA-Z]/.test(tokens[i])) cmd = tokens[i++];
    const kind = cmd.toUpperCase();
    const n = COUNT[kind];
    if (n === undefined) return d;
    if (kind === 'Z') {
      line(x0, y0);
      out.push('Z');
      continue;
    }
    const v = tokens.slice(i, i + n).map(Number);
    if (v.length < n || v.some(Number.isNaN)) return d;
    i += n;
    const [rx, ry] = cmd === kind ? [0, 0] : [x, y];
    if (kind === 'M') {
      [x, y] = [v[0] + rx, v[1] + ry];
      [x0, y0] = [x, y];
      out.push(`M${put(x, y)}`);
      cmd = cmd === 'M' ? 'L' : 'l';
    } else if (kind === 'L') line(v[0] + rx, v[1] + ry);
    else if (kind === 'H') line(v[0] + rx, y);
    else if (kind === 'V') line(x, v[0] + ry);
    else if (kind === 'A') {
      [x, y] = [v[5] + rx, v[6] + ry];
      out.push(`A${v.slice(0, 5).join(' ')} ${put(x, y)}`);
    } else {
      const points: string[] = [];
      for (let k = 0; k < n; k += 2) points.push(put(v[k] + rx, v[k + 1] + ry));
      out.push(`${kind}${points.join(' ')}`);
      [x, y] = [v[n - 2] + rx, v[n - 1] + ry];
    }
  }
  return out.join(' ');
}
