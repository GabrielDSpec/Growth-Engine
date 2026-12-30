import React, { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useThree } from '@react-three/fiber';
import { continueRender, delayRender, staticFile } from 'remotion';
import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js';
import animations from '../../public/assets/animations/animations.json';
import { clipTime, pickClip, resolveClip, rigidMotion, type LibraryClip } from './glbClips';
import { applyMorphs, handAt, poseHumanoid, readHumanoid, retargetHumanoid, sampleClip, snapshotPose, tagNodes, type HumanoidPose, type MorphWeights } from './glbHumanoid';

const LIBRARY = animations.clips as LibraryClip[];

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
  /** Pose de corpo inteiro; vale quando a ação não tem clipe. */
  pose?: HumanoidPose;
  /** Ação do palco e segundos desde que começou: escolhe o clipe do modelo ou da biblioteca compartilhada. */
  act?: { name: string; t: number; clipMap?: Record<string, string> };
  /** Objeto na mão que age: acompanha o osso do modelo; sem osso ou sem modelo, fica na mão da pose. */
  held?: React.ReactNode;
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

/** Segura o quadro até o arquivo chegar (ou falhar). `gltf` é nulo enquanto carrega, sem arquivo ou com erro. */
function useGltf(src?: string): { gltf: GLTF | null; ready: boolean } {
  const [loaded, setLoaded] = useState<{ src: string; gltf: GLTF | null } | null>(null);
  const pending = useRef<number | null>(null);
  const advance = useThree((state) => state.advance);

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

  const here = Boolean(src) && loaded?.src === src;
  return { gltf: here ? loaded!.gltf : null, ready: !src || here };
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
  act,
  held,
  morphs,
  repaint,
  fallback = null,
}) => {
  const { gltf: loadedGltf } = useGltf(src);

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
    const chosen = (pose || act) && clip === undefined ? null : pickClip(loadedGltf.animations, clip);
    const humanoid = pose || morphs || act ? readHumanoid(loadedGltf, root) : null;
    const reset = snapshotPose(root);
    if (chosen) {
      mixer = new THREE.AnimationMixer(root);
      mixer.clipAction(chosen).play();
      duration = Math.max(0.01, chosen.duration);
    }

    return { root, mixer, duration, humanoid, reset };
    // `pose` e `morphs` mudam a cada quadro; aqui só importa se existem.
  }, [loadedGltf, targetHeight, clip, repaint, Boolean(pose), Boolean(act), Boolean(morphs)]);

  const choice = prepared && loadedGltf && act && clip === undefined ? resolveClip(act.name, loadedGltf.animations.map((c) => c.name), LIBRARY, act.clipMap) : null;
  const shared = useGltf(choice?.from === 'library' ? staticFile(`assets/animations/${choice.file}`) : undefined);
  // O esqueleto doador tem a própria cópia: dois atores podem estar em instantes diferentes do mesmo clipe.
  const donor = useMemo(() => {
    if (!shared.gltf) return null;
    const root = cloneSkinned(shared.gltf.scene);
    return { gltf: shared.gltf, humanoid: readHumanoid(shared.gltf, root), reset: snapshotPose(root) };
  }, [shared.gltf]);

  let rigid: ReturnType<typeof rigidMotion> | null = null;
  if (prepared?.mixer && prepared.duration > 0) {
    const t = ((Math.max(0, frame) / Math.max(1, fps)) * animationSpeed) % prepared.duration;
    prepared.mixer.setTime(t);
  } else if (prepared && (pose || act)) {
    prepared.reset();
    let animated = false;
    if (choice?.from === 'own') {
      const mine = loadedGltf!.animations.find((c) => c.name === choice.name)!;
      sampleClip(prepared.root, mine, clipTime(act!.t, mine.duration, choice.loop));
      animated = true;
    } else if (choice && donor && prepared.humanoid) {
      const borrowed = pickClip(donor.gltf.animations, choice.clip);
      if (borrowed) {
        donor.reset();
        sampleClip(donor.humanoid.root, borrowed, clipTime(act!.t, borrowed.duration, choice.loop));
        animated = retargetHumanoid(prepared.humanoid, donor.humanoid);
      }
    }
    // Sem clipe: os ossos seguem a pose do palco; quem não tem esqueleto suficiente move o corpo inteiro, nunca fica parado em T.
    if (!animated && pose && !(prepared.humanoid && poseHumanoid(prepared.humanoid, pose))) {
      rigid = rigidMotion(pose, act?.name || 'idle', act?.t || 0);
      if (prepared.humanoid?.bones.has('spine')) rigid = { ...rigid, lean: 0 };
    }
  }
  if (prepared?.humanoid && morphs) applyMorphs(prepared.humanoid, morphs);

  if (!prepared) return <>{fallback}</>;

  const grip = held && pose ? (prepared.humanoid && handAt(prepared.humanoid, pose)) || pose.arms[1].end : null;

  return (
    <group position={position} rotation={rotation}>
      <group position={[0, rigid?.y || 0, 0]} rotation={rigid ? [rigid.lean, rigid.turn, rigid.roll] : [0, 0, 0]} scale={[1, rigid?.scaleY ?? 1, 1]}>
        <primitive object={prepared.root} />
        {grip ? <group position={[grip[0], grip[1], grip[2]]}>{held}</group> : null}
      </group>
    </group>
  );
};
