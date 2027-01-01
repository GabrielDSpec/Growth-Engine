import { useLayoutEffect, useState } from 'react';
import { continueRender, delayRender, staticFile } from 'remotion';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

/** Objeto baixado, numa peça só: base em y = 0, centrado e com altura 1. */
export interface PropModel {
  geometry: THREE.BufferGeometry;
}

const done = new Map<string, PropModel | null>();
const loading = new Map<string, Promise<void>>();

/** Junta as malhas do arquivo e grava a cor de cada material nos vértices: o objeto inteiro é um desenho. */
function fuse(scene: THREE.Object3D): PropModel | null {
  const parts: THREE.BufferGeometry[] = [];
  scene.updateMatrixWorld(true);
  scene.traverse((node) => {
    const mesh = node as THREE.Mesh;
    if (!mesh.isMesh) return;
    const from = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(Array.from({ length: from.attributes.position.count * 3 }, (_, i) => from.attributes.position.getComponent(Math.floor(i / 3), i % 3)), 3));
    if (from.attributes.normal) g.setAttribute('normal', new THREE.Float32BufferAttribute(Array.from({ length: from.attributes.normal.count * 3 }, (_, i) => from.attributes.normal.getComponent(Math.floor(i / 3), i % 3)), 3));
    else g.computeVertexNormals();
    const material = (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material) as THREE.MeshStandardMaterial;
    const base = material.color || new THREE.Color('#FFFFFF');
    const own = from.attributes.color;
    const count = from.attributes.position.count;
    const color = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      color[i * 3] = base.r * (own ? own.getX(i) : 1);
      color[i * 3 + 1] = base.g * (own ? own.getY(i) : 1);
      color[i * 3 + 2] = base.b * (own ? own.getZ(i) : 1);
    }
    g.setAttribute('color', new THREE.Float32BufferAttribute(color, 3));
    g.applyMatrix4(mesh.matrixWorld);
    parts.push(g);
  });
  const geometry = parts.length ? mergeGeometries(parts) : null;
  if (!geometry) return null;
  geometry.computeBoundingBox();
  const box = geometry.boundingBox as THREE.Box3;
  const k = 1 / Math.max(1e-3, box.max.y - box.min.y);
  geometry.translate(-(box.min.x + box.max.x) / 2, -box.min.y, -(box.min.z + box.max.z) / 2).scale(k, k, k);
  return { geometry };
}

function load(ref: string): Promise<void> {
  const known = loading.get(ref);
  if (known) return known;
  // Modelo ausente ou quebrado não derruba o vídeo: o desenho por código assume.
  const run = new GLTFLoader().loadAsync(staticFile(ref)).then((gltf) => fuse(gltf.scene), () => null).then((model) => { done.set(ref, model); });
  loading.set(ref, run);
  return run;
}

/** Modelo já carregado por `usePropModels`; quem desenha abaixo dele não precisa carregar de novo. */
export const loadedModel = (ref: string): PropModel | null => done.get(ref) || null;

/** Modelos da cena por arquivo; `null` enquanto carregam, e o quadro espera por eles. */
export function usePropModels(refs: string[]): Map<string, PropModel | null> | null {
  const key = refs.join('|');
  const [, refresh] = useState('');
  const ready = refs.every((ref) => done.has(ref));
  useLayoutEffect(() => {
    if (ready) return undefined;
    const hold = delayRender(`Objetos do palco: ${key}`);
    Promise.all(key.split('|').map(load)).then(() => refresh(key));
    return () => continueRender(hold);
  }, [key, ready]);
  return ready ? done : null;
}
