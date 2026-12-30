import React, { useLayoutEffect, useMemo, useRef } from 'react';
import { useThree } from '@react-three/fiber';
import { ThreeCanvas } from '@remotion/three';
import { noise2D } from '@remotion/noise';
import * as THREE from 'three';
import { DrawOnce } from '../DrawOnce';
import type { EngineProps, StyleDefinition } from '../types';
import {
  EdgeFilter, SceneVisual, SvgText, clamp01, fitText, hash, iconPath, inset, lerp, mix, popOut, progress, readable, rectPath, sceneData,
} from '../primitives';

type V3 = [number, number, number];

/** Prende os vértices numa grade de tela, o tremor típico do PS2/PS1. */
function snapVertices(shader: THREE.WebGLProgramParametersWithUniforms) {
  shader.vertexShader = shader.vertexShader.replace(
    '#include <project_vertex>',
    `#include <project_vertex>
    gl_Position.xyz /= gl_Position.w;
    gl_Position.xy = floor(gl_Position.xy * vec2(170.0, 300.0) + 0.5) / vec2(170.0, 300.0);
    gl_Position.xyz *= gl_Position.w;`
  );
}
const plain = () => undefined;
const Retro = React.createContext(false);

const Mat: React.FC<{ color: string; emissive?: string; glow?: number; map?: THREE.Texture; rough?: number; opacity?: number }> = ({
  color, emissive = '#000000', glow = 1, map, rough = 0.85, opacity = 1,
}) => {
  const retro = React.useContext(Retro);
  return (
    <meshStandardMaterial color={color} emissive={emissive} emissiveIntensity={glow} emissiveMap={map || null} roughness={rough} flatShading transparent={opacity < 1} opacity={opacity} onBeforeCompile={retro ? snapVertices : plain} />
  );
};

const Cube: React.FC<{ at: V3; size: V3; color: string; turn?: V3; emissive?: string; map?: THREE.Texture }> = ({ at, size, color, turn, emissive, map }) => (
  <mesh position={at} rotation={turn || [0, 0, 0]}>
    <boxGeometry args={size} />
    <Mat color={color} emissive={emissive} map={map} />
  </mesh>
);

/** Câmera do quadro; `shift` desloca o enquadramento (fração da tela) para o painel não cobrir o assunto. */
const Camera: React.FC<{ from: V3; look: V3; fov: number; W: number; H: number; shift: [number, number] }> = ({ from, look, fov, W, H, shift }) => {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useLayoutEffect(() => {
    camera.fov = fov;
    camera.aspect = W / H;
    camera.position.set(...from);
    camera.lookAt(...look);
    camera.setViewOffset(W, H, shift[0] * W, shift[1] * H, W, H);
    camera.updateProjectionMatrix();
  });
  return null;
};

/** Boneco de blocos: serve de protagonista em todas as cenas 3D. */
const Hero: React.FC<{ at: V3; s: number; scale?: number; shirt: string; pants: string; skin?: string; walk?: boolean; turn?: number; cheer?: number }> = ({
  at, s, scale = 1, shirt, pants, skin = '#E3AE84', walk, turn = 0, cheer = 0,
}) => {
  const swing = walk ? Math.sin(s * 8) * 0.7 : Math.sin(s * 2) * 0.06;
  return (
    <group position={[at[0], at[1] + (walk ? Math.abs(Math.cos(s * 8)) * 0.06 : 0), at[2]]} scale={scale} rotation={[0, turn, 0]}>
      <Cube at={[0, 1.35, 0]} size={[0.62, 0.75, 0.34]} color={shirt} />
      <Cube at={[0, 1.98, 0]} size={[0.42, 0.44, 0.4]} color={skin} />
      <Cube at={[0, 2.2, -0.02]} size={[0.46, 0.14, 0.44]} color="#2B1D16" />
      {[-1, 1].map((d) => (
        <group key={d}>
          <group position={[d * 0.42, 1.68, 0]} rotation={[swing * d - cheer * 2.7, 0, d * 0.08]}>
            <Cube at={[0, -0.34, 0]} size={[0.2, 0.72, 0.22]} color={skin} />
          </group>
          <group position={[d * 0.17, 0.98, 0]} rotation={[-swing * d, 0, 0]}>
            <Cube at={[0, -0.48, 0]} size={[0.27, 0.98, 0.3]} color={pants} />
          </group>
        </group>
      ))}
    </group>
  );
};

