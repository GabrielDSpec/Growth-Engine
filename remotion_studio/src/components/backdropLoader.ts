import { useLayoutEffect, useState } from 'react';
import { cancelRender, continueRender, delayRender, staticFile } from 'remotion';
import { LinearFilter, NearestFilter, SRGBColorSpace, TextureLoader, type Texture } from 'three';

const done = new Map<string, Texture>();

/** Textura do cenário gerado; `null` enquanto carrega, e o quadro espera por ela. */
export function useBackdrop(path: string | null, nearest: boolean): Texture | null {
  const [, refresh] = useState('');
  const key = path ? `${path}:${nearest ? 'n' : 'l'}` : '';
  const ready = key ? done.get(key) || null : null;
  useLayoutEffect(() => {
    if (!path || ready) return undefined;
    const hold = delayRender(`Imagem do cenário: ${path}`);
    new TextureLoader().loadAsync(staticFile(path)).then((texture) => {
      texture.colorSpace = SRGBColorSpace;
      if (nearest) {
        texture.magFilter = NearestFilter;
        texture.minFilter = NearestFilter;
        texture.generateMipmaps = false;
      } else texture.minFilter = LinearFilter;
      done.set(key, texture);
      refresh(key);
    }, cancelRender);
    return () => continueRender(hold);
  }, [path, key, ready]);
  return ready;
}
