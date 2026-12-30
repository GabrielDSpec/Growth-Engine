import * as THREE from 'three';
import { reach3D } from '../styles/stage3d/skeleton3d';
import type { GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';

type V3 = readonly [number, number, number];

/** Pose de corpo inteiro no espaço do modelo: +Y para cima, +Z à frente; braços e pernas em qualquer ordem. */
export interface HumanoidPose {
  hip: V3;
  neck: V3;
  arms: { root: V3; joint: V3; end: V3 }[];
  legs: { root: V3; joint: V3; end: V3 }[];
  /** Altura do quadril em repouso, na mesma unidade de `hip`. */
  hipRest: number;
  nod: number;
  turn: number;
  /** Índice do braço cuja mão vai à orelha do próprio modelo (telefone, escuta). */
  ear?: number;
}

/** Formas de rosto que o palco controla; os nomes seguem os presets do VRM. */
export const MORPHS = ['aa', 'ih', 'ou', 'ee', 'oh', 'blink', 'happy', 'angry', 'surprised', 'sad'] as const;
export type MorphName = (typeof MORPHS)[number];
export type MorphWeights = Partial<Record<MorphName, number>>;

const BONES: [name: string, pattern: RegExp][] = [
  ['hips', /^(hips?|pelvis|root_hips|bip01_pelvis)$/], ['spine', /^(spine|spine_?01|spine1|bip01_spine)$/], ['neck', /^(neck|neck_?01|bip01_neck)$/], ['head', /^(head|bip01_head)$/],
  ...(['left', 'right'] as const).flatMap((side): [string, RegExp][] => {
    const s = side[0];
    const both = (...names: string[]) => new RegExp(`^(${names.flatMap((n) => [`${side}_?${n}`, `${n}[_.]?${s}`, `${n}[_.]${side}`, `bip01_${s}_${n}`]).join('|')})$`);
    return [
      [`${side}UpperArm`, both('arm', 'upperarm', 'upper_arm')], [`${side}LowerArm`, both('forearm', 'lowerarm', 'lower_arm')], [`${side}Hand`, both('hand')],
      [`${side}UpperLeg`, both('upleg', 'upperleg', 'upper_leg', 'thigh')], [`${side}LowerLeg`, both('leg', 'lowerleg', 'lower_leg', 'calf', 'shin')], [`${side}Foot`, both('foot')],
    ];
  }),
];

const MORPH_NAMES: Record<MorphName, RegExp> = {
  aa: /^(aa|a|vrc\.v_aa|viseme_aa|mouthopen|jawopen|fcl_mth_a|mouth_a)$/, ih: /^(ih|i|vrc\.v_ih|viseme_i|fcl_mth_i|mouth_i)$/, ou: /^(ou|u|vrc\.v_ou|viseme_u|fcl_mth_u|mouth_u)$/,
  ee: /^(ee|e|vrc\.v_e|viseme_e|fcl_mth_e|mouth_e)$/, oh: /^(oh|o|vrc\.v_oh|viseme_o|fcl_mth_o|mouth_o)$/, blink: /^(blink|eyesclosed|eyeblinkleft|eyeblinkright|eyeblink_l|eyeblink_r|fcl_eye_close)$/,
  happy: /^(happy|joy|smile|mouthsmileleft|mouthsmileright|fcl_all_joy)$/, angry: /^(angry|fcl_all_angry|browdownleft|browdownright)$/, surprised: /^(surprised|surprise|fcl_all_surprised|browinnerup)$/, sad: /^(sad|sorrow|fcl_all_sorrow|mouthfrownleft|mouthfrownright)$/,
};
const VRM0_NAMES: Record<string, MorphName> = { a: 'aa', i: 'ih', u: 'ou', e: 'ee', o: 'oh', blink: 'blink', joy: 'happy', angry: 'angry', sorrow: 'sad' };

interface Bind {
  mesh: THREE.Mesh;
  index: number;
  weight: number;
}

export interface Humanoid {
  bones: Map<string, THREE.Object3D>;
  binds: Map<MorphName, Bind[]>;
  /** Rotação e posição de repouso no espaço do modelo. */
  rest: Map<string, { q: THREE.Quaternion; p: THREE.Vector3; local: THREE.Quaternion }>;
  hipsLocal: THREE.Vector3;
  root: THREE.Object3D;
}

interface VrmBind {
  node?: number;
  mesh?: number;
  index: number;
  weight?: number;
}

/** Grava em cada nó o índice que ele tem no arquivo; as cópias do modelo levam a marca junto. */
export function tagNodes(gltf: GLTF): void {
  gltf.parser?.associations?.forEach((link, object) => {
    if (link?.nodes !== undefined && (object as THREE.Object3D).isObject3D) (object as THREE.Object3D).userData.gltfNode = link.nodes;
  });
}

const simple = (name: string) => name.toLowerCase().replace(/^mixamorig[:_]?/, '').replace(/[\s:]+/g, '_');

/** Quaternião do nó no espaço de `root`, só com as rotações do caminho. */
function turnOf(node: THREE.Object3D | null, root: THREE.Object3D): THREE.Quaternion {
  const q = new THREE.Quaternion();
  for (let at = node; at && at !== root; at = at.parent) q.premultiply(at.quaternion);
  return q;
}

const placeOf = (node: THREE.Object3D, root: THREE.Object3D) => node.getWorldPosition(new THREE.Vector3()).applyMatrix4(new THREE.Matrix4().copy(root.matrixWorld).invert());

/** Ossos e formas de rosto do modelo: pelas tabelas do VRM 1 e 0 ou, sem elas, pelos nomes comuns (Mixamo, Unreal, Biped, ARKit). */
export function readHumanoid(gltf: GLTF, root: THREE.Object3D): Humanoid {
  root.updateMatrixWorld(true);
  const json = (gltf.parser?.json || {}) as { extensions?: Record<string, never>; nodes?: { mesh?: number }[] };
  const vrm1 = json.extensions?.VRMC_vrm as { humanoid?: { humanBones?: Record<string, { node: number }> }; expressions?: { preset?: Record<string, { morphTargetBinds?: VrmBind[] }> } } | undefined;
  const vrm0 = json.extensions?.VRM as { humanoid?: { humanBones?: { bone: string; node: number }[] }; blendShapeMaster?: { blendShapeGroups?: { presetName?: string; binds?: VrmBind[] }[] } } | undefined;
  const byNode = new Map<number, THREE.Object3D>();
  root.traverse((o) => { if (o.userData.gltfNode !== undefined) byNode.set(o.userData.gltfNode as number, o); });

  const bones = new Map<string, THREE.Object3D>();
  const listed = vrm1?.humanoid?.humanBones ? Object.entries(vrm1.humanoid.humanBones).map(([bone, { node }]) => ({ bone, node })) : vrm0?.humanoid?.humanBones || [];
  for (const { bone, node } of listed) if (byNode.has(node)) bones.set(bone, byNode.get(node)!);
  if (!bones.size) root.traverse((o) => { for (const [name, pattern] of BONES) if (!bones.has(name) && pattern.test(simple(o.name)) && !(o as THREE.Mesh).isMesh) bones.set(name, o); });

  const binds = new Map<MorphName, Bind[]>();
  const add = (name: MorphName, node: THREE.Object3D | undefined, index: number, weight: number) => node?.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (mesh.isMesh && mesh.morphTargetInfluences && index < mesh.morphTargetInfluences.length) binds.set(name, [...(binds.get(name) || []), { mesh, index, weight }]);
  });
  for (const [name, { morphTargetBinds }] of Object.entries(vrm1?.expressions?.preset || {})) {
    if ((MORPHS as readonly string[]).includes(name)) for (const b of morphTargetBinds || []) add(name as MorphName, byNode.get(b.node!), b.index, b.weight ?? 1);
  }
  for (const group of vrm0?.blendShapeMaster?.blendShapeGroups || []) {
    const name = VRM0_NAMES[String(group.presetName)];
    const nodes = json.nodes || [];
    if (name) for (const b of group.binds || []) nodes.forEach((n, i) => { if (n.mesh === b.mesh) add(name, byNode.get(i), b.index, (b.weight ?? 100) / 100); });
  }
  if (!binds.size) root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    for (const [key, index] of Object.entries(mesh.morphTargetDictionary || {})) for (const name of MORPHS) if (MORPH_NAMES[name].test(key.toLowerCase())) binds.set(name, [...(binds.get(name) || []), { mesh, index, weight: 1 }]);
  });

  const rest = new Map([...bones].map(([name, bone]) => [name, { q: turnOf(bone, root), p: placeOf(bone, root), local: bone.quaternion.clone() }]));
  return { bones, binds, rest, root, hipsLocal: bones.get('hips')?.position.clone() || new THREE.Vector3() };
}