function windowTexture(seed: number): THREE.DataTexture {
  const w = 16;
  const h = 32;
  const data = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const lit = x % 4 > 0 && x % 4 < 3 && y % 4 > 0 && y % 4 < 3 && hash(Math.floor(x / 4) + seed * 9, Math.floor(y / 4)) > 0.45;
      data.set(lit ? [255, 255, 255, 255] : [0, 0, 0, 255], (y * w + x) * 4);
    }
  }
  const tex = new THREE.DataTexture(data, w, h);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.needsUpdate = true;
  return tex;
}

const Palm: React.FC<{ at: V3 }> = ({ at }) => (
  <group position={at}>
    {[0, 1, 2, 3, 4].map((i) => <Cube key={i} at={[i * i * 0.03, 0.5 + i, 0]} size={[0.26, 1.05, 0.26]} color="#7A5238" />)}
    {Array.from({ length: 7 }, (_, i) => (
      <group key={i} position={[0.5, 5, 0]} rotation={[0, (i / 7) * Math.PI * 2, 0]}>
        <Cube at={[0.75, 0.12, 0]} size={[1.5, 0.07, 0.42]} color="#1F8A5B" turn={[0, 0, 0.12]} />
        <Cube at={[1.85, -0.12, 0]} size={[1, 0.07, 0.3]} color="#1F8A5B" turn={[0, 0, -0.6]} />
      </group>
    ))}
  </group>
);

const Car: React.FC<{ at: V3; color: string; turn?: number }> = ({ at, color, turn = 0 }) => (
  <group position={at} rotation={[0, turn, 0]}>
    <Cube at={[0, 0.55, 0]} size={[1.9, 0.55, 4.2]} color={color} />
    <Cube at={[0, 1.05, -0.2]} size={[1.6, 0.55, 2]} color="#141826" />
    {[-0.65, 0.65].map((x) => <Cube key={x} at={[x, 0.6, -2.12]} size={[0.4, 0.18, 0.06]} color="#550000" emissive="#FF2A2A" />)}
    {[-1, 1].map((x) => [-1.35, 1.35].map((z) => (
      <mesh key={`${x}${z}`} position={[x * 0.92, 0.36, z]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[0.36, 0.36, 0.26, 8]} /><Mat color="#111111" /></mesh>
    )))}
  </group>
);

const Street: React.FC<{ style: StyleDefinition; s: number; walk: boolean; cheer: number }> = ({ style, s, walk, cheer }) => {
  const p = style.palette;
  const textures = useMemo(() => [0, 1, 2].map(windowTexture), []);
  const travel = (s * 2.2) % 9;
  return (
    <group>
      <mesh position={[0, 15, 92]} rotation={[0, Math.PI, 0]}><circleGeometry args={[15, 20]} /><meshBasicMaterial color={p.accent} fog={false} /></mesh>
      <Cube at={[0, -0.1, 30]} size={[9, 0.2, 140]} color="#2A2838" />
      {[-7.4, 7.4].map((x) => <Cube key={x} at={[x, 0, 30]} size={[6, 0.3, 140]} color="#6A5A72" />)}
      {Array.from({ length: 14 }, (_, i) => <Cube key={i} at={[0, 0.02, i * 4.5 - travel]} size={[0.22, 0.03, 2]} color="#E9C64A" />)}
      {Array.from({ length: 16 }, (_, i) => {
        const side = i % 2 ? 1 : -1;
        const h = 6 + hash(i, 2) * 14;
        return <Cube key={i} at={[side * (12 + hash(i, 4) * 3), h / 2, Math.floor(i / 2) * 9 + 4 - travel]} size={[6.5, h, 7]} color={mix(p.surface, p.accent2, 0.18 + hash(i) * 0.25)} emissive={i % 3 ? p.accent : p.accent2} map={textures[i % 3]} />;
      })}
      {Array.from({ length: 12 }, (_, i) => <Palm key={i} at={[(i % 2 ? 1 : -1) * 5.6, 0, Math.floor(i / 2) * 9 + 3 - travel]} />)}
      <Car at={[2.5, 0, 9 + Math.sin(s * 0.5) * 1.5]} color={p.accent2} />
      <Hero at={[-0.7, 0, 1.4]} s={s} shirt="#F2F2F2" pants="#2B4C7E" walk={walk} cheer={cheer} />
    </group>
  );
};

