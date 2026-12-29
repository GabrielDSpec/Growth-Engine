import React, { useEffect, useMemo, useState } from 'react';
import { continueRender, delayRender } from 'remotion';
import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';

interface GlbModel3DProps {
  src: string;
  position?: [number, number, number];
  rotation?: [number, number, number];
  targetHeight?: number;
  frame?: number;
  fps?: number;
  animationSpeed?: number;
  fallback?: React.ReactNode;
}

const gltfCache = new Map<string, Promise<GLTF>>();

function loadGltfCached(url: string): Promise<GLTF> {
  const existing = gltfCache.get(url);
  if (existing) return existing;
  const loader = new GLTFLoader();
  const promise = new Promise<GLTF>((resolve, reject) => {
    loader.load(url, resolve, undefined, reject);
  });
  gltfCache.set(url, promise);
  return promise;
}

/**
 * Carregador determinístico de modelos 3D reais (.glb/.gltf) no Remotion + Three.js.
 * Normaliza escala automaticamente (altura alvo em unidades do diorama), habilita sombras PBR
 * e avança o AnimationMixer (Mixamo/Blender) sincronizado exatamente ao frame atual.
 */
export const GlbModel3D: React.FC<GlbModel3DProps> = ({
  src,
  position = [0, 0, 0],
  rotation = [0, 0, 0],
  targetHeight = 1.9,
  frame = 0,
  fps = 30,
  animationSpeed = 1.0,
  fallback = null,
}) => {
  const [loadedGltf, setLoadedGltf] = useState<GLTF | null>(null);

  useEffect(() => {
    if (!src) return;
    let cancelled = false;
    const handle = delayRender(`Carregando modelo 3D: ${src}`);
    loadGltfCached(src)
      .then((gltf) => {
        if (!cancelled) {
          setLoadedGltf(gltf);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setLoadedGltf(null);
        }
      })
      .finally(() => {
        continueRender(handle);
      });
    return () => {
      cancelled = true;
    };
  }, [src]);

  const prepared = useMemo(() => {
    if (!loadedGltf) return null;
    const root = loadedGltf.scene.clone(true);
    root.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.isMesh) {
        mesh.castShadow = true;
        mesh.receiveShadow = true;
      }
    });

    const box = new THREE.Box3().setFromObject(root);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const maxDim = Math.max(0.001, size.y || Math.max(size.x, size.z));
    const scale = targetHeight / maxDim;
    root.scale.setScalar(scale);

    // Apoia a base do modelo exatamente em y = 0
    const scaledBox = new THREE.Box3().setFromObject(root);
    root.position.set(
      -center.x * scale,
      -scaledBox.min.y,
      -center.z * scale
    );

    let mixer: THREE.AnimationMixer | null = null;
    let duration = 0;
    if (loadedGltf.animations && loadedGltf.animations.length > 0) {
      mixer = new THREE.AnimationMixer(root);
      const clip = loadedGltf.animations[0];
      const action = mixer.clipAction(clip);
      action.play();
      duration = Math.max(0.01, clip.duration);
    }

    return { root, mixer, duration };
  }, [loadedGltf, targetHeight]);

  if (prepared?.mixer && prepared.duration > 0) {
    const t = ((Math.max(0, frame) / Math.max(1, fps)) * animationSpeed) % prepared.duration;
    prepared.mixer.setTime(t);
  }

  if (!prepared) return <>{fallback}</>;

  return (
    <group position={position} rotation={rotation}>
      <primitive object={prepared.root} />
    </group>
  );
};