/** Zera todas as formas de rosto do modelo e aplica só os pesos do quadro. */
export function applyMorphs({ binds }: Humanoid, weights: MorphWeights): void {
  for (const list of binds.values()) for (const { mesh, index } of list) mesh.morphTargetInfluences![index] = 0;
  for (const [name, value] of Object.entries(weights)) for (const { mesh, index, weight } of binds.get(name as MorphName) || []) {
    mesh.morphTargetInfluences![index] = Math.min(1, mesh.morphTargetInfluences![index] + (value || 0) * weight);
  }
}

const vec = (a: V3, b: V3) => new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]).normalize();

/** Gira o osso para que, no espaço do modelo, ele fique `q` além do repouso. */
function aimBone({ bones, rest, root }: Humanoid, name: string, q: THREE.Quaternion): void {
  const bone = bones.get(name);
  const from = rest.get(name);
  if (bone && from) bone.quaternion.copy(turnOf(bone.parent, root).invert().multiply(q.clone().multiply(from.q)));
}

/**
 * Aponta os ossos para a pose do palco: qualquer modelo humanoide faz todas as ações, sem depender de clipes próprios.
 * Esqueleto incompleto mexe o que tiver (tronco, cabeça, braços) e devolve falso: o resto fica com quem move o corpo inteiro.
 */
