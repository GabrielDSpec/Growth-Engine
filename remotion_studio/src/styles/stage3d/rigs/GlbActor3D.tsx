import React, { useCallback } from 'react';
import { staticFile } from 'remotion';
import * as THREE from 'three';
import type { StageActorSpec } from '../../../types';
import { GlbModel3D } from '../../../components/GlbModel3D';
import { faceWeights } from '../../../components/glbHumanoid';
import { BODY } from '../../stage2d/pose';
import { useLook, type Look3D } from '../kit';
import { Prop3D, type RigProps } from './shared';

/** Blocos, encaixe, modelo didático, vidro, pontos e holograma são o próprio estilo: neles o ator usa sempre o corpo do estilo, com a mesma ficha. */
export const wearsModel = (look: Look3D) => ['poly', 'slim', 'facet', 'hero'].includes(look.kind) && !['glass', 'points', 'holo'].includes(look.finish) && !look.figure;

/** Personagem `.glb` do elenco na pose do palco, com as texturas e a luz do estilo. Mede 100 unidades, como os demais corpos. */
export const GlbActor3D: React.FC<RigProps & { spec: StageActorSpec; acting: string; t: number; mouth: { open: number; wide: number } | null; fallback: React.ReactNode }> = ({ spec, acting, t, mouth, fallback, ...rig }) => {
  const { sk, face, nod, turn, prop, shirt } = rig;
  const { finish, shader, tint } = useLook();
  const repaint = useCallback((source: THREE.Material) => {
    const from = source as THREE.MeshStandardMaterial;
    const map = from.map ? from.map.clone() : null;
    if (map && finish === 'texel') {
      map.magFilter = THREE.NearestFilter;
      map.minFilter = THREE.NearestMipmapNearestFilter;
      map.needsUpdate = true;
    }
    const cut = from.transparent || from.alphaTest > 0;
    const paint = new THREE.MeshLambertMaterial({ map, color: from.color, side: from.side, alphaTest: cut ? Math.max(0.4, from.alphaTest) : 0, vertexColors: from.vertexColors });
    if (tint) {
      paint.emissive.set(tint.color);
      paint.emissiveIntensity = tint.k;
    }
    if (shader) {
      paint.onBeforeCompile = shader.apply;
      paint.customProgramCacheKey = () => shader.key;
    }
    return paint;
  }, [finish, shader, tint]);
  return (
    <group position={[0, (spec.y_offset || 0) * 55, 0]}>
      <GlbModel3D
        src={staticFile(spec.model_glb!)} targetHeight={100} frame={Math.max(0, t) * 30} fps={30} clip={spec.clip_map?.[acting]} repaint={repaint} fallback={fallback}
        pose={{ hip: sk.hip, neck: sk.neck, arms: sk.arms, legs: sk.legs, hipRest: BODY.hip, nod, turn }} morphs={faceWeights(face.mood, face.blink, mouth)}
      />
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}
    </group>
  );
};