const Island: React.FC<{ style: StyleDefinition; s: number; cheer: number }> = ({ style, s, cheer }) => {
  const p = style.palette;
  return (
    <group rotation={[0, s * 0.12 + 0.5, 0]}>
      <mesh position={[0, -1.6, 0]} rotation={[Math.PI, 0, 0]}><coneGeometry args={[4.6, 3.4, 9]} /><Mat color="#8A6248" /></mesh>
      <mesh position={[0, 0, 0]}><cylinderGeometry args={[4.7, 4.6, 0.5, 9]} /><Mat color={p.accent2} /></mesh>
      {Array.from({ length: 9 }, (_, i) => {
        const a = i * 0.7 + 1;
        const r = 3.4 + hash(i) * 0.6;
        const k = 0.7 + hash(i, 5) * 0.7;
        return (
          <group key={i} position={[Math.cos(a) * r, 0.2, Math.sin(a) * r]} scale={k}>
            <Cube at={[0, 0.3, 0]} size={[0.2, 0.7, 0.2]} color="#7A5238" />
            <mesh position={[0, 1.1, 0]}><coneGeometry args={[0.62, 1.3, 7]} /><Mat color={mix(p.accent2, '#0C3B22', 0.35)} /></mesh>
            <mesh position={[0, 1.75, 0]}><coneGeometry args={[0.44, 1, 7]} /><Mat color={mix(p.accent2, '#ffffff', 0.12)} /></mesh>
          </group>
        );
      })}
      <group position={[-0.9, 0.2, -0.6]}>
        <Cube at={[0, 0.7, 0]} size={[1.9, 1.4, 1.6]} color="#F6E9D2" />
        <mesh position={[0, 1.85, 0]} rotation={[0, Math.PI / 4, 0]}><coneGeometry args={[1.6, 1, 4]} /><Mat color={p.accent} /></mesh>
        <Cube at={[0.3, 0.45, 0.82]} size={[0.4, 0.9, 0.06]} color="#7A4A30" />
      </group>
      <Hero at={[1.3, 0.22, 1.3]} s={s} scale={0.72} shirt={p.accent} pants="#2F4A6B" cheer={cheer} turn={-s * 0.12} />
      {[0, 1, 2].map((i) => <mesh key={i} position={[Math.cos(i * 2.1) * 5.5, 3.6 + i * 0.5, Math.sin(i * 2.1) * 4]} scale={[1.5, 0.6, 0.9]}><icosahedronGeometry args={[0.8, 1]} /><Mat color="#ffffff" /></mesh>)}
    </group>
  );
};

const Room: React.FC<{ style: StyleDefinition; s: number; cheer: number }> = ({ style, s, cheer }) => {
  const p = style.palette;
  return (
    <group rotation={[0, -0.72 + Math.sin(s * 0.25) * 0.1, 0]}>
      <Cube at={[0, -0.1, 0]} size={[7, 0.2, 7]} color="#C99A6B" />
      <Cube at={[0, 1.7, -3.5]} size={[7, 3.6, 0.16]} color="#F5EBDD" />
      <Cube at={[-3.5, 1.7, 0]} size={[0.16, 3.6, 7]} color={mix(p.bg, '#ffffff', 0.35)} />
      <Cube at={[1.2, 2.1, -3.38]} size={[1.8, 1.4, 0.1]} color="#BFE6FF" emissive="#6DB7E8" />
      <Cube at={[0, 0.02, 0.4]} size={[3.4, 0.05, 2.6]} color={p.accent2} />
      <Cube at={[-2.6, 0.45, 0.2]} size={[1.2, 0.6, 3]} color="#E4664C" />
      <Cube at={[-3.1, 0.95, 0.2]} size={[0.35, 1, 3]} color="#CC5239" />
      <Cube at={[0.4, 0.45, -2.6]} size={[2.4, 0.7, 0.8]} color="#7A5238" />
      <Cube at={[0.4, 1.25, -2.8]} size={[1.7, 0.9, 0.12]} color="#1A1F2B" emissive="#24415F" />
      <Cube at={[2.8, 0.4, -2.7]} size={[0.6, 0.8, 0.6]} color="#ffffff" />
      <mesh position={[2.8, 1.3, -2.7]}><icosahedronGeometry args={[0.6, 0]} /><Mat color="#3E9B57" /></mesh>
      <Hero at={[0.4, 0, 0.7]} s={s} shirt={p.accent2} pants="#3A3F55" turn={0.72} cheer={cheer} />
      <mesh position={[0.4, 3.05 + Math.sin(s * 2) * 0.08, 0.7]} rotation={[0, s * 1.6, 0]} scale={[0.26, 0.44, 0.26]}><octahedronGeometry args={[1, 0]} /><Mat color={p.accent} emissive={p.accent} glow={0.5} /></mesh>
    </group>
  );
};