export function poseHumanoid(h: Humanoid, pose: HumanoidPose): boolean {
  const { bones, rest, root } = h;
  const hips = bones.get('hips');
  const full = Boolean(hips) && bones.has('leftUpperArm') && bones.has('leftUpperLeg');
  const aim = (name: string, q: THREE.Quaternion) => aimBone(h, name, q);
  const still = new THREE.Quaternion();
  const lean = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), vec(pose.hip, pose.neck));
  aim('hips', still.clone().slerp(lean, 0.25));
  aim('spine', lean);
  const head = new THREE.Quaternion().setFromEuler(new THREE.Euler(pose.nod, pose.turn, 0));
  aim('neck', lean.clone().slerp(head, 0.5));
  aim('head', head);
  const chain = (upper: string, lower: string, tip: string, limb: HumanoidPose['arms'][number], follow: boolean) => {
    const [a, b, c] = [upper, lower, tip].map((n) => rest.get(n)?.p);
    if (!a || !b || !c) return;
    const first = new THREE.Quaternion().setFromUnitVectors(b.clone().sub(a).normalize(), vec(limb.root, limb.joint));
    // O trecho de baixo herda a torção do de cima: sem isso o antebraço giraria sozinho.
    const carried = c.clone().sub(b).normalize().applyQuaternion(first);
    const second = new THREE.Quaternion().setFromUnitVectors(carried, vec(limb.joint, limb.end)).multiply(first);
    aim(upper, first);
    aim(lower, second);
    aim(tip, follow ? second : still);
  };
  const armOf = (limb: HumanoidPose['arms'][number]) => (limb.root[0] > 0 ? ['leftUpperArm', 'leftLowerArm', 'leftHand'] : ['rightUpperArm', 'rightLowerArm', 'rightHand']) as [string, string, string];
  pose.arms.forEach((limb, i) => chain(...armOf(limb), i === pose.ear ? toEar(h, armOf(limb), limb) : limb, true));
  if (!full || !hips) return false;
  for (const limb of pose.legs) chain(...(limb.root[0] > 0 ? ['leftUpperLeg', 'leftLowerLeg', 'leftFoot'] : ['rightUpperLeg', 'rightLowerLeg', 'rightFoot']) as [string, string, string], limb, false);

  // As proporções do modelo não são as do palco: o quadril desce ou sobe até o pé mais baixo ficar na altura da pose.
  hips.position.copy(h.hipsLocal);
  root.updateMatrixWorld(true);
  const feet = ['leftFoot', 'rightFoot'].flatMap((n) => (bones.has(n) ? [placeOf(bones.get(n)!, root).y - rest.get(n)!.p.y] : []));
  const unit = rest.get('hips')!.p.y / pose.hipRest;
  const drop = Math.min(...pose.legs.map((l) => l.end[1])) * unit - Math.min(...feet, Infinity);
  if (feet.length && hips.parent) {
    const at = placeOf(hips, root).add(new THREE.Vector3(0, drop, 0)).applyMatrix4(root.matrixWorld);
    hips.position.copy(hips.parent.worldToLocal(at));
  }
  return true;
}

/**
 * Copia a animação de outro esqueleto humanoide, já posicionado no instante: cada osso repete o giro que o de origem
 * fez a partir do repouso, e o quadril sobe e desce na proporção das duas alturas. O deslocamento é do palco.
 */
export function retargetHumanoid(target: Humanoid, source: Humanoid): boolean {
  source.root.updateMatrixWorld(true);
  const names = [...target.bones.keys()].filter((n) => source.bones.has(n) && source.rest.has(n));
  if (!names.length) return false;
  // Do tronco para as pontas: o giro de cada osso é calculado sobre o pai já posto.
  const depth = (n: string) => { let d = 0; for (let at = target.bones.get(n)!.parent; at; at = at.parent) d += 1; return d; };
  for (const name of names.sort((a, b) => depth(a) - depth(b))) {
    aimBone(target, name, turnOf(source.bones.get(name)!, source.root).multiply(source.rest.get(name)!.q.clone().invert()));
  }
  const hips = target.bones.get('hips');
  const from = source.rest.get('hips');
  if (hips?.parent && from && from.p.y > 1e-4) {
    hips.position.copy(target.hipsLocal);
    target.root.updateMatrixWorld(true);
    const rise = (placeOf(source.bones.get('hips')!, source.root).y / from.p.y - 1) * target.rest.get('hips')!.p.y;
    const at = placeOf(hips, target.root).add(new THREE.Vector3(0, rise, 0)).applyMatrix4(target.root.matrixWorld);
    hips.position.copy(hips.parent.worldToLocal(at));
  }
  return true;
}

