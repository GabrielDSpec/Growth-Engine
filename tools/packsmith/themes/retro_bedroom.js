// Tema: quarto de apartamento à noite, anos 90. TV de tubo no rack, cama, escrivaninha com luminária, janela com persiana e porta.
import { group, leaf, slab } from './parts.js';

const H = 2.8;
const D = 0.12;
const F = D / 2;
/** Rodapé, faixa de madeira e frisos do papel de parede no trecho [x0, x1]. */
function dress(k, g, x0, x1) {
  const [w, x] = [x1 - x0, (x0 + x1) / 2];
  slab(k, g, w, 0.14, 0.03, 'trim', x, 0, F + 0.01);
  slab(k, g, w, 0.06, 0.04, 'trim', x, H - 0.1, F + 0.01);
}

export const ASSETS = [
  { name: 'tile-wood', kind: 'tile', footprint: [1, 1], variants: 3, build(k) {
    const g = group();
    k.slab(g, 'floor');
    for (const [z, x] of [[-0.25, 0.2], [0, -0.3], [0.25, 0.1]]) {
      slab(k, g, 1, 0.004, 0.014, 'floorDark', 0, 0, z);
      slab(k, g, 0.014, 0.004, 0.25, 'floorDark', x + k.variant * 0.13, 0, z + 0.125);
    }
    return g;
  } },
  { name: 'wall', kind: 'structure', footprint: [1, D], build(k) {
    const g = group();
    slab(k, g, 1, H, D, 'wallpaper');
    dress(k, g, -0.5, 0.5);
    return g;
  } },
  { name: 'wall-window', kind: 'structure', footprint: [2, 0.3], light: false, build(k) {
    const g = group();
    const [w, y0, y1] = [1.4, 0.95, 2.3];
    slab(k, g, 2, y0, D, 'wallpaper');
    slab(k, g, 2, H - y1, D, 'wallpaper', 0, y1);
    for (const s of [-1, 1]) slab(k, g, (2 - w) / 2, y1 - y0, D, 'wallpaper', s * (w / 2 + (2 - w) / 4), y0);
    dress(k, g, -1, 1);
    slab(k, g, w, y1 - y0, 0.02, 'glowMoon', 0, y0, -0.04);
    // a cidade lá fora: três prédios escuros contra a noite
    for (const [x, bw, bh] of [[-0.45, 0.4, 0.6], [0, 0.34, 0.85], [0.46, 0.44, 0.5]]) slab(k, g, bw, bh, 0.01, 'glass', x, y0, -0.025);
    for (const [bw, bh, x, y] of [[w + 0.16, 0.08, 0, y1], [w + 0.24, 0.07, 0, y0 - 0.07], [0.08, y1 - y0, -w / 2 - 0.04, y0], [0.08, y1 - y0, w / 2 + 0.04, y0], [0.05, y1 - y0, 0, y0]])
      slab(k, g, bw, bh, 0.08, 'trim', x, y, F);
    // persiana pela metade, lâminas inclinadas
    slab(k, g, w, 0.09, 0.09, 'blind', 0, y1 - 0.1, F + 0.02);
    for (let i = 0; i < 9; i++) slab(k, g, w - 0.04, 0.012, 0.07, 'blind', 0, y1 - 0.16 - i * 0.075, F + 0.02, { rot: [0.5, 0, 0] });
    slab(k, g, 0.012, 0.95, 0.012, 'blind', w / 2 - 0.1, y1 - 1, F + 0.07);
    return g;
  } },
  { name: 'wall-door', kind: 'structure', footprint: [2, 0.2], build(k) {
    const g = group();
    slab(k, g, 2, H, D, 'wallpaper');
    dress(k, g, -1, -0.55);
    dress(k, g, 0.55, 1);
    slab(k, g, 1.06, 2.16, 0.05, 'trim', 0, 0, F);
    leaf(k, g, { x: 0, y: 0.01, z: F + 0.03, w: 0.88, h: 2.06, role: 'wood', dark: 'woodDark' });
    slab(k, g, 0.1, 0.16, 0.02, 'plastic', 0.74, 1.15, F + 0.01);
    return g;
  } },
  // forro de gesso, para apoiar no alto das paredes
  { name: 'ceiling', kind: 'structure', footprint: [2, 2], build(k) {
    const g = group();
    slab(k, g, 2, 0.08, 2, 'ceiling');
    return g;
  } },
  { name: 'tv-rack', kind: 'prop', footprint: [1.5, 0.6], light: true, build(k) {
    const g = group();
    slab(k, g, 1.4, 0.05, 0.5, 'wood', 0, 0.5);
    slab(k, g, 1.4, 0.05, 0.5, 'wood', 0, 0.06);
    for (const x of [-0.68, 0, 0.68]) slab(k, g, 0.05, 0.52, 0.48, 'woodDark', x);
    slab(k, g, 0.56, 0.1, 0.36, 'rubber', 0.33, 0.12, 0.03);
    slab(k, g, 0.12, 0.04, 0.01, 'glowRed', 0.48, 0.15, 0.215);
    for (let i = 0; i < 5; i++) slab(k, g, 0.045, 0.2, 0.14, ['fabric', 'plastic', 'rubber', 'paper', 'fabricDark'][i], -0.56 + i * 0.06, 0.12, 0.08);
    // o tubo: caixa, traseira que afunila, tela funda e botões
    slab(k, g, 0.92, 0.7, 0.34, 'plastic', 0, 0.55, 0.06);
    slab(k, g, 0.66, 0.5, 0.16, 'metalDark', 0, 0.64, -0.17);
    slab(k, g, 0.7, 0.54, 0.03, 'rubber', -0.06, 0.64, 0.22);
    slab(k, g, 0.62, 0.46, 0.03, 'glowScreen', -0.06, 0.68, 0.235);
    for (const y of [1.08, 0.98]) k.cyl(0.03, 0.03, 0.03, 'metalDark', { at: [0.38, y, 0.23], rot: [Math.PI / 2, 0, 0], sides: 6, parent: g });
    for (let i = 0; i < 4; i++) slab(k, g, 0.1, 0.015, 0.01, 'metalDark', 0.38, 0.68 + i * 0.05, 0.235);
    for (const s of [-1, 1]) k.cyl(0.008, 0.008, 0.5, 'metal', { at: [s * 0.03, 1.25, 0], rot: [0, 0, -s * 0.55], sides: 4, parent: g });
    return g;
  } },
  // cabeceira em -z
  { name: 'bed', kind: 'prop', footprint: [1.3, 2.1], build(k) {
    const g = group();
    slab(k, g, 1.2, 0.26, 2, 'woodDark', 0, 0.06);
    slab(k, g, 1.26, 0.95, 0.07, 'wood', 0, 0, -1);
    slab(k, g, 1.26, 0.45, 0.06, 'wood', 0, 0, 1);
    k.box(1.14, 0.2, 1.88, 'paper', { at: [0, 0.32, 0], parent: g });
    k.box(1.2, 0.12, 1.3, 'fabric', { at: [0, 0.45, 0.28], parent: g });
    slab(k, g, 1.21, 0.125, 0.2, 'fabricDark', 0, 0.45, -0.3);
    k.box(0.74, 0.14, 0.36, 'pillow', { at: [0.02, 0.51, -0.7], rot: [0.12, 0.06, 0], parent: g });
    return g;
  } },
  { name: 'desk', kind: 'prop', footprint: [1.3, 0.65], light: true, build(k) {
    const g = group();
    slab(k, g, 1.26, 0.05, 0.6, 'wood', 0, 0.72);
    slab(k, g, 0.4, 0.7, 0.54, 'woodDark', 0.4, 0.02);
    for (let i = 0; i < 3; i++) {
      slab(k, g, 0.35, 0.19, 0.02, 'wood', 0.4, 0.07 + i * 0.22, 0.28);
      slab(k, g, 0.1, 0.02, 0.02, 'metal', 0.4, 0.17 + i * 0.22, 0.3);
    }
    for (const z of [-0.25, 0.25]) slab(k, g, 0.06, 0.72, 0.06, 'woodDark', -0.58, 0, z);
    // luminária articulada
    k.cyl(0.09, 0.1, 0.03, 'dumpster', { at: [-0.42, 0.77, -0.14], sides: 8, parent: g });
    slab(k, g, 0.025, 0.34, 0.025, 'metal', -0.42, 0.79, -0.14, { rot: [0, 0, 0.25] });
    slab(k, g, 0.025, 0.26, 0.025, 'metal', -0.5, 1.11, -0.14, { rot: [0, 0, -1] });
    k.cyl(0.05, 0.11, 0.12, 'dumpster', { at: [-0.27, 1.13, -0.13], sides: 8, parent: g });
    k.cyl(0.085, 0.085, 0.02, 'glowLamp', { at: [-0.27, 1.12, -0.13], sides: 8, parent: g });
    slab(k, g, 0.3, 0.02, 0.22, 'paper', -0.08, 0.77, 0.08, { rot: [0, 0.2, 0] });
    for (let i = 0; i < 4; i++) slab(k, g, 0.05, 0.22 - (i % 2) * 0.03, 0.16, ['brick', 'fabric', 'booth', 'plastic'][i], 0.3 + i * 0.055, 0.77, -0.18);
    return g;
  } },
  // assento voltado para +z
  { name: 'chair', kind: 'prop', footprint: [0.5, 0.5], build(k) {
    const g = group();
    for (const x of [-0.18, 0.18]) for (const z of [-0.18, 0.18]) slab(k, g, 0.04, z < 0 ? 0.92 : 0.44, 0.04, 'woodDark', x, 0, z);
    slab(k, g, 0.44, 0.05, 0.44, 'wood', 0, 0.44);
    for (const y of [0.62, 0.78]) slab(k, g, 0.38, 0.1, 0.03, 'wood', 0, y, -0.18);
    return g;
  } },
  { name: 'wardrobe', kind: 'prop', footprint: [1.2, 0.6], build(k) {
    const g = group();
    slab(k, g, 1.16, 2.05, 0.54, 'woodDark', 0, 0.06);
    slab(k, g, 1.22, 0.07, 0.6, 'wood', 0, 2.1);
    for (const s of [-1, 1]) {
      slab(k, g, 0.54, 1.92, 0.03, 'wood', s * 0.28, 0.1, 0.275);
      slab(k, g, 0.36, 1.66, 0.02, 'woodDark', s * 0.28, 0.22, 0.29);
      slab(k, g, 0.03, 0.18, 0.04, 'metal', s * 0.06, 1, 0.3);
    }
    slab(k, g, 0.6, 0.3, 0.4, 'cardboard', -0.2, 2.17);
    return g;
  } },
  { name: 'nightstand', kind: 'prop', footprint: [0.5, 0.45], build(k) {
    const g = group();
    slab(k, g, 0.46, 0.5, 0.4, 'woodDark');
    slab(k, g, 0.4, 0.18, 0.02, 'wood', 0, 0.27, 0.205);
    slab(k, g, 0.5, 0.04, 0.44, 'wood', 0, 0.5);
    slab(k, g, 0.24, 0.1, 0.12, 'rubber', -0.06, 0.54, 0.04);
    slab(k, g, 0.18, 0.055, 0.01, 'glowRed', -0.06, 0.56, 0.105);
    k.cyl(0.035, 0.03, 0.1, 'glass', { at: [0.15, 0.54, 0.06], sides: 7, parent: g });
    return g;
  } },
  // peças de parede: a base é a borda de baixo
  { name: 'poster', kind: 'prop', footprint: [0.8, 0.06], variants: 3, build(k) {
    const g = group();
    slab(k, g, 0.72, 1, 0.02, 'paper');
    slab(k, g, 0.64, 0.72, 0.01, ['fabricDark', 'brick', 'booth'][k.variant], 0, 0.22, 0.012);
    if (k.variant === 0) k.cyl(0.2, 0.2, 0.01, 'glowLamp2', { at: [0, 0.6, 0.015], rot: [Math.PI / 2, 0, 0], sides: 12, parent: g });
    if (k.variant === 1) k.extrude([[-0.26, 0], [0, 0.46], [0.26, 0]], 0.01, 'rubber', { at: [0, 0.28, 0.022], parent: g });
    if (k.variant === 2) for (let i = 0; i < 4; i++) slab(k, g, 0.5 - i * 0.1, 0.06, 0.01, 'pillow', 0, 0.32 + i * 0.13, 0.02);
    slab(k, g, 0.44, 0.06, 0.01, 'rubber', 0, 0.09, 0.012);
    return g;
  } },
  { name: 'wall-shelf', kind: 'prop', footprint: [1, 0.26], build(k) {
    const g = group();
    slab(k, g, 0.96, 0.04, 0.24, 'wood', 0, 0.08);
    for (const x of [-0.36, 0.36]) slab(k, g, 0.03, 0.09, 0.18, 'metalDark', x, 0, -0.03);
    let x = -0.42;
    for (let i = 0; i < 8; i++) {
      const w = 0.04 + k.rand() * 0.03;
      slab(k, g, w, 0.2 + k.rand() * 0.08, 0.16, ['brick', 'fabric', 'booth', 'paper', 'fabricDark', 'plastic'][i % 6], x + w / 2, 0.12, -0.01);
      x += w + 0.006;
    }
    k.cyl(0.05, 0.04, 0.02, 'brass', { at: [0.28, 0.12, 0], sides: 8, parent: g });
    k.cyl(0.015, 0.02, 0.12, 'brass', { at: [0.28, 0.14, 0], sides: 6, parent: g });
    k.lathe([[0, 0], [0.03, 0], [0.07, 0.12], [0, 0.12]], 'brass', { at: [0.28, 0.25, 0], sides: 8, parent: g });
    return g;
  } },
  { name: 'rug', kind: 'prop', footprint: [2.4, 1.6], collider: false, build(k) {
    const g = group();
    // peças encaixadas, sem camadas: vértices presos em grade fariam camadas rentes brigarem
    const piece = (points, role) => k.extrude(points, 0.03, role, { at: [0, 0.015, 0], rot: [-Math.PI / 2, 0, 0], parent: g });
    const frame = (w, h, w2, h2, role) => {
      for (const s of [-1, 1]) {
        piece([[s * w, -h], [s * w, h], [s * w2, h2], [s * w2, -h2]], role);
        piece([[-w, s * h], [w, s * h], [w2, s * h2], [-w2, s * h2]], role);
      }
    };
    frame(1.18, 0.78, 1.05, 0.65, 'carpet');
    frame(1.05, 0.65, 0.95, 0.55, 'carpetDark');
    piece([[0.5, 0], [0, 0.5], [-0.5, 0], [0, -0.5]], 'carpetDark');
    for (const x of [-1, 1]) for (const y of [-1, 1]) piece([[x * 0.5, 0], [x * 0.95, 0], [x * 0.95, y * 0.55], [0, y * 0.55], [0, y * 0.5]], 'carpet');
    return g;
  } },
  { name: 'boxes', kind: 'prop', footprint: [0.9, 0.7], build(k) {
    const g = group();
    slab(k, g, 0.56, 0.4, 0.46, 'cardboard', -0.12);
    slab(k, g, 0.56, 0.012, 0.08, 'paper', -0.12, 0.4);
    slab(k, g, 0.36, 0.28, 0.32, 'cardboard', -0.1, 0.41, 0, { rot: [0, 0.35, 0] });
    slab(k, g, 0.3, 0.07, 0.26, 'plastic', 0.28, 0, 0.12, { rot: [0, -0.3, 0] });
    slab(k, g, 0.14, 0.04, 0.1, 'rubber', 0.26, 0, 0.32);
    return g;
  } },
];

export function layout(place) {
  const E = Math.PI / 2;
  for (let x = 0; x < 6; x++) for (let z = 0; z < 6; z++) place('tile-wood', [x, z], (x + z) % 2 ? Math.PI : 0);
  place('wall', [0, -0.56]);
  place('wall-window', [1.5, -0.56]);
  place('wall', [3, -0.56]);
  place('wall-door', [4.5, -0.56]);
  for (let z = 0; z < 6; z++) place('wall', [-0.56, z], E);
  place('ceiling', [8, 2]);
  place('tv-rack', [1.5, 0]);
  place('bed', [0.55, 3], E);
  place('nightstand', [-0.2, 4.2], E);
  place('desk', [-0.12, 1.5], E);
  place('chair', [0.6, 1.5], -E);
  place('wardrobe', [3.1, -0.15]);
  place('rug', [3.1, 2.6], E);
  place('boxes', [5, 3.4], -E);
  place('poster-1', [-0.46, 3], E, 1.4);
  place('poster-2', [-0.46, 4.2], E, 1.4);
  place('wall-shelf', [-0.37, 1.5], E, 1.7);
}
