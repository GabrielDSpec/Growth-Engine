import { hash } from '../../primitives/timing';

/** Cenários montados com pacotes do Packsmith; os ids são os mesmos de `core/video_factory/stage_contract.py`. */
export type PackAsset = { name: string; footprint: [number, number]; variants: number; light: unknown };
export interface PackMeta {
  assets: PackAsset[];
}

export interface Placed {
  file: string;
  x: number;
  y: number;
  z: number;
  /** Giro em torno de Y; em 0 a frente da peça olha para a câmera. */
  rot: number;
  /** Alarga peças contínuas (teto) até a parede. */
  sx: number;
}

/** Estilo do Packsmith que veste cada estilo 3D (mesma tabela de `packsmith_bridge.pack_style_for`). */
export const packStyleFor = (id: string): string =>
  ['ps1', 'ps2', 'stylized_3d', 'low_poly', 'claymation'].includes(id) ? id : ({ minecraft: 'ps1', roblox: 'low_poly', brick_toy: 'low_poly' } as Record<string, string>)[id] || 'stylized_3d';

const E = Math.PI / 2;
/** Profundidade livre para os atores: nada entra nesta faixa entre as laterais. */
export const ACTING = { back: -1.15, front: 4 };
/** Meia largura do corredor de atuação: as posições `left` e `right` com o corpo do ator. */
export const lane = (vertical: boolean) => (vertical ? 1.15 : 2.35);

/** Montador: conhece as medidas de cada peça e só devolve posições que não invadem o corredor dos atores. */
function builder(meta: PackMeta, W: number, clear: number) {
  const out: Placed[] = [];
  const asset = (file: string) => {
    const found = meta.assets.find((a) => a.name === file) || meta.assets.find((a) => file.startsWith(`${a.name}-`) && /^-\d+$/.test(file.slice(a.name.length)));
    if (!found) throw new Error(`Peça ausente no pacote: ${file}`);
    return found;
  };
  /** Meia largura e meia profundidade da peça já girada. */
  const spread = (file: string, rot: number): [number, number] => {
    const [w, d] = asset(file).footprint;
    const [c, s] = [Math.abs(Math.cos(rot)), Math.abs(Math.sin(rot))];
    return [(w * c + d * s) / 2, (w * s + d * c) / 2];
  };
  const put = (file: string, x: number, z: number, rot = 0, y = 0, sx = 1) => {
    // `-1` é só o apelido da primeira variante.
    out.push({ file: file.replace(/-1$/, ''), x, y, z, rot, sx });
  };
  /** Peça solta no chão: se encostar no corredor dos atores, recua até sair dele. */
  const prop = (file: string, x: number, z: number, rot = 0) => {
    const [hw, hd] = spread(file, rot);
    const intrudes = Math.abs(x) - hw < clear && z + hd > ACTING.back;
    put(file, x, intrudes ? ACTING.back - hd : z, rot);
  };
  return {
    out, put, prop,
    /** Encosta a peça numa parede lateral, de frente para o meio. */
    against: (side: -1 | 1, file: string, z: number, y = 0) => {
      const [hw] = spread(file, E);
      if (y > 0) put(file, side * (W - hw), z, -side * E, y);
      else prop(file, side * (W - hw - 0.02), z, -side * E);
    },
    /** Parede lateral contínua, da câmera para o fundo; a face fica exatamente em W. */
    wall: (side: -1 | 1, files: string[], from: number, to: number) => {
      let z = from;
      for (let i = 0; z > to; i += 1) {
        const file = files[i % files.length];
        const [w, d] = asset(file).footprint;
        put(file, side * (W + d / 2), z - w / 2, -side * E);
        z -= w;
      }
    },
    /** Parede do fundo: o miolo no centro e `fill` repetido até passar das laterais. */
    back: (core: string[], fill: string, z: number) => {
      const wide = (file: string) => asset(file).footprint[0];
      const total = core.reduce((n, file) => n + wide(file), 0);
      let x = -total / 2;
      for (const file of core) {
        put(file, x + wide(file) / 2, z);
        x += wide(file);
      }
      for (let edge = total / 2; edge < W; edge += wide(fill)) for (const side of [-1, 1]) put(fill, side * (edge + wide(fill) / 2), z);
    },
    floor: (pick: (x: number, z: number) => string, from: number, to: number) => {
      const n = Math.ceil(W);
      for (let z = from; z >= to; z -= 1) for (let x = -n; x <= n; x += 1) put(pick(x, z), x, z, Math.floor(hash(x, z) * 4) * E);
    },
  };
}

type Build = ReturnType<typeof builder>;

interface Recipe {
  /** Folga entre a meia largura do palco e a parede. */
  margin: [vertical: number, wide: number];
  build: (b: Build, W: number) => void;
}