const Blocks: React.FC<{ style: StyleDefinition; s: number; walk: boolean; cheer: number }> = ({ style, s, walk, cheer }) => {
  const p = style.palette;
  const studs = style.id === 'brick_toy' || style.id === 'roblox';
  const cells = useMemo(() => {
    const out: { x: number; y: number; z: number; color: string }[] = [];
    for (let x = -8; x <= 8; x += 1) {
      for (let z = -4; z <= 14; z += 1) {
        const far = Math.max(0, z - 1) * 0.28 + Math.max(0, Math.abs(x) - 2) * 0.12;
        const top = Math.max(0, Math.round((noise2D('terreno', x * 0.16, z * 0.16) * 0.5 + 0.5) * far * 2));
        for (let y = Math.max(0, top - 2); y <= top; y += 1) {
          const tint = 0.12 * hash(x + 30, z + y * 7);
          out.push({ x, y, z, color: mix(y === top ? p.accent : p.accent2, '#000000', tint) });
        }
      }
    }
    return out;
  }, [p]);
  const ref = useRef<THREE.InstancedMesh>(null);
  const knobs = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = new THREE.Matrix4();
    const c = new THREE.Color();
    cells.forEach((cell, i) => {
      m.makeTranslation(cell.x, cell.y - 0.5, cell.z);
      ref.current?.setMatrixAt(i, m);
      ref.current?.setColorAt(i, c.set(cell.color));
      m.makeTranslation(cell.x, cell.y + 0.08, cell.z);
      knobs.current?.setMatrixAt(i, m);
      knobs.current?.setColorAt(i, c.set(cell.color));
    });
    [ref.current, knobs.current].forEach((mesh) => {
      if (!mesh) return;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    });
  }, [cells]);
  return (
    <group>
      <instancedMesh ref={ref} args={[undefined, undefined, cells.length]} frustumCulled={false}><boxGeometry args={[1, 1, 1]} /><meshStandardMaterial roughness={0.7} /></instancedMesh>
      {studs ? <instancedMesh ref={knobs} args={[undefined, undefined, cells.length]} frustumCulled={false}><cylinderGeometry args={[0.27, 0.27, 0.16, 12]} /><meshStandardMaterial roughness={0.5} /></instancedMesh> : null}
      {[-5, 5].map((x, i) => (
        <group key={x} position={[x, 0, 5 + i * 2]}>
          {[1, 2, 3].map((y) => <Cube key={y} at={[0, y, 0]} size={[0.8, 1, 0.8]} color="#7A5238" />)}
          <Cube at={[0, 4.4, 0]} size={[2.6, 1.8, 2.6]} color="#3F9B48" />
        </group>
      ))}
      <Hero at={[0, 0, 0]} s={s} scale={1.15} shirt={style.id === 'minecraft' ? '#24A6A6' : '#F4F4F4'} pants="#2E4A9B" skin={style.id === 'brick_toy' ? '#F7C52B' : '#E3AE84'} walk={walk} cheer={cheer} />
    </group>
  );
};

