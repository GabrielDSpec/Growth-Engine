import React, { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useThree } from '@react-three/fiber';
import { continueRender, delayRender } from 'remotion';
import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';
import { pickClip } from './glbClips';
import { applyMorphs, poseHumanoid, readHumanoid, tagNodes, type HumanoidPose, type MorphWeights } from './glbHumanoid';

interface GlbModel3DProps {
  src: string;
  position?: [number, number, number];
  rotation?: [number, number, number];
  targetHeight?: number;
  frame?: number;
  fps?: number;
  animationSpeed?: number;
  /** Clipe de animação por nome ou índice; sem valor, toca o primeiro do arquivo. */
  clip?: string | number;
  /** Pose de corpo inteiro para modelos humanoides; vale quando nenhum clipe foi pedido. */
  pose?: HumanoidPose;
  /** Pesos das formas de rosto no quadro; o que não vier fica em zero, então a boca só abre se alguém pedir. */
  morphs?: MorphWeights;
  /** Troca de material no acabamento do estilo; precisa ser estável entre quadros. */
  repaint?: (material: THREE.Material) => THREE.Material;
  fallback?: React.ReactNode;
}

const gltfCache = new Map<string, Promise<GLTF>>();

function loadGltfCached(url: string): Promise<GLTF> {
  const existing = gltfCache.get(url);
  if (existing) return existing;
  const loader = new GLTFLoader();
  const promise = new Promise<GLTF>((resolve, reject) => {
    loader.load(url, (gltf) => { tagNodes(gltf); resolve(gltf); }, undefined, reject);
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
  clip,
  pose,
  morphs,
  repaint,
  fallback = null,
}) => {
  const [loaded, setLoaded] = useState<{ src: string; gltf: GLTF | null } | null>(null);
  const pending = useRef<number | null>(null);
  const advance = useThree((state) => state.advance);
  const loadedGltf = loaded?.src === src ? loaded.gltf : null;

  useLayoutEffect(() => {
    if (!src) return;
    let cancelled = false;
    const release = () => {
      if (pending.current !== null) continueRender(pending.current);
      pending.current = null;
    };
    pending.current = delayRender(`Carregando modelo 3D: ${src}`);
    loadGltfCached(src)
      .catch(() => null)
      .then((gltf) => {
        if (!cancelled) setLoaded({ src, gltf });
      });
    return () => {
      cancelled = true;
      release();
    };
  }, [src]);

  // O quadro só é liberado com o modelo (ou o substituto) já na cena e desenhado: com desenho único
  // por quadro não há um laço que o desenharia depois.
  useLayoutEffect(() => {
    if (loaded?.src !== src || pending.current === null) return;
    advance(0);
    continueRender(pending.current);
    pending.current = null;
  }, [loaded, src, advance]);

  const prepared = useMemo(() => {
    if (!loadedGltf) return null;
    // Cada cópia precisa do próprio esqueleto: o clone comum deixaria a malha presa aos ossos do original.
    const root = cloneSkinned(loadedGltf.scene);
    root.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.isMesh) {
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        if (repaint) mesh.material = Array.isArray(mesh.material) ? mesh.material.map(repaint) : repaint(mesh.material);
        // O clone divide a lista de pesos com o original: cada ator precisa da sua.
        if (mesh.morphTargetInfluences) mesh.morphTargetInfluences = mesh.morphTargetInfluences.slice();
        // A animação leva a malha para fora da caixa da pose inicial.
        if ((obj as THREE.SkinnedMesh).isSkinnedMesh) mesh.frustumCulled = false;
      }
    });

    root.updateMatrixWorld(true);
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
    const chosen = pose && clip === undefined ? null : pickClip(loadedGltf.animations, clip);
    const humanoid = pose || morphs ? readHumanoid(loadedGltf, root) : null;
    if (chosen) {
      mixer = new THREE.AnimationMixer(root);
      mixer.clipAction(chosen).play();
      duration = Math.max(0.01, chosen.duration);
    }

    return { root, mixer, duration, humanoid };
    // `pose` e `morphs` mudam a cada quadro; aqui só importa se existem.
  }, [loadedGltf, targetHeight, clip, repaint, Boolean(pose), Boolean(morphs)]);

  if (prepared?.mixer && prepared.duration > 0) {
    const t = ((Math.max(0, frame) / Math.max(1, fps)) * animationSpeed) % prepared.duration;
    prepared.mixer.setTime(t);
  } else if (prepared?.humanoid && pose) poseHumanoid(prepared.humanoid, pose);
  if (prepared?.humanoid && morphs) applyMorphs(prepared.humanoid, morphs);

  if (!prepared) return <>{fallback}</>;

  return (
    <group position={position} rotation={rotation}>
      <primitive object={prepared.root} />
    </group>
  );
};
