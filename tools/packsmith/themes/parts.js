// Peças usadas por mais de um tema do palco. Tudo em escala real: um ator adulto mede 1,8 m.
import * as THREE from 'three';

export const group = () => new THREE.Group();
/** Caixa do cenário. Só os volumes médios de um estilo macio ganham canto arredondado: o resto custa 12 triângulos. */
export function slab(k, g, w, h, d, role, x = 0, y = 0, z = 0, o = {}) {
  const soft = k.style.round >= 0.25 && Math.min(w, h, d) >= 0.28 && Math.max(w, h, d) <= 2.1;
  return k.box(w, h, d, role, { at: [x, y, z], sharp: !soft, parent: g, ...o });
}

/** Janela de fachada voltada para +z: moldura, vidro (aceso ou não), travessas e peitoril. */
export function pane(k, g, { x, y, z, w, h, lit, frame = 'trim' }) {
  slab(k, g, w, h, 0.06, frame, x, y, z);
  slab(k, g, w - 0.14, h - 0.14, 0.05, lit ? 'glowWindow' : 'glass', x, y + 0.07, z + 0.02);
  slab(k, g, 0.05, h - 0.14, 0.03, frame, x, y + 0.07, z + 0.05);
  slab(k, g, w - 0.14, 0.05, 0.03, frame, x, y + h * 0.55, z + 0.05);
  slab(k, g, w + 0.14, 0.07, 0.16, frame, x, y - 0.07, z + 0.05);
}

/** Folha de porta com almofadas e maçaneta, voltada para +z. */
export function leaf(k, g, { x, y = 0, z, w, h, role = 'wood', dark = 'woodDark' }) {
  slab(k, g, w, h, 0.05, role, x, y, z);
  for (const [dy, dh] of [[0.12, 0.36], [0.56, 0.34]]) slab(k, g, w * 0.66, h * dh, 0.02, dark, x, y + h * dy, z + 0.03);
  k.cyl(0.035, 0.035, 0.07, 'metal', { at: [x + w * 0.4, y + h * 0.47, z + 0.03], rot: [Math.PI / 2, 0, 0], sides: 6, parent: g });
}

/** Cano reto ao longo de um eixo, com braçadeiras. */
export function pipe(k, g, { r, length, at, axis = 'y', role = 'pipe', bands = 2 }) {
  const rot = axis === 'x' ? [0, 0, -Math.PI / 2] : axis === 'z' ? [Math.PI / 2, 0, 0] : [0, 0, 0];
  k.cyl(r, r, length, role, { at, rot, sides: 6, parent: g });
  for (let i = 0; i < bands; i++) {
    const t = (length * (i + 0.5)) / bands;
    const p = [at[0] + (axis === 'x' ? t : 0), at[1] + (axis === 'y' ? t : 0), at[2] + (axis === 'z' ? t : 0)];
    k.cyl(r * 1.35, r * 1.35, 0.06, 'metalDark', { at: p, rot, sides: 6, parent: g });
  }
}
