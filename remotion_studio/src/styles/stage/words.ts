import type { CaptionCue, SceneItem } from '../../types';
import type { SceneWord } from '../types';

const split = (text: string) => String(text || '').split(/\s+/).filter(Boolean);

/** Distribui palavras sem tempo próprio pelo tamanho de cada uma. */
function spread(words: string[], from: number, to: number): SceneWord[] {
  const total = words.reduce((n, w) => n + w.length + 1, 0) || 1;
  let at = from;
  return words.map((word) => {
    const start = at;
    at += ((to - from) * (word.length + 1)) / total;
    return { word, start, end: at };
  });
}

/** Palavras faladas na cena, em quadros locais; `lead` é o adiantamento da cena de abertura. */
export function sceneWords(captions: CaptionCue[], scene: SceneItem, lead: number): SceneWord[] {
  const from = scene.start_frame;
  const to = from + scene.duration_frames;
  const spoken = captions
    .flatMap((cue) =>
      cue.words?.length
        ? cue.words.map((w) => ({ word: w.word, start: w.start_frame, end: w.end_frame }))
        : spread(split(cue.text), cue.start_frame, cue.end_frame)
    )
    .filter((w) => w.start >= from && w.start < to)
    .map((w) => ({ word: w.word, start: w.start - from + lead, end: w.end - from + lead }));
  // Sem legenda (capa, teste mudo), a estimativa mantém as ações presas às palavras certas.
  return spoken.length ? spoken : spread(split(scene.narration), lead, scene.duration_frames + lead);
}

export const plainWord = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^\p{L}\p{N}_²³]+/gu, '');

const VOWELS: Record<string, [number, number]> = { a: [1, 0.8], e: [0.65, 1], i: [0.35, 1], o: [0.8, 0.45], u: [0.45, 0.3] };

/** Boca no quadro atual, pela letra falada: abertura e largura de 0 a 1; `null` quando ninguém fala. */
export function mouthAt(words: SceneWord[], frame: number): { open: number; wide: number } | null {
  const now = words.find((w) => frame >= w.start && frame < w.end);
  if (!now) return null;
  const letters = plainWord(now.word) || 'a';
  const at = ((frame - now.start) / Math.max(1, now.end - now.start)) * letters.length;
  const letter = letters[Math.min(letters.length - 1, Math.floor(at))];
  if (VOWELS[letter]) return { open: VOWELS[letter][0], wide: VOWELS[letter][1] };
  return 'mbp'.includes(letter) ? { open: 0, wide: 0.7 } : { open: 0.28, wide: 0.75 };
}
