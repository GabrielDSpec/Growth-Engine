import type { SceneItem } from '../../types';

/** Opacidade máxima de um clarão entre lugares: acima disso ele cobre a imagem. */
export const FLASH_MAX = 0.18;

/** Transição de entrada: no mesmo lugar é corte seco, para nada piscar no meio da ação. */
export function transitionFor(kind: string, prev: SceneItem | undefined, scene: SceneItem): string {
  const before = prev?.visual_elements?.stage;
  const now = scene.visual_elements?.stage;
  if (!before || !now) return kind;
  const same = before.world === now.world && before.set_3d?.biome === now.set_3d?.biome && before.set_3d?.place === now.set_3d?.place;
  return now.continuous || same ? 'cut' : kind;
}
