import { useLayoutEffect, useState } from 'react';
import { cancelRender, continueRender, delayRender, staticFile } from 'remotion';
import type * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { packFiles, type PackMeta } from '../styles/stage3d/packs/recipes';

export interface LoadedPack {
  name: string;
  meta: PackMeta;
  scenes: Map<string, THREE.Object3D>;
}

const done = new Map<string, LoadedPack>();
const loading = new Map<string, Promise<LoadedPack>>();

function loadPack(world: string, name: string): Promise<LoadedPack> {
  const known = loading.get(name);
  if (known) return known;
  const run = (async () => {
    const answer = await fetch(staticFile(`packs/${name}/pack.json`));
    if (!answer.ok) throw new Error(`Pacote de cenário ausente: ${name}. Gere com: python -m core.video_factory.packsmith_bridge export`);
    const meta = (await answer.json()) as PackMeta;
    const loader = new GLTFLoader();
    const files = packFiles(world, meta);
    const models = await Promise.all(files.map((file) => loader.loadAsync(staticFile(`packs/${name}/${file}.glb`))));
    const pack: LoadedPack = { name, meta, scenes: new Map(files.map((file, i) => [file, models[i].scene])) };
    done.set(name, pack);
    return pack;
  })();
  loading.set(name, run);
  return run;
}

/**
 * Pacote de cenário já carregado, ou nulo enquanto carrega. O quadro fica preso até o canvas existir com o cenário:
 * a espera embutida do ThreeCanvas solta o quadro antes e às vezes entregava a imagem vazia.
 */
export function usePack(world: string, name: string | null): LoadedPack | null {
  const [, refresh] = useState('');
  const pack = name ? done.get(name) || null : null;
  useLayoutEffect(() => {
    if (!name || pack) return undefined;
    const hold = delayRender(`Cenário ${name}`);
    loadPack(world, name).then(() => refresh(name), cancelRender);
    return () => {
      continueRender(hold);
    };
  }, [world, name, pack]);
  return pack;
}
