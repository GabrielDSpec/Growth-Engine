// Tema: beco urbano à noite. Fachadas com janelas acesas e apagadas, poste enferrujado, caçamba, orelhão e asfalto úmido.
import { group, leaf, pane, pipe, slab } from './parts.js';

const WALL = 6.4;

export const ASSETS = [
  { name: 'tile-asphalt', kind: 'tile', footprint: [1, 1], variants: 4, build(k) {
    const g = group();
    k.slab(g, 'asphalt');
    // remendos e rachaduras: tiras escuras rentes ao chão
    if (k.variant % 2) slab(k, g, 0.4 + k.rand() * 0.3, 0.008, 0.3 + k.rand() * 0.3, 'asphaltDark', k.jit(0.2), 0, k.jit(0.2));
    for (let i = 0; i < k.variant; i++) slab(k, g, 0.5, 0.01, 0.014, 'asphaltDark', k.jit(0.2), 0, k.jit(0.3), { rot: [0, k.rand() * 3, 0] });
    return g;
  } },
  { name: 'tile-puddle', kind: 'tile', footprint: [1, 1], variants: 2, build(k) {
    const g = group();
    k.slab(g, 'asphalt');
    const n = 9;
    const edge = Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2;
      const r = 0.3 + k.rand() * 0.16;
      return [Math.cos(a) * r, Math.sin(a) * r * 0.8];
    });
    k.extrude(edge, 0.012, 'puddle', { at: [0, 0.006, 0], rot: [-Math.PI / 2, 0, 0], parent: g });
    return g;
  } },
  { name: 'tile-manhole', kind: 'tile', footprint: [1, 1], build(k) {
    const g = group();
    k.slab(g, 'asphalt');
    k.cyl(0.33, 0.33, 0.012, 'metalDark', { sides: 12, parent: g });
    k.cyl(0.27, 0.27, 0.02, 'rust', { sides: 12, parent: g });
    for (const x of [-0.12, 0, 0.12]) slab(k, g, 0.04, 0.026, 0.3, 'metalDark', x);
    return g;
  } },
  // calçada junto à parede: meio-fio em +z
  { name: 'tile-sidewalk', kind: 'tile', footprint: [1, 1], variants: 2, build(k) {
    const g = group();
    k.slab(g, 'concrete');
    slab(k, g, 1, 0.09, 0.98, 'concrete', 0, 0, -0.01);
    slab(k, g, 1, 0.1, 0.12, 'kerb', 0, 0, 0.44);
    slab(k, g, 0.03, 0.094, 0.86, 'concreteDark', k.variant ? 0.2 : -0.1, 0, -0.05);
    return g;
  } },
  { name: 'building-brick', kind: 'structure', footprint: [4, 1.2], variants: 3, build(k) {
    const g = group();
    slab(k, g, 4, WALL, 0.8, 'brick', 0, 0, -0.1);
    slab(k, g, 4.04, 0.55, 0.86, 'concreteDark', 0, 0, -0.1);
    slab(k, g, 4.1, 0.22, 1, 'trim', 0, WALL, -0.05);
    slab(k, g, 4.04, 0.12, 0.88, 'brickDark', 0, 2.55, -0.1);
    // andar térreo: porta de serviço, porta de enrolar ou vitrine fechada
    const front = ['door', 'shutter', 'door'][k.variant % 3];
    if (front === 'door') {
      slab(k, g, 1.16, 2.24, 0.08, 'trim', -0.9, 0, 0.32);
      leaf(k, g, { x: -0.9, y: 0.06, z: 0.36, w: 0.94, h: 2.05, role: 'dumpster', dark: 'metalDark' });
      slab(k, g, 1.5, 0.08, 0.6, 'metalDark', -0.9, 2.32, 0.5);
      slab(k, g, 0.3, 0.14, 0.14, 'glowLamp', -0.9, 2.16, 0.42);
      pane(k, g, { x: 0.95, y: 1.1, z: 0.32, w: 1.1, h: 1.05, lit: k.variant === 2 });
    } else {
      slab(k, g, 2.7, 2.3, 0.06, 'metalDark', 0, 0, 0.32);
      for (let i = 0; i < 9; i++) slab(k, g, 2.5, 0.2, 0.05, 'metal', 0, 0.06 + i * 0.24, 0.35);
    }
    for (let row = 0; row < 2; row++)
      for (let i = 0; i < 3; i++) pane(k, g, { x: (i - 1) * 1.25, y: 2.95 + row * 1.72, z: 0.32, w: 0.86, h: 1.2, lit: (i * 2 + row + k.variant * 2) % 5 < 2 });
    // aparelho de ar pendurado numa janela
    const side = k.variant % 2 ? 1.25 : -1.25;
    slab(k, g, 0.7, 0.42, 0.4, 'metal', side, 4.18, 0.5);
    slab(k, g, 0.5, 0.28, 0.02, 'metalDark', side, 4.25, 0.71);
    pipe(k, g, { r: 0.06, length: WALL - 0.2, at: [1.86, 0, 0.36], role: 'rust', bands: 3 });
    return g;
  } },
  { name: 'building-concrete', kind: 'structure', footprint: [4, 1.2], variants: 2, build(k) {
    const g = group();
    const h = 7.6;
    slab(k, g, 4, h, 0.8, 'concrete', 0, 0, -0.1);
    slab(k, g, 4.04, 0.4, 0.86, 'concreteDark', 0, 0, -0.1);
    slab(k, g, 4.1, 0.3, 0.96, 'concreteDark', 0, h, -0.05);
    for (const x of [-1.98, 0, 1.98]) slab(k, g, 0.2, h, 0.06, 'concreteDark', x * 0.96, 0, 0.32);
    leaf(k, g, { x: k.variant ? 1 : -1, y: 0.02, z: 0.33, w: 1, h: 2.1, role: 'rust', dark: 'metalDark' });
    slab(k, g, 0.7, 0.5, 0.04, 'metalDark', k.variant ? -1 : 1, 0.7, 0.33);
    for (let i = 0; i < 4; i++) slab(k, g, 0.6, 0.05, 0.04, 'metal', k.variant ? -1 : 1, 0.76 + i * 0.11, 0.36);
    for (let row = 0; row < 3; row++)
      for (const x of [-1, 1]) pane(k, g, { x, y: 2.7 + row * 1.6, z: 0.31, w: 1.2, h: 1.05, lit: (row * 2 + (x > 0) + k.variant) % 4 === 1, frame: 'metalDark' });
    return g;
  } },
  // escada de incêndio, para pendurar na fachada; o chão da peça é o fim do lance solto
  { name: 'fire-escape', kind: 'structure', footprint: [2.6, 0.9], build(k) {
    const g = group();
    for (const y of [0.7, 2.42]) {
      slab(k, g, 2.4, 0.06, 0.8, 'metalDark', 0, y);
      for (const [x, z, w, d] of [[0, 0.38, 2.4, 0.04], [-1.18, 0, 0.04, 0.8], [1.18, 0, 0.04, 0.8]])
        for (const up of [0.42, 0.84]) slab(k, g, w, 0.04, d, 'rust', x, y + up, z);
      for (const x of [-1.18, -0.4, 0.4, 1.18]) slab(k, g, 0.04, 0.88, 0.04, 'rust', x, y, 0.38);
    }
    for (const x of [0.3, 0.72]) slab(k, g, 0.05, 1.9, 0.05, 'rust', x, 0.7, 0, { rot: [0, 0, 0] });
    for (let i = 0; i < 6; i++) slab(k, g, 0.42, 0.04, 0.05, 'rust', 0.51, 0.85 + i * 0.27, 0);
    for (const x of [-0.9, -0.52]) slab(k, g, 0.04, 0.72, 0.04, 'rust', x, 0, 0.1);
    for (let i = 0; i < 2; i++) slab(k, g, 0.4, 0.04, 0.04, 'rust', -0.71, 0.14 + i * 0.3, 0.1);
    return g;
  } },
  { name: 'lamp-post', kind: 'prop', footprint: [0.5, 1.2], light: true, build(k) {
    const g = group();
    const t = k.chunk(0.055);
    k.cyl(0.13, 0.17, 0.3, 'metalDark', { at: [0, 0, -0.45], sides: 8, parent: g });
    k.cyl(t * 0.8, t, 3.5, 'rust', { at: [0, 0.2, -0.45], sides: 6, parent: g });
    slab(k, g, 0.07, 0.07, 0.86, 'rust', 0, 3.66, -0.06);
    slab(k, g, 0.3, 0.12, 0.5, 'metalDark', 0, 3.58, 0.3);
    slab(k, g, 0.22, 0.05, 0.4, 'glowLamp', 0, 3.54, 0.3);
    slab(k, g, 0.3, 0.36, 0.03, 'paper', 0, 1.35, -0.39);
    return g;
  } },
  { name: 'dumpster', kind: 'prop', footprint: [1.8, 1], build(k) {
    const g = group();
    slab(k, g, 1.66, 0.86, 0.8, 'dumpster', 0, 0.14, 0);
    slab(k, g, 1.76, 0.08, 0.9, 'metalDark', 0, 0.96, 0);
    for (const x of [-0.42, 0.42]) slab(k, g, 0.82, 0.05, 0.92, 'metalDark', x, 1.04, 0.02, { rot: [x > 0 ? -0.09 : 0, 0, 0] });
    for (const x of [-0.6, -0.2, 0.2, 0.6]) slab(k, g, 0.07, 0.78, 0.04, 'dumpster', x, 0.16, 0.41);
    slab(k, g, 0.5, 0.22, 0.02, 'rust', -0.45, 0.2, 0.42);
    slab(k, g, 0.3, 0.3, 0.02, 'rust', 0.62, 0.55, 0.42);
    for (const x of [-0.66, 0.66]) for (const z of [-0.28, 0.28]) k.cyl(0.08, 0.08, 0.06, 'rubber', { at: [x - 0.03, 0.08, z], rot: [0, 0, -Math.PI / 2], sides: 8, parent: g });
    return g;
  } },
  // orelhão de cabine aberta
  { name: 'payphone', kind: 'prop', footprint: [0.95, 0.9], light: true, build(k) {
    const g = group();
    for (const x of [-0.42, 0.42]) for (const z of [-0.38, 0.38]) slab(k, g, 0.06, 2.1, 0.06, 'booth', x, 0, z);
    slab(k, g, 0.98, 0.05, 0.9, 'concreteDark');
    slab(k, g, 0.98, 0.26, 0.9, 'booth', 0, 2.08, 0);
    slab(k, g, 0.8, 0.15, 0.02, 'glowNeon', 0, 2.13, 0.455);
    slab(k, g, 0.84, 1.1, 0.03, 'booth', 0, 0.05, -0.38);
    slab(k, g, 0.84, 0.95, 0.02, 'glass', 0, 1.15, -0.38);
    slab(k, g, 0.42, 0.62, 0.2, 'metal', 0.05, 1.05, -0.26);
    slab(k, g, 0.18, 0.2, 0.02, 'metalDark', 0.13, 1.14, -0.15);
    slab(k, g, 0.18, 0.08, 0.02, 'glowScreen', 0.13, 1.5, -0.15);
    slab(k, g, 0.08, 0.34, 0.08, 'rubber', -0.1, 1.24, -0.12);
    slab(k, g, 0.6, 0.04, 0.32, 'metalDark', 0, 0.98, -0.2);
    slab(k, g, 0.03, 0.4, 0.03, 'rubber', -0.1, 0.88, -0.08, { rot: [0.2, 0, 0.3] });
    return g;
  } },
  { name: 'trash-bags', kind: 'prop', footprint: [1.1, 0.9], variants: 2, build(k) {
    const g = group();
    const spots = k.variant ? [[-0.26, 0.05, 0.3], [0.24, -0.06, 0.34], [0.02, 0.24, 0.22]] : [[-0.22, -0.05, 0.33], [0.28, 0.08, 0.27]];
    for (const [x, z, r] of spots) {
      k.blob(r, 'trash', { at: [x, r * 0.78, z], scale: [1, 0.86, 1], lumpy: 0.22, parent: g });
      k.cone(0.07, 0.14, 'trash', { at: [x, r * 1.36, z], parent: g });
    }
    slab(k, g, 0.34, 0.26, 0.3, 'cardboard', 0.32, 0, -0.26, { rot: [0, 0.4, 0] });
    return g;
  } },
  { name: 'crates', kind: 'prop', footprint: [1, 0.8], variants: 2, build(k) {
    const g = group();
    const crate = (x, y, z, s, turn) => {
      const c = group();
      c.position.set(x, y, z);
      c.rotation.y = turn;
      g.add(c);
      slab(k, c, s, s, s, 'wood');
      for (const d of [-1, 1]) slab(k, c, s + 0.02, 0.07, s + 0.02, 'woodDark', 0, d > 0 ? s - 0.08 : 0.01);
      slab(k, c, 0.07, s, s + 0.02, 'woodDark', 0);
    };
    crate(-0.2, 0, 0, 0.52, 0.1);
    crate(0.3, 0, 0.02, 0.4, -0.2);
    if (k.variant) crate(-0.14, 0.52, 0, 0.36, 0.5);
    return g;
  } },
  { name: 'chain-fence', kind: 'structure', footprint: [2, 0.2], build(k) {
    const g = group();
    for (const x of [-0.97, 0.97]) k.cyl(0.035, 0.035, 2.3, 'metal', { at: [x, 0, 0], sides: 6, parent: g });
    for (const y of [0.1, 2.2]) slab(k, g, 1.94, 0.04, 0.04, 'metal', 0, y);
    // a trama do alambrado, em diagonais finas
    for (let i = 0; i < 9; i++) for (const d of [-1, 1]) {
      const x = -0.86 + i * 0.215;
      slab(k, g, 0.012, 2.1, 0.012, 'metal', x, 0.12, d * 0.008, { rot: [0, 0, d * 0.06] });
    }
    for (let i = 0; i < 8; i++) slab(k, g, 1.9, 0.012, 0.012, 'metal', 0, 0.34 + i * 0.24);
    return g;
  } },
  // letreiro vertical de néon, para pendurar na fachada
  { name: 'neon-sign', kind: 'prop', footprint: [0.6, 0.3], light: true, build(k) {
    const g = group();
    slab(k, g, 0.56, 1.8, 0.16, 'metalDark', 0, 0, 0);
    for (const [y, h, role] of [[0.12, 0.42, 'glowNeon'], [0.66, 0.42, 'glowRed'], [1.2, 0.42, 'glowNeon']]) {
      slab(k, g, 0.4, h, 0.03, role, 0, y, 0.09);
      slab(k, g, 0.22, h - 0.18, 0.02, 'metalDark', 0, y + 0.09, 0.105);
    }
    return g;
  } },
  { name: 'utility-box', kind: 'prop', footprint: [0.8, 0.4], build(k) {
    const g = group();
    slab(k, g, 0.74, 1.15, 0.34, 'metal', 0, 0.06);
    slab(k, g, 0.8, 0.08, 0.4, 'concreteDark');
    slab(k, g, 0.02, 1.05, 0.02, 'metalDark', 0, 0.1, 0.175);
    slab(k, g, 0.2, 0.2, 0.02, 'glowLamp2', -0.18, 0.72, 0.175);
    pipe(k, g, { r: 0.04, length: 1.2, at: [0.24, 1.2, -0.06], role: 'rust', bands: 1 });
    return g;
  } },
];