/** Cada nó como veio no arquivo: aplicado antes de todo quadro, o desenho não depende do quadro anterior. */
export function snapshotPose(root: THREE.Object3D): () => void {
  const saved: [THREE.Object3D, THREE.Vector3, THREE.Quaternion, THREE.Vector3][] = [];
  root.traverse((o) => { if (o !== root) saved.push([o, o.position.clone(), o.quaternion.clone(), o.scale.clone()]); });
  return () => { for (const [o, p, q, s] of saved) { o.position.copy(p); o.quaternion.copy(q); o.scale.copy(s); } };
}

/** Põe o esqueleto no instante `t` do clipe, sem `AnimationMixer`: nenhum estado passa de um quadro para outro. */
export function sampleClip(root: THREE.Object3D, clip: THREE.AnimationClip, t: number): void {
  for (const track of clip.tracks) {
    const { nodeName, propertyName } = THREE.PropertyBinding.parseTrackName(track.name);
    const node = THREE.PropertyBinding.findNode(root, nodeName) as unknown as Record<string, { fromArray?: (v: ArrayLike<number>) => void }> | null;
    const target = node?.[propertyName];
    if (!target?.fromArray) continue;
    const interpolant = (track as unknown as { createInterpolant: () => THREE.Interpolant }).createInterpolant();
    target.fromArray(interpolant.evaluate(t) as unknown as number[]);
  }
}

/** As proporções do modelo não são as do palco: a mão que vai à orelha procura a cabeça dele, com o tronco já posto. */
function toEar({ bones, rest, root }: Humanoid, names: [string, string, string], limb: HumanoidPose['arms'][number]): HumanoidPose['arms'][number] {
  const head = bones.get('head');
  const shoulder = bones.get(names[0]);
  const [a, b, c, neck, crown] = [...names, 'neck', 'head'].map((n) => rest.get(n)?.p);
  if (!head || !shoulder || !a || !b || !c || !neck || !crown) return limb;
  root.updateMatrixWorld(true);
  const size = crown.distanceTo(neck) * 1.2;
  const side = limb.root[0] > 0 ? 1 : -1;
  // O osso da mão é o punho: fica abaixo da orelha, e os dedos a alcançam.
  const target = placeOf(head, root).add(new THREE.Vector3(side * size, -size * 0.7, size * 0.6));
  return reach3D(placeOf(shoulder, root).toArray(), target.toArray(), a.distanceTo(b), b.distanceTo(c), [side, -0.6, -0.2]);
}

/** Lugar da mão do braço `arm` da pose, no espaço do pai do modelo: onde vai o objeto que ela segura. */
export function handAt({ bones, root }: Humanoid, pose: HumanoidPose, arm = 1): [number, number, number] | null {
  const hand = bones.get(pose.arms[arm].root[0] > 0 ? 'leftHand' : 'rightHand');
  if (!hand) return null;
  root.updateMatrixWorld(true);
  root.updateMatrix();
  const at = placeOf(hand, root).applyMatrix4(root.matrix);
  // Um pouco para fora da palma (100 = altura do ator): dentro dela o objeto sumiria.
  return [at.x + (pose.arms[arm].root[0] > 0 ? 3.5 : -3.5), at.y - 2.5, at.z];
}

const MOODS: Record<string, MorphWeights> = { happy: { happy: 0.8 }, angry: { angry: 0.9 }, surprised: { surprised: 0.7 }, scared: { surprised: 0.55, sad: 0.4 }, sad: { sad: 0.9 } };

/** Rosto do quadro: visemas só para quem fala em cena; em narração off a boca fica parada. */
export function faceWeights(mood: string, blink: boolean, mouth: { open: number; wide: number } | null): MorphWeights {
  const open = mouth?.open || 0;
  const wide = mouth?.wide || 0;
  const speech: MorphWeights = open > 0.02 ? { aa: open * (1 - wide) * 0.9, ee: open * wide * 0.7, oh: open * (1 - Math.abs(wide * 2 - 1)) * 0.35 } : {};
  return { ...MOODS[mood], ...speech, ...(blink ? { blink: 1 } : {}) };
}
