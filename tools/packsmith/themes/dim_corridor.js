// Tema: corredor estreito de prédio público, mal iluminado. Portas laterais, tubulação no teto, fluorescentes e placa de saída ao fundo.
import { group, leaf, pipe, slab } from './parts.js';

const H = 2.9;
const D = 0.14;
const F = D / 2;
/** Barra pintada, corrimão e rodapé no trecho [x0, x1] da parede. */
function dado(k, g, x0, x1) {
  const [w, x] = [x1 - x0, (x0 + x1) / 2];
  slab(k, g, w, 1.1, 0.02, 'dado', x, 0, F);
  slab(k, g, w, 0.05, 0.03, 'metalDark', x, 1.1, F);
  slab(k, g, w, 0.13, 0.03, 'rubber', x, 0, F + 0.005);
}

export const ASSETS = [
  { name: 'tile-lino', kind: 'tile', footprint: [1, 1], variants: 3, build(k) {
    const g = group();
    k.slab(g, 'lino');
    for (const [x, z] of [[-0.25, -0.25], [0.25, 0.25]]) slab(k, g, 0.5, 0.004, 0.5, 'linoDark', x, 0, z);
    if (k.variant === 1) slab(k, g, 0.4, 0.007, 0.3, 'stain', k.jit(0.1), 0, k.jit(0.1), { rot: [0, 0.5, 0] });
    if (k.variant === 2) slab(k, g, 0.6, 0.007, 0.02, 'stain', 0, 0, 0.1, { rot: [0, 0.8, 0] });
    return g;
  } },
  { name: 'wall-panel', kind: 'structure', footprint: [2, 0.2], variants: 3, build(k) {
    const g = group();
    slab(k, g, 2, H, D, 'plaster');
    dado(k, g, -1, 1);
    if (k.variant === 1) {
      slab(k, g, 0.6, 0.34, 0.04, 'metalDark', 0.2, 2.2, F);
      for (let i = 0; i < 4; i++) slab(k, g, 0.54, 0.03, 0.03, 'metal', 0.2, 2.24 + i * 0.075, F + 0.025);
    }
    // reboco caído
    if (k.variant === 2) k.extrude([[-0.4, 0], [-0.1, 0.3], [0.3, 0.22], [0.42, -0.1], [0.05, -0.26], [-0.3, -0.2]], 0.01, 'concreteDark', { at: [-0.1, 1.85, F], parent: g });
    return g;
  } },
  { name: 'wall-door', kind: 'structure', footprint: [2, 0.24], variants: 3, build(k) {
    const g = group();
    slab(k, g, 2, H, D, 'plaster');
    dado(k, g, -1, -0.58);
    dado(k, g, 0.58, 1);
    slab(k, g, 1.12, 2.2, 0.06, 'metalDark', 0, 0, F);
    leaf(k, g, { x: 0, y: 0.01, z: F + 0.035, w: 0.94, h: 2.1, role: 'door', dark: 'doorDark' });
    slab(k, g, 0.34, 0.42, 0.02, k.variant === 1 ? 'glowWindow' : 'glass', 0, 1.5, F + 0.065);
    slab(k, g, 0.02, 0.42, 0.02, 'metalDark', 0, 1.5, F + 0.07);
    slab(k, g, 0.26, 0.14, 0.02, 'paper', 0.77, 1.55, F + 0.01);
    if (k.variant === 1) slab(k, g, 0.9, 0.02, 0.03, 'glowWindow', 0, 0.005, F + 0.06);
    if (k.variant === 2) for (const r of [-0.5, 0.42]) slab(k, g, 1.3, 0.14, 0.03, 'wood', 0, 1.0, F + 0.1, { rot: [0, 0, r] });
    return g;
  } },
  // fundo do corredor: porta corta-fogo dupla e placa de saída
  { name: 'end-exit', kind: 'structure', footprint: [4, 0.5], light: true, build(k) {
    const g = group();
    slab(k, g, 4, H, D, 'plaster');
    dado(k, g, -2, -1.05);
    dado(k, g, 1.05, 2);
    slab(k, g, 2.04, 2.26, 0.06, 'metalDark', 0, 0, F);
    for (const s of [-1, 1]) {
      slab(k, g, 0.93, 2.14, 0.05, 'door', s * 0.48, 0.01, F + 0.035);
      slab(k, g, 0.2, 0.8, 0.02, 'glass', s * 0.36, 1.15, F + 0.065);
      slab(k, g, 0.76, 0.07, 0.07, 'metal', s * 0.48, 0.98, F + 0.09);
      slab(k, g, 0.93, 0.26, 0.02, 'metal', s * 0.48, 0.02, F + 0.06);
    }
    slab(k, g, 0.94, 0.34, 0.12, 'metalDark', 0, 2.36, 0.14);
    slab(k, g, 0.86, 0.26, 0.02, 'glowExit', 0, 2.4, 0.205);
    // a figura correndo, sem letreiro
    slab(k, g, 0.05, 0.12, 0.01, 'paper', 0.02, 2.47, 0.218, { rot: [0, 0, -0.3] });
    slab(k, g, 0.12, 0.03, 0.01, 'paper', -0.03, 2.45, 0.218, { rot: [0, 0, 0.6] });
    k.cyl(0.028, 0.028, 0.01, 'paper', { at: [0.06, 2.61, 0.214], rot: [Math.PI / 2, 0, 0], sides: 6, parent: g });
    slab(k, g, 0.2, 0.03, 0.01, 'paper', 0.27, 2.51, 0.218);
    return g;
  } },
  // teto de 2 m ao longo do corredor (z), com canos e eletrocalha; a base é a face de baixo dos canos
  { name: 'ceiling-pipes', kind: 'structure', footprint: [4, 2], build(k) {
    const g = group();
    slab(k, g, 4, 0.08, 2, 'ceiling', 0, 0.42);
    for (const x of [-1, 0, 1]) slab(k, g, 0.03, 0.02, 2, 'metalDark', x, 0.4);
    slab(k, g, 4, 0.02, 0.03, 'metalDark', 0, 0.4, 0.98);
    pipe(k, g, { r: 0.09, length: 2, at: [-1.62, 0.2, -1], axis: 'z', role: 'pipe', bands: 1 });
    pipe(k, g, { r: 0.055, length: 2, at: [-1.38, 0.24, -1], axis: 'z', role: 'rust', bands: 2 });
    pipe(k, g, { r: 0.07, length: 2, at: [1.6, 0.2, -1], axis: 'z', role: 'pipeRed', bands: 1 });
    slab(k, g, 0.3, 0.08, 2, 'metal', 1.28, 0.24);
    for (const x of [-1.5, 1.45]) slab(k, g, 0.03, 0.2, 0.03, 'metalDark', x, 0.22, 0.5);
    return g;
  } },
  { name: 'ceiling-light', kind: 'prop', footprint: [0.4, 1.4], light: true, build(k) {
    const g = group();
    slab(k, g, 0.34, 0.07, 1.36, 'plastic', 0, 0.06);
    for (const x of [-0.09, 0.09]) slab(k, g, 0.05, 0.05, 1.24, 'glowTube', x, 0.02);
    for (const z of [-0.65, 0.65]) slab(k, g, 0.3, 0.07, 0.05, 'metalDark', 0, 0, z);
    for (const z of [-0.4, 0.4]) slab(k, g, 0.02, 0.16, 0.02, 'metalDark', 0, 0.12, z);
    return g;
  } },
  { name: 'bench', kind: 'prop', footprint: [1.6, 0.5], build(k) {
    const g = group();
    for (const x of [-0.6, 0.6]) {
      slab(k, g, 0.05, 0.42, 0.42, 'metalDark', x);
      slab(k, g, 0.04, 0.5, 0.04, 'metalDark', x, 0.4, -0.2);
    }
    slab(k, g, 1.2, 0.04, 0.06, 'metalDark', 0, 0.39);
    slab(k, g, 1.2, 0.04, 0.03, 'metalDark', 0, 0.7, -0.225);
    for (let i = 0; i < 3; i++) {
      slab(k, g, 0.48, 0.05, 0.42, 'booth', (i - 1) * 0.52, 0.42);
      slab(k, g, 0.48, 0.36, 0.04, 'booth', (i - 1) * 0.52, 0.55, -0.2, { rot: [-0.12, 0, 0] });
    }
    return g;
  } },
  { name: 'extinguisher', kind: 'prop', footprint: [0.3, 0.26], build(k) {
    const g = group();
    k.cyl(0.09, 0.09, 0.44, 'pipeRed', { sides: 8, parent: g });
    k.cone(0.09, 0.08, 'pipeRed', { at: [0, 0.44, 0], parent: g });
    slab(k, g, 0.05, 0.08, 0.12, 'rubber', 0, 0.5, 0.02);
    slab(k, g, 0.03, 0.3, 0.03, 'rubber', 0.1, 0.22, 0.04, { rot: [0, 0, 0.15] });
    slab(k, g, 0.12, 0.14, 0.01, 'paper', 0, 0.18, 0.09);
    return g;
  } },
  { name: 'notice-board', kind: 'prop', footprint: [1.3, 0.08], build(k) {
    const g = group();
    slab(k, g, 1.26, 0.86, 0.03, 'woodDark');
    slab(k, g, 1.16, 0.76, 0.01, 'cardboard', 0, 0.05, 0.018);
    for (const [x, y, w, h, r, role] of [[-0.38, 0.4, 0.24, 0.32, 0.05, 'paper'], [-0.06, 0.34, 0.28, 0.36, -0.08, 'paper'], [0.32, 0.44, 0.3, 0.22, 0.04, 'plastic'], [0.28, 0.12, 0.2, 0.26, -0.1, 'paper'], [-0.34, 0.1, 0.3, 0.2, 0, 'pillow']])
      slab(k, g, w, h, 0.008, role, x, y, 0.028, { rot: [0, 0, r] });
    return g;
  } },
  { name: 'radiator', kind: 'prop', footprint: [1.1, 0.25], build(k) {
    const g = group();
    for (let i = 0; i < 10; i++) slab(k, g, 0.075, 0.6, 0.14, 'plaster', -0.45 + i * 0.1, 0.12);
    for (const y of [0.16, 0.62]) slab(k, g, 1, 0.05, 0.08, 'plaster', 0, y);
    for (const x of [-0.42, 0.42]) slab(k, g, 0.05, 0.14, 0.1, 'metalDark', x);
    return g;
  } },
  // carrinho de limpeza abandonado
  { name: 'cart', kind: 'prop', footprint: [1, 0.6], build(k) {
    const g = group();
    slab(k, g, 0.9, 0.06, 0.5, 'metal', 0, 0.16);
    slab(k, g, 0.9, 0.04, 0.5, 'metal', 0, 0.72);
    for (const x of [-0.42, 0.42]) for (const z of [-0.22, 0.22]) {
      slab(k, g, 0.03, 0.86, 0.03, 'metalDark', x, 0.1, z);
      k.cyl(0.05, 0.05, 0.04, 'rubber', { at: [x - 0.02, 0.05, z], rot: [0, 0, -Math.PI / 2], sides: 8, parent: g });
    }
    k.cyl(0.17, 0.14, 0.32, 'pipeYellow', { at: [-0.2, 0.22, 0], sides: 8, parent: g });
    slab(k, g, 0.36, 0.42, 0.4, 'fabricDark', 0.22, 0.22);
    k.cyl(0.015, 0.015, 1.3, 'wood', { at: [-0.16, 0.3, 0.03], rot: [0.05, 0, 0.12], sides: 5, parent: g });
    for (const x of [0.1, 0.26]) k.cyl(0.04, 0.045, 0.2, x > 0.2 ? 'pipeYellow' : 'booth', { at: [x, 0.76, 0], sides: 6, parent: g });
    return g;
  } },
  { name: 'bin', kind: 'prop', footprint: [0.4, 0.4], build(k) {
    const g = group();
    k.cyl(0.18, 0.14, 0.56, 'metal', { sides: 8, parent: g });
    k.cyl(0.19, 0.19, 0.05, 'metalDark', { at: [0, 0.56, 0], sides: 8, parent: g });
    slab(k, g, 0.2, 0.05, 0.14, 'paper', 0.02, 0.6, 0, { rot: [0.2, 0.5, 0.2] });
    return g;
  } },
  { name: 'vending', kind: 'prop', footprint: [1, 0.8], light: true, build(k) {
    const g = group();
    slab(k, g, 0.96, 1.86, 0.72, 'booth', 0, 0.04);
    slab(k, g, 0.6, 1.2, 0.02, 'glowScreen', -0.12, 0.6, 0.365);
    for (let r = 0; r < 4; r++) {
      slab(k, g, 0.6, 0.03, 0.03, 'metalDark', -0.12, 0.6 + r * 0.3, 0.385);
      for (let i = 0; i < 4; i++) slab(k, g, 0.09, 0.17, 0.03, ['pipeRed', 'pipeYellow', 'fabric', 'dumpster'][(i + r) % 4], -0.34 + i * 0.145, 0.63 + r * 0.3, 0.385);
    }
    slab(k, g, 0.18, 0.5, 0.02, 'metalDark', 0.33, 1.05, 0.365);
    slab(k, g, 0.1, 0.05, 0.01, 'glowRed', 0.33, 1.42, 0.38);
    slab(k, g, 0.56, 0.2, 0.02, 'rubber', -0.12, 0.24, 0.365);
    return g;
  } },
];

export function layout(place) {
  const E = Math.PI / 2;
  for (let x = 0; x < 4; x++) for (let z = 0; z < 10; z++) place('tile-lino', [x, z]);
  place('end-exit', [1.5, -0.58]);
  ['wall-panel-1', 'wall-door-1', 'wall-panel-2', 'wall-door-2', 'wall-panel-3'].forEach((name, i) => place(name, [-0.58, 0.5 + i * 2], E));
  place('ceiling-light', [1.5, 2]);
  place('ceiling-light', [1.5, 6]);
  place('ceiling-pipes', [6.5, 2.5]);
  place('bench', [-0.22, 4.6], E);
  place('extinguisher', [-0.35, 1.2], E);
  place('radiator', [-0.36, 8.6], E);
  place('notice-board', [-0.44, 5.0], E, 1.3);
  place('cart', [3, 4], E);
  place('bin', [-0.25, 6.2], E);
  place('vending', [3, 0.1]);
}
