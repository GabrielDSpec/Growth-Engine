import type { StylePalette } from '../types';

function channels(hex: string): number[] {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6);
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
}

export function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

export function mix(a: string, b: string, t: number): string {
  const x = channels(a);
  const y = channels(b);
  return `#${x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('')}`;
}

/** Cor de texto legível sobre `bg`: a preferida quando contrasta o bastante, senão quase preto ou branco. */
export function readable(preferred: string, bg: string, min = 4.5): string {
  if (contrast(preferred, bg) >= min) return preferred;
  return contrast('#FFFFFF', bg) > contrast('#141414', bg) ? '#FFFFFF' : '#141414';
}

/** Cor de marca gráfica visível sobre `bg`. */
export function markColor(pal: StylePalette, bg: string): string {
  return [pal.accent, pal.accent2, pal.ink].find((c) => contrast(c, bg) >= 2) || readable(pal.ink, bg);
}