export const RECIPES: Record<string, Recipe> = {
  nocturnal_alley: {
    margin: [0.6, 0.7],
    build: (b, W) => {
      b.floor((x, z) => (x === 0 && z === -3 ? 'tile-manhole' : hash(x + 7, z) > 0.8 ? `tile-puddle-${hash(z, x) > 0.5 ? 1 : 2}` : `tile-asphalt-${1 + Math.floor(hash(x, z + 3) * 4)}`), 5, -10);
      for (let z = 5; z >= -10; z -= 1) for (const side of [-1, 1] as const) b.put(`tile-sidewalk-${z % 2 ? 1 : 2}`, side * (W - 0.4), z, -side * E);
      b.wall(-1, ['building-brick-1', 'building-concrete-1', 'building-brick-3'], 3.4, -10);
      b.wall(1, ['building-concrete-2', 'building-brick-2', 'building-brick-1'], 3, -10);
      b.back(['building-brick-3', 'building-concrete-1'], 'building-concrete-2', -10.8);
      b.back(['chain-fence', 'chain-fence'], 'chain-fence', -8.4);
      b.prop('lamp-post', -(W - 0.62), -2.5, E);
      b.against(-1, 'dumpster', -4.6);
      b.prop('trash-bags-1', -(W - 0.65), -3.35, 0.4);
      b.prop('payphone', W - 0.6, -2.7, -0.55);
      b.prop('crates-2', W - 0.65, -4.4, -0.3);
      b.prop('trash-bags-2', W - 0.7, -5.9, -0.8);
      b.against(1, 'utility-box', -7);
      b.put('neon-sign', W - 0.36, -3.9, -0.35, 2.7);
      b.put('fire-escape', -(W - 0.46), -6.3, E, 2.5);
    },
  },
  retro_bedroom: {
    margin: [0.75, 0.75],
    build: (b, W) => {
      b.floor((x, z) => `tile-wood-${1 + Math.floor(hash(x, z) * 3)}`, 4, -3);
      b.out.forEach((tile) => { tile.rot = tile.rot > 2 ? Math.PI : 0; });
      b.back(['wall-door', 'wall', 'wall-window'], 'wall', -3);
      b.wall(-1, ['wall'], 2, -3);
      b.wall(1, ['wall'], 2, -3);
      for (let z = -2; z <= 4; z += 2) for (let x = -2 * Math.ceil(W / 2); x <= W + 1; x += 2) b.put('ceiling', x, z, 0, 2.8);
      b.prop('tv-rack', -0.05, -2.6);
      b.prop('bed', W - 0.72, -1.85);
      b.prop('nightstand', W - 1.68, -2.68);
      b.against(-1, 'desk', -1.9);
      b.prop('chair', -(W - 0.92), -1.85, -E + 0.3);
      b.against(-1, 'wardrobe', 0.3);
      b.against(1, 'boxes', 0.5);
      b.put('rug', 0, 0.15);
      b.put('poster-1', 0.02, -2.92, 0, 1.72);
      b.against(-1, 'poster-3', -0.9, 1.3);
      b.against(1, 'poster-2', -1.2, 1.3);
      b.against(-1, 'wall-shelf', -1.9, 1.6);
    },
  },
  dim_corridor: {
    margin: [0.3, -0.4],
    build: (b, W) => {
      b.floor((x, z) => `tile-lino-${hash(x + 3, z) > 0.86 ? 2 : hash(x, z + 5) > 0.86 ? 3 : 1}`, 5, -12);
      b.out.forEach((tile) => { tile.rot = 0; });
      b.wall(-1, ['wall-door-2', 'wall-panel-2', 'wall-door-1', 'wall-panel-3'], 2.2, -12);
      b.wall(1, ['wall-panel-1', 'wall-door-3', 'wall-panel-3', 'wall-door-1'], 3, -12);
      b.back(['end-exit'], 'wall-panel-1', -12);
      for (let z = 0; z >= -12; z -= 2) b.put('ceiling-pipes', 0, z, 0, 2.47, (2 * W) / 4);
      for (const z of [-2.2, -6.2, -10.2]) b.put('ceiling-light', 0, z, 0, 2.36);
      b.against(-1, 'bench', -3.4);
      b.against(-1, 'notice-board', -1.6, 1.35);
      b.against(-1, 'extinguisher', -4.6, 0.9);
      b.against(-1, 'bin', -2.3);
      b.against(1, 'radiator', -1.8);
      b.prop('cart', W - 0.55, -4, -E + 0.35);
      b.against(1, 'vending', -6.4);
    },
  },
};

export const isPackWorld = (world: string) => world in RECIPES;

/** Posição de cada peça para a largura do palco; função pura das medidas do `pack.json`. */
export function layoutPack(world: string, meta: PackMeta, half: number, vertical: boolean, without: string[] = []): { placed: Placed[]; W: number } {
  const recipe = RECIPES[world];
  const W = half + recipe.margin[vertical ? 0 : 1];
  const b = builder(meta, W, lane(vertical));
  recipe.build(b, W);
  return { placed: b.out.filter((p) => !without.includes(p.file)), W };
}

/** Todo arquivo que alguma largura de palco usa: a lista de carregamento não pode depender do quadro. */
export const packFiles = (world: string, meta: PackMeta): string[] =>
  [...new Set([[1.75, true], [3.3, false]].flatMap(([half, vertical]) => layoutPack(world, meta, half as number, vertical as boolean).placed.map((p) => p.file)))].sort();
