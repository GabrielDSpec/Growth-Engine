import { plainWord } from '../stage/words';
import type { SceneWord } from '../types';
import { clamp01 } from './timing';

const tokens = (text: string) => text.split(/\s+/).map(plainWord).filter((w) => w.length > 2 || /\d/.test(w));

/** Quadro em que o texto (ou a palavra forte dele) é falado na cena; `null` quando a fala não o cita. */
export function spokenAt(words: SceneWord[], text: string): number | null {
  for (const token of tokens(text)) {
    const hit = words.find((w) => {
      const said = plainWord(w.word);
      return said === token || (token.length >= 5 && said.length >= 5 && said.slice(0, 5) === token.slice(0, 5));
    });
    if (hit) return hit.start;
  }
  return null;
}

/**
 * Quadro de entrada de cada item, em ordem: segue a fala quando ela cita o item e, sem citação, divide o tempo por igual.
 * Tudo entra até `until` (fração da cena), para nenhum dado ficar escondido.
 */
export function cueFrames(words: SceneWord[], labels: string[], duration: number, fps: number, from = 0.5, until = 0.62): number[] {
  const first = from * fps;
  const last = Math.max(first + 1, duration * until);
  const gap = Math.min(0.45 * fps, (last - first) / Math.max(1, labels.length));
  let at = first - gap;
  return labels.map((label, i) => {
    const even = first + ((last - first) * i) / Math.max(1, labels.length);
    const latest = last - gap * (labels.length - 1 - i);
    at = Math.min(latest, Math.max(at + gap, spokenAt(words, label) ?? Math.min(even, first + i * 0.9 * fps)));
    return at;
  });
}

/** Destaque de um item enquanto a fala passa por ele: sobe rápido e volta devagar. */
export function spokenPulse(words: SceneWord[], text: string, frame: number, fps: number): number {
  const at = spokenAt(words, text);
  if (at === null || frame < at) return 0;
  const s = (frame - at) / fps;
  return clamp01(s / 0.12) * clamp01(1 - (s - 0.7) / 0.5);
}
