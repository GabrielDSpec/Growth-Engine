import type { Box, StageLayout } from '../types';

/** Gabarito Shorts/Reels/TikTok (x 100–980, y 220–1500 em 1080×1920) e margem de título em 16:9. */
export function getStageLayout(vertical: boolean): StageLayout {
  if (vertical) {
    return {
      W: 1080,
      H: 1920,
      vertical,
      safe: { x: 100, y: 220, w: 880, h: 1280 },
      content: { x: 100, y: 220, w: 880, h: 1020 },
      caption: { x: 100, y: 1290, w: 880, h: 200 },
    };
  }
  return {
    W: 1920,
    H: 1080,
    vertical,
    safe: { x: 96, y: 54, w: 1728, h: 972 },
    content: { x: 96, y: 60, w: 1728, h: 770 },
    caption: { x: 260, y: 868, w: 1400, h: 140 },
  };
}

/** Divide o conteúdo em manchete e palco: empilhados em 9:16, lado a lado em 16:9. */
export function splitContent(layout: StageLayout, titleRatio = 0.3): { title: Box; stage: Box } {
  const { content: c, vertical } = layout;
  if (vertical) {
    const th = Math.round(c.h * titleRatio);
    return { title: { ...c, h: th }, stage: { x: c.x, y: c.y + th + 24, w: c.w, h: c.h - th - 24 } };
  }
  const tw = Math.round(c.w * 0.42);
  return { title: { ...c, w: tw }, stage: { x: c.x + tw + 60, y: c.y, w: c.w - tw - 60, h: c.h } };
}

export const inset = (b: Box, dx: number, dy = dx): Box => ({ x: b.x + dx, y: b.y + dy, w: b.w - 2 * dx, h: b.h - 2 * dy });
export const center = (b: Box) => ({ x: b.x + b.w / 2, y: b.y + b.h / 2 });