/** Ícone da cena extrudado em 3D, girando num pedestal. */
const Product: React.FC<{ style: StyleDefinition; s: number; icon?: string; t: number }> = ({ style, s, icon, t }) => {
  const p = style.palette;
  const bars = useMemo(() => {
    const path = iconPath(icon);
    const probe = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    return path.split(/(?=M)/).map((sub) => {
      probe.setAttribute('d', sub.trim());
      const len = probe.getTotalLength();
      const n = Math.max(2, Math.ceil(len / 3));
      const pts = Array.from({ length: n + 1 }, (_, i) => {
        const q = probe.getPointAtLength((len * i) / n);
        return new THREE.Vector3((q.x - 50) / 32, (50 - q.y) / 32, 0);
      });
      return new THREE.CatmullRomCurve3(pts, false, 'catmullrom', 0);
    });
  }, [icon]);
  return (
    <group>
      <mesh position={[0, -1.9, 0]}><cylinderGeometry args={[2.1, 2.3, 0.5, 40]} /><meshStandardMaterial color={p.surface} roughness={0.35} /></mesh>
      <mesh position={[0, -1.62, 0]}><cylinderGeometry args={[1.8, 1.8, 0.08, 40]} /><meshStandardMaterial color={p.accent} emissive={p.accent} emissiveIntensity={0.35} /></mesh>
      <group rotation={[0, Math.sin(s * 0.8) * 0.6, 0]} scale={popOut(t)} position={[0, 0.25 + Math.sin(s * 1.4) * 0.06, 0]}>
        {bars.map((curve, i) => <mesh key={i}><tubeGeometry args={[curve, 80, 0.13, 10, false]} /><meshStandardMaterial color={i % 2 ? p.accent2 : p.accent} roughness={0.22} metalness={0.15} /></mesh>)}
      </group>
    </group>
  );
};

