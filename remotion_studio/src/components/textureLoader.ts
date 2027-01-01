import { useLayoutEffect, useState } from 'react';
import { continueRender, delayRender, staticFile } from 'remotion';
import * as THREE from 'three';

/** Texturas e sprites gerados fora do render. Arquivo ausente ou quebrado vira `null`: o desenho por código assume. */

const textures = new Map<string, THREE.Texture | null>();
const images = new Map<string, string | null>();
const loading = new Map<string, Promise<void>>();

function once<T>(id: string, cache: Map<string, T | null>, ref: string, run: () => Promise<T>): Promise<void> {
  let pending = loading.get(id);
  if (!pending) {
    pending = run().then((value) => { cache.set(ref, value); }, () => { cache.set(ref, null); });
    loading.set(id, pending);
  }
  return pending;
}

const loadTexture = (ref: string, pixelated: boolean) => once(`t:${ref}`, textures, ref, async () => {
  const texture = await new THREE.TextureLoader().loadAsync(staticFile(ref));
  texture.colorSpace = THREE.SRGBColorSpace;
  if (pixelated) {
    texture.magFilter = THREE.NearestFilter;
    texture.minFilter = THREE.NearestFilter;
    texture.generateMipmaps = false;
  }
  return texture;
});

/** Para o SVG: a imagem vai embutida, já decodificada quando o quadro é fotografado. */
const loadImage = (ref: string) => once(`i:${ref}`, images, ref, async () => {
  const image = new Image();
  image.src = staticFile(ref);
  await image.decode();
  const canvas = document.createElement('canvas');
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  canvas.getContext('2d')!.drawImage(image, 0, 0);
  const data = canvas.toDataURL('image/png');
  const copy = new Image();
  copy.src = data;
  await copy.decode();
  return data;
});

function useLoaded<T>(refs: (string | undefined)[], cache: Map<string, T | null>, load: (ref: string) => Promise<void>): boolean {
  const wanted = [...new Set(refs.filter((ref): ref is string => Boolean(ref)))].sort();
  const key = wanted.join('|');
  const [, refresh] = useState('');
  const ready = wanted.every((ref) => cache.has(ref));
  useLayoutEffect(() => {
    if (ready) return undefined;
    const hold = delayRender(`Imagens do palco: ${key}`);
    Promise.all(key.split('|').map(load)).then(() => refresh(key));
    return () => continueRender(hold);
  }, [key, ready]);
  return ready;
}

/** `true` quando as texturas já podem ser lidas por `loadedTexture`; o quadro espera por elas. */
export const useTextures = (refs: (string | undefined)[], pixelated: boolean): boolean =>
  useLoaded(refs, textures, (ref) => loadTexture(ref, pixelated));

export const loadedTexture = (ref: string | undefined): THREE.Texture | null => (ref && textures.get(ref)) || null;

/** Imagens do palco 2D: `true` quando já podem ser lidas por `loadedImage`. */
export const useImages = (refs: (string | undefined)[]): boolean => useLoaded(refs, images, loadImage);

export const loadedImage = (ref: string | undefined): string | null => (ref && images.get(ref)) || null;
