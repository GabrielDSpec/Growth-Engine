/**
 * Folga da manchete para o que é do fundo: peça de parede, luminária ou móvel alto que cruzaria o título sai do plano.
 * A conta vale para o plano inteiro, então a peça só some ou volta num corte, nunca no meio do movimento.
 */
import type { CameraState } from './camera';

export interface ScreenRect {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export interface TitleGuard {
  /** Faixa ocupada pela manchete, em pixels da tela. */
  band: ScreenRect;
  /** Instantes do plano atual e a câmera de cada um. */
  times: number[];
  cams: CameraState[];
}

/** Sobra que ainda passa por baixo do contorno da letra sem atrapalhar a leitura. */
const GRAZE = 6;
/** Arquitetura do lugar: vai até o teto por natureza. */
export const ARCHITECTURE = ['pipe', 'column'];

export function titleBand(title: { x: number; y: number; w: number }, fit: { width: number; height: number }): ScreenRect {
  const half = Math.min(title.w, fit.width + 40) / 2;
  const middle = title.x + title.w / 2;
  return { left: middle - half, right: middle + half, top: title.y - 14, bottom: title.y + fit.height + 16 };
}

/** Instantes amostrados do plano em curso: depois da transição, no meio e no fim. */
export function shotTimes(shots: { start: number; cut?: boolean }[], duration: number, sec: number): number[] {
  const starts = [0, ...shots.map((s) => s.start)].filter((s) => s <= sec + 1e-6);
  const from = Math.max(...starts, 0);
  const to = Math.max(from, Math.min(duration, ...shots.map((s) => s.start).filter((s) => s > sec + 1e-6)) - 0.05);
  const settled = Math.min(to, from + 0.6);
  return [settled, (settled + to) / 2, to];
}

export const coversTitle = (rect: ScreenRect, band: ScreenRect): boolean =>
  Math.min(rect.right, band.right) > Math.max(rect.left, band.left) && Math.min(rect.bottom, band.bottom) - Math.max(rect.top, band.top) > GRAZE;

export function boundsOf(points: [number, number][]): ScreenRect {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  return { left: Math.min(...xs), right: Math.max(...xs), top: Math.min(...ys), bottom: Math.max(...ys) };
}

/** Caixa do palco chapado na tela, com o zoom e a inclinação da câmera (`cameraTransform`). */
export function onScreen2D(cam: CameraState, rect: ScreenRect): ScreenRect {
  const cos = Math.cos(cam.roll);
  const sin = Math.sin(cam.roll);
  const at = (x: number, y: number): [number, number] => {
    const dx = (x - cam.cx) * cam.zoom;
    const dy = (y - cam.cy) * cam.zoom;
    return [cam.vx + dx * cos - dy * sin, cam.vy + dx * sin + dy * cos];
  };
  return boundsOf([at(rect.left, rect.top), at(rect.right, rect.top), at(rect.left, rect.bottom), at(rect.right, rect.bottom)]);
}