export function layout(place) {
  for (let x = 0; x < 10; x++) for (let z = 0; z < 10; z++) {
    const n = (x * 7 + z * 3) % 11;
    if (z === 1) place('tile-sidewalk', [x, z]);
    else if (x === 1) place('tile-sidewalk', [x, z], Math.PI / 2);
    else place(n === 4 ? 'tile-puddle' : n === 8 && x > 3 ? 'tile-manhole' : `tile-asphalt-${(n % 4) + 1}`, [x, z]);
  }
  place('building-brick-1', [3.5, 0]);
  place('building-concrete-1', [7.5, 0]);
  place('building-brick-2', [0, 3.5], Math.PI / 2);
  place('building-concrete-2', [0, 7.5], Math.PI / 2);
  place('lamp-post', [5.4, 1.4]);
  place('dumpster', [3.2, 2.2]);
  place('trash-bags', [4.7, 2.2]);
  place('payphone', [7, 1.6]);
  place('crates', [8.6, 1.6]);
  place('utility-box', [1.2, 3], Math.PI / 2);
  place('trash-bags-2', [1.5, 5.3], Math.PI / 2);
  place('chain-fence', [3, 8.6]);
  place('chain-fence', [5, 8.6]);
  place('neon-sign', [5.6, 5]);
  place('fire-escape', [7.4, 5.6]);
}