const Points: React.FC<{ style: StyleDefinition; s: number }> = ({ style, s }) => {
  const p = style.palette;
  const geometry = useMemo(() => {
    const n = 26000;
    const pos = new Float32Array(n * 3);
    const col = new Float32Array(n * 3);
    const lo = new THREE.Color(p.accent);
    const hi = new THREE.Color(p.accent2);
    for (let i = 0; i < n; i += 1) {
      const x = (hash(i, 1) - 0.5) * 18;
      const z = (hash(i, 2) - 0.5) * 18;
      const cell = hash(Math.round(x / 2.2), Math.round(z / 2.2));
      const inBlock = Math.abs(x / 2.2 - Math.round(x / 2.2)) < 0.32 && Math.abs(z / 2.2 - Math.round(z / 2.2)) < 0.32;
      const h = inBlock && cell > 0.45 ? cell * 3.4 * (hash(i, 3) > 0.4 ? 1 : hash(i, 4)) : noise2D('chao', x * 0.2, z * 0.2) * 0.35;
      pos.set([x, h, z], i * 3);
      const c = lo.clone().lerp(hi, clamp01(h / 3));
      col.set([c.r, c.g, c.b], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('color', new THREE.BufferAttribute(col, 3));
    return g;
  }, [p]);
  return <points geometry={geometry} rotation={[0, s * 0.12, 0]}><pointsMaterial size={0.055} vertexColors sizeAttenuation /></points>;
};

/** Radar de painel do ps2: decorativo, sem dado do roteiro. */
const Radar: React.FC<{ x: number; y: number; r: number; s: number; style: StyleDefinition }> = ({ x, y, r, s, style }) => {
  const p = style.palette;
  return (
    <g transform={`translate(${x},${y})`}>
      <circle r={r} fill="#10141F" stroke="#000" strokeWidth={14} />
      <clipPath id="vf-radar"><circle r={r - 6} /></clipPath>
      <g clipPath="url(#vf-radar)" stroke="#8C93A8" strokeWidth={16} transform={`rotate(${Math.sin(s * 0.4) * 18})`}>
        {[-1.2, -0.4, 0.4, 1.2].map((k) => <path key={k} d={`M${k * r},${-2 * r} V${2 * r} M${-2 * r},${k * r + ((s * 14) % (0.8 * r))} H${2 * r}`} />)}
        <path d={`M0,${r} V${-r * 0.3} H${r}`} stroke={p.accent2} strokeWidth={11} fill="none" />
      </g>
      <path d="M0,-20 L14,16 L0,8 L-14,16 Z" fill="#fff" stroke="#000" strokeWidth={4} />
      <rect x={-13} y={-r - 15} width={26} height={30} fill="#000" />
      <text y={-r + 9} textAnchor="middle" fontSize={24} fontFamily="'VF Archivo Black'" fill="#fff">N</text>
    </g>
  );
};

/** Cenas Three.js leves em tempo real, com manchete e dados numa camada nítida por cima. */
export const WebGLEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, beats }) => {
  const { W, H, vertical, content: c } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const v = style.variant;
  const s = frame / fps + index * 1.7;
  const retro = style.edge === 'retro';
  const ps2 = v === 'street';
  // O desenho 3D em baixa resolução ampliado sem suavizar dá o pixel do console; o texto continua nítido.
  const down = retro ? 3 : style.edge === 'pixel' ? 2 : 1;
  const panelOn = data.kind !== 'icon';
  const walk = data.pose === 'walk' || data.pose === 'run' || (ps2 && !data.pose);
  const cheer = data.pose === 'celebrate' ? beats.build : 0;
  const push = lerp(1.08, 0.94, clamp01(frame / (fps * 6)));
  const orbit = Math.sin(s * 0.22) * 0.5;

  const cams: Record<string, { from: V3; look: V3; fov: number }> = {
    street: { from: [0.8 + orbit, 3 * push, -6.6 * push], look: [0, 1.9, 8], fov: vertical ? 62 : 48 },
    island: { from: [0, 5.2 * push, (vertical ? 17.5 : 13) * push], look: [0, 0.2, 0], fov: vertical ? 44 : 40 },
    room: { from: [0, 6.4 * push, (vertical ? 14.5 : 11.5) * push], look: [0, 0.9, 0], fov: vertical ? 42 : 40 },
    blocks: { from: [2 + orbit, 3.4 * push, -7.5 * push], look: [0, 1.7, 3], fov: vertical ? 60 : 46 },
    product: { from: [0, 1.2, (vertical ? 9.6 : 8) * (panelOn && vertical ? 1.45 : 1) * push], look: [0, -0.2, 0], fov: vertical ? 46 : 42 },
    points: { from: [0, 7 * push, 13 * push], look: [0, 0, 0], fov: vertical ? 58 : 46 },
  };
  const cam = cams[v] || cams.island;
  const shift: [number, number] = vertical ? [0, panelOn ? (ps2 || v === 'blocks' ? 0.2 : 0.12) : ps2 || v === 'blocks' ? 0.12 : 0.05] : [panelOn ? 0.2 : 0, panelOn ? 0.03 : ps2 || v === 'blocks' ? 0.14 : 0.02];
  const sky = ps2 ? mix(p.bg, p.accent2, 0.42) : p.bg;

  const ink = '#FFFFFF';
  const light = ['minimal', 'mono'].includes(style.caption) || v === 'product';
  const titleBox = { x: c.x + 10, y: c.y + 30, w: c.w - 20, h: vertical ? 190 : 150 };
  const fit = fitText(data.headline, style.fonts.heading, titleBox.w - 60, titleBox.h, vertical ? 84 : 80);
  const bannerH = fit.height + 44;
  const panel = vertical ? { x: c.x, y: c.y + c.h - 450, w: c.w, h: 450 } : { x: c.x + c.w * 0.46, y: c.y + 250, w: c.w * 0.54, h: c.h - 260 };
  const plate = light ? p.bg : p.surface;
  const panelInk = readable(p.ink, plate);
  const noteBox = panelOn
    ? { x: panel.x + 30, y: panel.y + panel.h - 96, w: panel.w - 60, h: 76 }
    : { x: c.x + (ps2 ? 250 : 40), y: c.y + c.h - 130, w: c.w - (ps2 ? 270 : 80), h: 110 };

  return (
    <>
      <div style={{ position: 'absolute', width: W / down, height: H / down, transform: `scale(${down})`, transformOrigin: '0 0', imageRendering: down > 1 ? 'pixelated' : 'auto' }}>
        <ThreeCanvas frameloop="never" width={W / down} height={H / down} dpr={1} gl={{ antialias: !retro, preserveDrawingBuffer: true }} camera={{ fov: cam.fov, near: 0.1, far: 170, position: cam.from }}>
          <color attach="background" args={[sky]} />
          {v === 'points' || v === 'product' ? null : <fog attach="fog" args={[sky, ps2 ? 14 : 22, ps2 ? 74 : 60]} />}
          <Camera {...cam} W={W} H={H} shift={shift} />
          <hemisphereLight args={['#ffffff', ps2 ? p.accent2 : '#8A8F9A', ps2 ? 1.5 : 1.9]} />
          <directionalLight position={ps2 ? [5, 8, -6] : [6, 11, v === 'blocks' ? -8 : 8]} intensity={ps2 ? 1.8 : 2.3} color={ps2 ? '#FFD9B0' : '#FFF6E8'} />
          <Retro.Provider value={retro}>
            {ps2 ? <Street style={style} s={s} walk={walk} cheer={cheer} /> : null}
            {v === 'island' ? <Island style={style} s={s} cheer={cheer} /> : null}
            {v === 'room' ? <Room style={style} s={s} cheer={cheer} /> : null}
            {v === 'blocks' ? <Blocks style={style} s={s} walk={walk} cheer={cheer} /> : null}
            {v === 'product' ? <Product style={style} s={s} icon={data.icon} t={beats.build} /> : null}
            {v === 'points' ? <Points style={style} s={s} /> : null}
          </Retro.Provider>
          <DrawOnce />
        </ThreeCanvas>
      </div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
        <defs>
          <EdgeFilter id="vf-hud" edge="clean" W={W} H={H} shadow tight />
          <linearGradient id="vf-top" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#000" stopOpacity={light ? 0 : 0.35} /><stop offset="1" stopColor="#000" stopOpacity={0} /></linearGradient>
        </defs>
        <rect width={W} height={H * 0.34} fill="url(#vf-top)" />
        <g opacity={beats.hook}>
          {ps2 ? (
            <>
              <path d={rectPath(0, titleBox.y, W * popOut(beats.hook), bannerH)} fill="#05040F" opacity={0.82} />
              <path d={`M0,${titleBox.y} H${W} M0,${titleBox.y + bannerH} H${W}`} stroke={p.accent} strokeWidth={6} />
              {[0, 1, 2, 3, 4].map((i) => (
                <path key={i} transform={`translate(${(vertical ? c.x + c.w - 250 : c.x + c.w - 260) + i * 50},${titleBox.y - 62}) scale(0.44)`} d={iconPath('star')} fill={progress(beats.build, i * 0.15, i * 0.15 + 0.2) > 0.5 ? p.accent : '#2A2740'} stroke="#000" strokeWidth={9} />
              ))}
            </>
          ) : null}
          <SvgText
            text={data.headline} box={{ x: titleBox.x + 30, y: titleBox.y + 22, w: titleBox.w - 60, h: titleBox.h }} family={style.fonts.heading} maxSize={fit.size} color={light ? readable(p.ink, p.bg) : ink}
            align="center" highlight={data.highlights} highlightColor={light ? readable(p.accent, p.bg, 3) : readable(p.accent, '#141414')} reveal={beats.title}
            stroke={light ? p.bg : '#101018'} strokeWidth={fit.size * 0.2}
          />
        </g>
        {ps2 && !panelOn ? <Radar x={c.x + 116} y={c.y + c.h - 118} r={104} s={s} style={style} /> : null}
        {panelOn ? (
          <g opacity={beats.hook} transform={`translate(0 ${(1 - popOut(progress(beats.build, 0, 0.2))) * 60})`}>
            <path filter="url(#vf-hud)" d={rectPath(panel.x, panel.y, panel.w, panel.h, ps2 ? 0 : 26)} fill={plate} opacity={0.93} stroke={ps2 ? p.accent : 'none'} strokeWidth={5} />
            <SceneVisual data={data} box={inset({ ...panel, h: panel.h - (data.callout ? 90 : 0) }, 40, 28)} t={beats.build} pulse={beats.emphasis} look={{ style, on: plate, sketch: 0, stroke: 7, seed: index * 3 + 2 }} />
          </g>
        ) : null}
        {data.callout ? (
          <g opacity={beats.payoff}>
            {panelOn ? null : <path filter="url(#vf-hud)" d={rectPath(noteBox.x, noteBox.y, noteBox.w, noteBox.h, ps2 ? 0 : 22)} fill={plate} opacity={0.93} stroke={ps2 ? p.accent2 : 'none'} strokeWidth={5} />}
            <SvgText text={data.callout} box={inset(noteBox, 22, 8)} family={style.fonts.body} maxSize={44} color={panelInk} align="center" valign="middle" />
          </g>
        ) : null}
      </svg>
    </>
  );
};
