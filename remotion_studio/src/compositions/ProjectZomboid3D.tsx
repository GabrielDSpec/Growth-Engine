import React, { useMemo } from 'react';
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { ThreeCanvas } from '@remotion/three';
import { useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { ScreenShaderOverlay, getPosterizedFrame } from '../shaders/ScreenShaderOverlay';
import { ThreePostShaderPass } from '../shaders/ThreePostShaderPass';
import { GlbModel3D } from '../components/GlbModel3D';
import type { ChartItem, SceneItem, VideoProps } from '../types';

type CanonicalMoodle =
  | 'panic'
  | 'hunger'
  | 'bleeding'
  | 'infected'
  | 'exhausted'
  | 'heavy_load';

type DemoMode = 'sprint_danger' | 'walk_safe' | 'chart' | 'alert_combat';

interface MoodleMeta {
  key: CanonicalMoodle;
  label: string;
  bg: string;
  ring: string;
}

const MOODLE_CATALOG: Record<CanonicalMoodle, MoodleMeta> = {
  panic: { key: 'panic', label: 'PÂNICO', bg: '#7F1D1D', ring: '#EF4444' },
  hunger: { key: 'hunger', label: 'FOME', bg: '#78350F', ring: '#F59E0B' },
  bleeding: { key: 'bleeding', label: 'SANGRAMENTO', bg: '#881337', ring: '#FB7185' },
  infected: { key: 'infected', label: 'INFECÇÃO', bg: '#14532D', ring: '#84CC16' },
  exhausted: { key: 'exhausted', label: 'EXAUSTÃO', bg: '#1E3A5F', ring: '#38BDF8' },
  heavy_load: { key: 'heavy_load', label: 'SOBRECARGA', bg: '#4C1D95', ring: '#C084FC' },
};

function normalizeMoodle(raw: string): CanonicalMoodle | null {
  const key = String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  if (key.includes('panic')) return 'panic';
  if (key.includes('fome') || key.includes('hung')) return 'hunger';
  if (key.includes('sangr') || key.includes('bleed')) return 'bleeding';
  if (key.includes('infec') || key.includes('zumb')) return 'infected';
  if (key.includes('exaust') || key.includes('exhaust') || key.includes('cans') || key.includes('tired')) return 'exhausted';
  if (key.includes('sobrec') || key.includes('peso') || key.includes('heavy')) return 'heavy_load';
  return null;
}

function resolveDemoMode(
  scene: SceneItem | undefined,
  moodles: CanonicalMoodle[],
  chartData: ChartItem[]
): DemoMode {
  if (chartData.length > 0 || scene?.visual_type === 'chart') return 'chart';
  const combined = `${scene?.headline || ''} ${scene?.narration || ''}`
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  if (
    scene?.visual_type === 'alert' ||
    moodles.includes('bleeding') ||
    moodles.includes('infected') ||
    combined.includes('dano') ||
    combined.includes('morte') ||
    combined.includes('combate')
  ) {
    return 'alert_combat';
  }
  if (
    (combined.includes('andar') || combined.includes('caminh') || combined.includes('calma') || combined.includes('emergencia')) &&
    !moodles.includes('panic') &&
    !moodles.includes('exhausted')
  ) {
    return 'walk_safe';
  }
  if (moodles.includes('panic') || moodles.includes('exhausted') || combined.includes('shift') || combined.includes('corr')) {
    return 'sprint_danger';
  }
  return 'walk_safe';
}

const MoodleSvgIcon: React.FC<{ moodle: CanonicalMoodle }> = ({ moodle }) => {
  const stroke = '#F8FAFC';
  switch (moodle) {
    case 'panic':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <path d="M16 5L28 26H4L16 5Z" stroke={stroke} strokeWidth="2.4" strokeLinejoin="round" />
          <path d="M16 12V19" stroke={stroke} strokeWidth="2.6" strokeLinecap="round" />
          <circle cx="16" cy="22.8" r="1.5" fill={stroke} />
        </svg>
      );
    case 'hunger':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <path d="M10 6V16M13 6V16M11.5 16V26" stroke={stroke} strokeWidth="2.2" strokeLinecap="round" />
          <path d="M21 6C23.5 8.5 23.5 13 21 15.5V26" stroke={stroke} strokeWidth="2.2" strokeLinecap="round" />
        </svg>
      );
    case 'bleeding':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <path
            d="M16 5C16 5 8 14.5 8 20A8 8 0 0 0 24 20C24 14.5 16 5 16 5Z"
            fill="#FDA4AF"
            stroke={stroke}
            strokeWidth="2.2"
          />
        </svg>
      );
    case 'infected':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <circle cx="16" cy="16" r="4" stroke={stroke} strokeWidth="2.2" />
          <circle cx="16" cy="8.5" r="3" stroke={stroke} strokeWidth="2" />
          <circle cx="9.5" cy="20.5" r="3" stroke={stroke} strokeWidth="2" />
          <circle cx="22.5" cy="20.5" r="3" stroke={stroke} strokeWidth="2" />
        </svg>
      );
    case 'exhausted':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <path d="M18 5L9 18H16L14 27L23 14H16L18 5Z" stroke={stroke} strokeWidth="2.2" strokeLinejoin="round" />
        </svg>
      );
    case 'heavy_load':
      return (
        <svg viewBox="0 0 32 32" width="28" height="28" fill="none">
          <path d="M11 11V9A5 5 0 0 1 21 9V11" stroke={stroke} strokeWidth="2.2" />
          <path d="M7 11H25L27 25H5L7 11Z" stroke={stroke} strokeWidth="2.2" strokeLinejoin="round" />
        </svg>
      );
  }
};

const IsometricCameraRig: React.FC<{
  frame: number;
  sceneLocalFrame: number;
  sceneDuration: number;
  cameraPreset: string;
  isVertical: boolean;
  cameraShake: number;
}> = ({ frame, sceneLocalFrame, sceneDuration, cameraPreset, isVertical, cameraShake }) => {
  const { camera } = useThree();
  const t = Math.min(1, Math.max(0, sceneLocalFrame / Math.max(1, sceneDuration)));
  const smoothT = t * t * (3 - 2 * t);

  const baseZoom = isVertical ? 54 : 68;
  let angle = Math.PI / 4 + Math.sin(frame * 0.014) * 0.08;
  const radius = 17.5;
  let elevation = 13.8;
  let zoom = baseZoom;
  let targetX = 0;
  let targetZ = 0;

  if (cameraPreset === 'orbit') {
    angle = Math.PI / 4 + interpolate(smoothT, [0, 1], [-0.3, 0.34], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    zoom = baseZoom * 1.05;
  } else if (cameraPreset === 'zoom_in') {
    zoom = interpolate(smoothT, [0, 1], [baseZoom * 0.94, baseZoom * 1.24], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'pan_left') {
    targetX = interpolate(smoothT, [0, 1], [2.0, -2.0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'pan_right') {
    targetX = interpolate(smoothT, [0, 1], [-2.0, 2.0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'dramatic') {
    angle = Math.PI / 4 + interpolate(smoothT, [0, 1], [0.22, -0.18], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    elevation = interpolate(smoothT, [0, 1], [15.5, 11.2], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    zoom = interpolate(smoothT, [0, 1], [baseZoom * 0.96, baseZoom * 1.18], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  }

  const shakeX = cameraShake > 0 ? Math.sin(frame * 1.7) * cameraShake * 0.3 : 0;
  const shakeY = cameraShake > 0 ? Math.cos(frame * 2.1) * cameraShake * 0.22 : 0;

  camera.position.set(
    targetX + Math.cos(angle) * radius + shakeX,
    elevation + shakeY,
    targetZ + Math.sin(angle) * radius
  );
  if (camera instanceof THREE.OrthographicCamera) {
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
  }
  camera.lookAt(targetX, 1.0, targetZ);

  return null;
};

interface RainDrop {
  x: number;
  z: number;
  offset: number;
  speed: number;
  length: number;
}

const RainField: React.FC<{ frame: number }> = ({ frame }) => {
  const drops = useMemo<RainDrop[]>(() => {
    const items: RainDrop[] = [];
    for (let i = 0; i < 95; i++) {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const s2 = Math.sin(i * 78.233) * 24634.6345;
      const s3 = Math.sin(i * 39.425) * 19191.1234;
      const f1 = s1 - Math.floor(s1);
      const f2 = s2 - Math.floor(s2);
      const f3 = s3 - Math.floor(s3);
      items.push({
        x: (f1 - 0.5) * 22,
        z: (f2 - 0.5) * 22,
        offset: f3 * 14,
        speed: 0.3 + f3 * 0.22,
        length: 0.5 + f1 * 0.4,
      });
    }
    return items;
  }, []);

  return (
    <group>
      {drops.map((drop, idx) => {
        const y = 11.5 - ((frame * drop.speed + drop.offset) % 12.5);
        return (
          <mesh key={idx} position={[drop.x, y, drop.z]} rotation={[0, 0, -0.08]}>
            <boxGeometry args={[0.025, drop.length, 0.025]} />
            <meshBasicMaterial color="#93C5FD" transparent opacity={0.28} />
          </mesh>
        );
      })}
    </group>
  );
};

/** Personagem 3D estilizado (Sobrevivente com mochila + cone de lanterna) */
const SurvivorAgent3D: React.FC<{
  x: number;
  z: number;
  facingAngle: number;
  stridePhase: number;
  isSprinting: boolean;
  accentColor: string;
}> = ({ x, z, facingAngle, stridePhase, isSprinting, accentColor }) => {
  const legSwing = Math.sin(stridePhase) * (isSprinting ? 0.55 : 0.32);
  const bob = Math.abs(Math.sin(stridePhase)) * (isSprinting ? 0.12 : 0.05);
  const ringColor = isSprinting ? '#EF4444' : accentColor;

  return (
    <group position={[x, 0, z]} rotation={[0, facingAngle, 0]}>
      {/* Base tática sob os pés */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.05, 0]}>
        <ringGeometry args={[0.55, 0.72, 28]} />
        <meshBasicMaterial color={ringColor} transparent opacity={0.85} side={THREE.DoubleSide} />
      </mesh>

      {/* Cone de luz da lanterna no chão */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.045, 2.3]}>
        <circleGeometry args={[2.1, 20, Math.PI * 0.32, Math.PI * 0.36]} />
        <meshBasicMaterial color="#FEF08A" transparent opacity={0.22} side={THREE.DoubleSide} />
      </mesh>

      <group position={[0, bob, 0]}>
        {/* Pernas */}
        <mesh position={[-0.14, 0.42, 0]} rotation={[legSwing, 0, 0]}>
          <boxGeometry args={[0.18, 0.72, 0.2]} />
          <meshStandardMaterial color="#3B556E" roughness={0.75} />
        </mesh>
        <mesh position={[0.14, 0.42, 0]} rotation={[-legSwing, 0, 0]}>
          <boxGeometry args={[0.18, 0.72, 0.2]} />
          <meshStandardMaterial color="#3B556E" roughness={0.75} />
        </mesh>
        {/* Tronco (jaqueta tática) */}
        <mesh position={[0, 1.08, 0]}>
          <boxGeometry args={[0.52, 0.68, 0.32]} />
          <meshStandardMaterial color={isSprinting ? '#38BDF8' : '#4ADE80'} roughness={0.55} />
        </mesh>
        {/* Mochila de sobrevivência */}
        <mesh position={[0, 1.08, -0.24]}>
          <boxGeometry args={[0.38, 0.52, 0.2]} />
          <meshStandardMaterial color="#A16207" roughness={0.8} />
        </mesh>
        {/* Braços */}
        <mesh position={[-0.35, 1.04, 0]} rotation={[-legSwing * 0.9, 0, 0]}>
          <boxGeometry args={[0.16, 0.58, 0.16]} />
          <meshStandardMaterial color="#2563EB" roughness={0.65} />
        </mesh>
        <mesh position={[0.35, 1.04, 0.12]} rotation={[-0.7, 0, 0]}>
          <boxGeometry args={[0.16, 0.58, 0.16]} />
          <meshStandardMaterial color="#2563EB" roughness={0.65} />
        </mesh>
        {/* Cabeça */}
        <mesh position={[0, 1.62, 0]}>
          <boxGeometry args={[0.36, 0.36, 0.36]} />
          <meshStandardMaterial color="#F1C27D" roughness={0.6} />
        </mesh>
        {/* Boné / Capacete tático */}
        <mesh position={[0, 1.82, 0.03]}>
          <boxGeometry args={[0.39, 0.12, 0.42]} />
          <meshStandardMaterial color="#1E293B" roughness={0.6} />
        </mesh>
      </group>
    </group>
  );
};

/** Zumbi 3D animado com braços estendidos e olhos brilhantes */
const ZombieAgent3D: React.FC<{
  x: number;
  z: number;
  facingAngle: number;
  phase: number;
  alerted: boolean;
}> = ({ x, z, facingAngle, phase, alerted }) => {
  const sway = Math.sin(phase) * 0.22;
  const step = Math.sin(phase * 1.1) * 0.34;
  return (
    <group position={[x, 0, z]} rotation={[0, facingAngle, 0]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.045, 0]}>
        <ringGeometry args={[0.42, 0.54, 20]} />
        <meshBasicMaterial
          color={alerted ? '#EF4444' : '#F59E0B'}
          transparent
          opacity={alerted ? 0.72 : 0.38}
          side={THREE.DoubleSide}
        />
      </mesh>
      <group rotation={[0.12, 0, sway * 0.3]}>
        <mesh position={[-0.13, 0.38, 0]} rotation={[step, 0, 0]}>
          <boxGeometry args={[0.16, 0.66, 0.18]} />
          <meshStandardMaterial color="#374151" roughness={0.9} />
        </mesh>
        <mesh position={[0.13, 0.38, 0]} rotation={[-step, 0, 0]}>
          <boxGeometry args={[0.16, 0.66, 0.18]} />
          <meshStandardMaterial color="#374151" roughness={0.9} />
        </mesh>
        <mesh position={[0, 1.0, 0]}>
          <boxGeometry args={[0.48, 0.64, 0.28]} />
          <meshStandardMaterial color={alerted ? '#7F1D1D' : '#4B5563'} roughness={0.85} />
        </mesh>
        {/* Braços estendidos para frente */}
        <mesh position={[-0.31, 1.12, 0.26]} rotation={[1.35 + sway * 0.25, 0, 0]}>
          <boxGeometry args={[0.14, 0.54, 0.14]} />
          <meshStandardMaterial color="#65A30D" roughness={0.8} />
        </mesh>
        <mesh position={[0.31, 1.12, 0.26]} rotation={[1.35 - sway * 0.25, 0, 0]}>
          <boxGeometry args={[0.14, 0.54, 0.14]} />
          <meshStandardMaterial color="#65A30D" roughness={0.8} />
        </mesh>
        {/* Cabeça */}
        <mesh position={[0, 1.52, 0.04]}>
          <boxGeometry args={[0.34, 0.34, 0.34]} />
          <meshStandardMaterial color="#84CC16" roughness={0.75} />
        </mesh>
        {/* Olhos brilhantes */}
        <mesh position={[-0.08, 1.55, 0.22]}>
          <boxGeometry args={[0.07, 0.05, 0.03]} />
          <meshBasicMaterial color={alerted ? '#FF2E2E' : '#FDE047'} />
        </mesh>
        <mesh position={[0.08, 1.55, 0.22]}>
          <boxGeometry args={[0.07, 0.05, 0.03]} />
          <meshBasicMaterial color={alerted ? '#FF2E2E' : '#FDE047'} />
        </mesh>
      </group>
    </group>
  );
};

/** Carro abandonado com pisca-alerta animado */
const AbandonedCar3D: React.FC<{ frame: number; position: [number, number, number]; rotationY?: number }> = ({
  frame,
  position,
  rotationY = 0,
}) => {
  const hazardOn = Math.floor(frame / 12) % 2 === 0;
  return (
    <group position={position} rotation={[0, rotationY, 0]}>
      {/* Chassi */}
      <mesh position={[0, 0.52, 0]}>
        <boxGeometry args={[1.7, 0.62, 3.5]} />
        <meshStandardMaterial color="#3B5B6D" roughness={0.6} metalness={0.35} />
      </mesh>
      {/* Cabine */}
      <mesh position={[0, 1.05, -0.15]}>
        <boxGeometry args={[1.48, 0.52, 1.75]} />
        <meshStandardMaterial color="#273D4A" roughness={0.5} metalness={0.3} />
      </mesh>
      {/* Para-brisa */}
      <mesh position={[0, 1.04, 0.74]}>
        <planeGeometry args={[1.3, 0.38]} />
        <meshStandardMaterial color="#64748B" roughness={0.2} metalness={0.6} />
      </mesh>
      {/* Rodas */}
      {[
        [-0.86, 0.3, 1.05],
        [0.86, 0.3, 1.05],
        [-0.86, 0.3, -1.05],
        [0.86, 0.3, -1.05],
      ].map((p, idx) => (
        <mesh key={idx} position={p as [number, number, number]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.3, 0.3, 0.24, 12]} />
          <meshStandardMaterial color="#111827" roughness={0.95} />
        </mesh>
      ))}
      {/* Pisca-alerta âmbar pulsante */}
      <mesh position={[-0.64, 0.56, 1.77]}>
        <boxGeometry args={[0.26, 0.16, 0.05]} />
        <meshBasicMaterial color={hazardOn ? '#F59E0B' : '#451A03'} />
      </mesh>
      <mesh position={[0.64, 0.56, 1.77]}>
        <boxGeometry args={[0.26, 0.16, 0.05]} />
        <meshBasicMaterial color={hazardOn ? '#F59E0B' : '#451A03'} />
      </mesh>
      {/* Lanternas traseiras vermelhas */}
      <mesh position={[-0.64, 0.56, -1.77]}>
        <boxGeometry args={[0.3, 0.14, 0.05]} />
        <meshBasicMaterial color="#DC2626" />
      </mesh>
      <mesh position={[0.64, 0.56, -1.77]}>
        <boxGeometry args={[0.3, 0.14, 0.05]} />
        <meshBasicMaterial color="#DC2626" />
      </mesh>
    </group>
  );
};

const SafehouseDiorama: React.FC<{
  frame: number;
  fps: number;
  sceneLocalFrame: number;
  sceneDuration: number;
  chartData: ChartItem[];
  accentColor: string;
  demoMode: DemoMode;
  models3d?: Record<string, string>;
}> = ({ frame, fps, sceneLocalFrame, sceneDuration, chartData, accentColor, demoMode, models3d }) => {
  const pulse = 1 + Math.sin(frame * 0.14) * 0.12;
  const progress = Math.min(1, Math.max(0, sceneLocalFrame / Math.max(1, sceneDuration)));

  // Ondas de som: gigantes e rápidas ao correr/alerta; compactas e verdes ao andar
  const isDanger = demoMode === 'sprint_danger' || demoMode === 'alert_combat';
  const waveSpeed = isDanger ? 38 : 75;
  const ringExpand1 = ((frame % waveSpeed) / waveSpeed) * (isDanger ? 7.2 : 2.6) + 0.8;
  const ringOpacity1 = Math.max(0, (isDanger ? 0.75 : 0.45) * (1 - (frame % waveSpeed) / waveSpeed));
  const ringExpand2 = (((frame + waveSpeed / 2) % waveSpeed) / waveSpeed) * (isDanger ? 7.2 : 2.6) + 0.8;
  const ringOpacity2 = Math.max(0, (isDanger ? 0.65 : 0.35) * (1 - ((frame + waveSpeed / 2) % waveSpeed) / waveSpeed));

  // Movimento demonstrativo do sobrevivente + horda de zumbis
  const survX =
    demoMode === 'chart'
      ? -3.4
      : demoMode === 'walk_safe'
        ? interpolate(progress, [0, 1], [-3.2, 3.6], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
        : Math.sin(sceneLocalFrame * 0.055) * 2.2;
  const survZ =
    demoMode === 'chart'
      ? 2.6
      : demoMode === 'walk_safe'
        ? 0.4
        : Math.cos(sceneLocalFrame * 0.045) * 1.4;
  const survFacing =
    demoMode === 'walk_safe'
      ? Math.PI / 2
      : Math.atan2(Math.cos(sceneLocalFrame * 0.055) * 2.2, -Math.sin(sceneLocalFrame * 0.045) * 1.4);

  const zombies = useMemo(() => {
    const baseOffsets = [
      { bx: -5.4, bz: -1.1, spd: 0.7 },
      { bx: -4.8, bz: 1.5, spd: 0.85 },
      { bx: -3.9, bz: -2.2, spd: 0.65 },
      { bx: 4.5, bz: -3.2, spd: 0.9 },
      { bx: 4.8, bz: 2.9, spd: 0.78 },
    ];
    return baseOffsets.map((z, idx) => {
      if (demoMode === 'walk_safe') {
        // Zumbis ficam atrás do sobrevivente — demonstrando que andar já é mais rápido
        const zx = z.bx + progress * 4.4 * z.spd;
        const zz = z.bz + Math.sin(frame * 0.06 + idx) * 0.25;
        return { x: Math.min(survX - 1.9 - (idx % 3) * 0.8, zx), z: zz, angle: Math.PI / 2, alerted: false };
      }
      // Em corrida/alerta: horda converge rapidamente em direção ao sobrevivente
      const pull = demoMode === 'chart' ? 0.22 : interpolate(progress, [0, 1], [0.12, 0.72], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
      const zx = z.bx + (survX - z.bx) * pull;
      const zz = z.bz + (survZ - z.bz) * pull;
      const angle = Math.atan2(survX - zx, survZ - zz);
      return { x: zx, z: zz, angle, alerted: isDanger };
    });
  }, [demoMode, frame, isDanger, progress, survX, survZ]);

  const buildings = useMemo(
    () => [
      { pos: [-6.4, 2.0, -6.0] as [number, number, number], size: [3.8, 4.0, 3.6] as [number, number, number], color: '#3B4C59', roof: '#24313B', lit: true, boarded: true },
      { pos: [6.2, 2.5, -6.2] as [number, number, number], size: [4.0, 5.0, 3.6] as [number, number, number], color: '#334552', roof: '#1F2C36', lit: true, boarded: false },
      { pos: [-6.6, 1.5, 5.8] as [number, number, number], size: [3.4, 3.0, 3.4] as [number, number, number], color: '#45514A', roof: '#27312C', lit: true, boarded: true },
      { pos: [6.4, 1.8, 6.0] as [number, number, number], size: [3.6, 3.6, 3.2] as [number, number, number], color: '#394846', roof: '#232F2D', lit: true, boarded: true },
    ],
    []
  );

  const maxVal = Math.max(
    1,
    ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0)))
  );

  return (
    <group>
      {/* Terreno / Gramado urbano escuro visível */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.04, 0]}>
        <planeGeometry args={[54, 54]} />
        <meshStandardMaterial color="#1E2D26" roughness={0.95} metalness={0.04} />
      </mesh>

      {/* Calçadas de concreto nos 4 quarteirões */}
      {[
        [-6.5, -6.5],
        [6.5, -6.5],
        [-6.5, 6.5],
        [6.5, 6.5],
      ].map(([cx, cz], idx) => (
        <mesh key={`sw-${idx}`} position={[cx, 0.04, cz]}>
          <boxGeometry args={[7.4, 0.1, 7.4]} />
          <meshStandardMaterial color="#445058" roughness={0.9} />
        </mesh>
      ))}

      {/* Cruzamento de asfalto */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01, 0]}>
        <planeGeometry args={[5.4, 42]} />
        <meshStandardMaterial color="#273038" roughness={0.88} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.012, 0]}>
        <planeGeometry args={[42, 5.4]} />
        <meshStandardMaterial color="#273038" roughness={0.88} />
      </mesh>

      {/* Faixas amarelas tracejadas na avenida */}
      {[-11, -7.5, -4.5, 4.5, 7.5, 11].map((offset, idx) => (
        <React.Fragment key={`lane-${idx}`}>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[offset, 0.025, 0]}>
            <planeGeometry args={[1.5, 0.16]} />
            <meshBasicMaterial color="#EAB308" transparent opacity={0.78} />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.025, offset]}>
            <planeGeometry args={[0.16, 1.5]} />
            <meshBasicMaterial color="#EAB308" transparent opacity={0.78} />
          </mesh>
        </React.Fragment>
      ))}

      {/* Faixa de pedestre */}
      {[-1.8, -0.9, 0, 0.9, 1.8].map((s, idx) => (
        <mesh key={`cw-${idx}`} rotation={[-Math.PI / 2, 0, 0]} position={[3.1, 0.024, s]}>
          <planeGeometry args={[0.9, 0.36]} />
          <meshBasicMaterial color="#CBD5E1" transparent opacity={0.52} />
        </mesh>
      ))}

      {/* Grade isométrica tática sutil */}
      <gridHelper args={[34, 34, '#3D6352', '#263B33']} position={[0, 0.02, 0]} />

      {/* Ondas de som / raio de detecção ao redor do sobrevivente */}
      <group position={[survX, 0, survZ]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.04, 0]}>
          <ringGeometry args={[Math.max(0.1, ringExpand1 - 0.16), ringExpand1, 48]} />
          <meshBasicMaterial
            color={isDanger ? '#EF4444' : accentColor}
            transparent
            opacity={ringOpacity1}
            side={THREE.DoubleSide}
          />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.038, 0]}>
          <ringGeometry args={[Math.max(0.1, ringExpand2 - 0.14), ringExpand2, 48]} />
          <meshBasicMaterial
            color={isDanger ? '#F97316' : '#38BDF8'}
            transparent
            opacity={ringOpacity2}
            side={THREE.DoubleSide}
          />
        </mesh>
      </group>

      {/* Prédios da Safehouse com tábuas barricadas e janelas iluminadas */}
      {buildings.map((b, idx) => (
        <group key={idx} position={b.pos}>
          <mesh>
            <boxGeometry args={b.size} />
            <meshStandardMaterial color={b.color} roughness={0.8} metalness={0.08} />
          </mesh>
          {/* Telhado / Platibanda */}
          <mesh position={[0, b.size[1] / 2 + 0.12, 0]}>
            <boxGeometry args={[b.size[0] + 0.24, 0.24, b.size[2] + 0.24]} />
            <meshStandardMaterial color={b.roof} roughness={0.75} />
          </mesh>
          {/* Janelas iluminadas */}
          {b.lit ? (
            <>
              <mesh position={[-0.7, 0.35, b.size[2] / 2 + 0.03]}>
                <planeGeometry args={[0.85, 0.65]} />
                <meshBasicMaterial color="#FBBF24" />
              </mesh>
              <mesh position={[0.7, 0.35, b.size[2] / 2 + 0.03]}>
                <planeGeometry args={[0.85, 0.65]} />
                <meshBasicMaterial color="#FDE68A" />
              </mesh>
              <mesh position={[b.size[0] / 2 + 0.03, 0.35, 0]} rotation={[0, Math.PI / 2, 0]}>
                <planeGeometry args={[1.0, 0.65]} />
                <meshBasicMaterial color="#F59E0B" />
              </mesh>
            </>
          ) : null}
          {/* Tábuas de madeira barricando a entrada */}
          {b.boarded ? (
            <>
              <mesh position={[0, -0.75, b.size[2] / 2 + 0.05]} rotation={[0, 0, 0.06]}>
                <boxGeometry args={[1.5, 0.18, 0.08]} />
                <meshStandardMaterial color="#B45309" roughness={0.9} />
              </mesh>
              <mesh position={[0, -1.05, b.size[2] / 2 + 0.05]} rotation={[0, 0, -0.05]}>
                <boxGeometry args={[1.5, 0.18, 0.08]} />
                <meshStandardMaterial color="#92400E" roughness={0.9} />
              </mesh>
            </>
          ) : null}
        </group>
      ))}

      {/* Carro abandonado (usa .glb real se houver na biblioteca 3D) */}
      {models3d?.vehicle ? (
        <GlbModel3D
          src={models3d.vehicle}
          position={[4.0, 0, -1.35]}
          rotation={[0, -0.38, 0]}
          targetHeight={1.65}
          frame={frame}
          fps={fps}
        />
      ) : (
        <AbandonedCar3D frame={frame} position={[4.0, 0, -1.35]} rotationY={-0.38} />
      )}

      {/* Caixas de suprimentos & barricada de rua */}
      <group position={[-3.8, 0, 3.6]}>
        <mesh position={[0, 0.45, 0]}>
          <boxGeometry args={[0.9, 0.9, 0.9]} />
          <meshStandardMaterial color="#9A6B32" roughness={0.85} />
        </mesh>
        <mesh position={[0.82, 0.35, 0.25]} rotation={[0, 0.3, 0]}>
          <boxGeometry args={[0.7, 0.7, 0.7]} />
          <meshStandardMaterial color="#7C5324" roughness={0.85} />
        </mesh>
      </group>

      {/* Poste central com luz âmbar e poça de luz no asfalto */}
      <group position={[-3.1, 0, -3.1]}>
        <mesh position={[0, 2.3, 0]}>
          <cylinderGeometry args={[0.09, 0.12, 4.6, 8]} />
          <meshStandardMaterial color="#64748B" metalness={0.45} roughness={0.45} />
        </mesh>
        <mesh position={[0.5, 4.5, 0]}>
          <boxGeometry args={[1.0, 0.14, 0.28]} />
          <meshStandardMaterial color="#94A3B8" />
        </mesh>
        <mesh position={[0.85, 4.38, 0]}>
          <sphereGeometry args={[0.18 * pulse * 0.85, 12, 12]} />
          <meshBasicMaterial color="#FEF08A" />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0.85, 0.03, 0]}>
          <circleGeometry args={[3.2, 28]} />
          <meshBasicMaterial color="#F59E0B" transparent opacity={0.14} />
        </mesh>
        <pointLight position={[0.85, 4.1, 0]} color="#FBBF24" intensity={24} distance={20} decay={1.4} />
      </group>

      {/* Agentes 3D demonstrativos (usa modelos .glb reais da biblioteca 3D se cadastrados) */}
      {models3d?.survivor ? (
        <GlbModel3D
          src={models3d.survivor}
          position={[survX, 0, survZ]}
          rotation={[0, survFacing, 0]}
          targetHeight={1.95}
          frame={frame}
          fps={fps}
          animationSpeed={isDanger ? 1.55 : 0.95}
        />
      ) : (
        <SurvivorAgent3D
          x={survX}
          z={survZ}
          facingAngle={survFacing}
          stridePhase={frame * (isDanger ? 0.42 : 0.2)}
          isSprinting={isDanger}
          accentColor={accentColor}
        />
      )}
      {zombies.map((z, idx) =>
        models3d?.zombie ? (
          <GlbModel3D
            key={`z-${idx}`}
            src={models3d.zombie}
            position={[z.x, 0, z.z]}
            rotation={[0, z.angle, 0]}
            targetHeight={1.88}
            frame={frame + idx * 14}
            fps={fps}
            animationSpeed={z.alerted ? 1.35 : 0.8}
          />
        ) : (
          <ZombieAgent3D
            key={`z-${idx}`}
            x={z.x}
            z={z.z}
            facingAngle={z.angle}
            phase={frame * (z.alerted ? 0.24 : 0.14) + idx * 1.3}
            alerted={z.alerted}
          />
        )
      )}

      {/* Gráficos 3D emergindo do chão quando a cena traz chart_data */}
      {chartData.length > 0 ? (
        <group position={[0.6, 0, -0.2]}>
          {/* Plataforma tática iluminada */}
          <mesh position={[0, 0.08, 0]}>
            <boxGeometry args={[Math.min(5, chartData.length) * 1.55 + 0.9, 0.16, 2.2]} />
            <meshStandardMaterial color="#1E293B" roughness={0.5} metalness={0.25} />
          </mesh>
          {chartData.slice(0, 5).map((item, idx) => {
            const count = Math.min(5, chartData.length);
            const spacing = 1.5;
            const xPos = (idx - (count - 1) / 2) * spacing;
            const grow = spring({
              frame: Math.max(0, sceneLocalFrame - 4 - idx * 4),
              fps,
              config: { damping: 14, stiffness: 130 },
            });
            const targetHeight = Math.max(0.55, (Number(item.value || 0) / maxVal) * 4.8);
            const h = Math.max(0.08, targetHeight * grow);
            const paletteCycle = [accentColor, '#F59E0B', '#F97316', '#EF4444', '#38BDF8'];
            const barColor = item.color || paletteCycle[idx % paletteCycle.length];

            return (
              <group key={`${item.label}-${idx}`} position={[xPos, 0.16, 0]}>
                <mesh position={[0, h / 2, 0]}>
                  <boxGeometry args={[0.92, h, 0.92]} />
                  <meshStandardMaterial
                    color={barColor}
                    emissive={barColor}
                    emissiveIntensity={0.42}
                    roughness={0.28}
                    metalness={0.2}
                  />
                </mesh>
                <mesh position={[0, h + 0.06, 0]}>
                  <boxGeometry args={[0.98, 0.1, 0.98]} />
                  <meshBasicMaterial color="#FFFFFF" />
                </mesh>
              </group>
            );
          })}
        </group>
      ) : null}

      <RainField frame={frame} />
    </group>
  );
};

export const ProjectZomboid3D: React.FC<VideoProps> = ({
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
  sceneVideoMap,
  models3d,
  cleanBackgroundOnly,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isVertical = aspectRatio === '9:16' || videoFormat === 'short_9_16';

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cameraShake = visualPreset?.motion?.cameraShake || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 0;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const accentColor = visualPreset?.palette?.accent || '#B7F34D';
  const fogColor = visualPreset?.palette?.fog || '#162229';
  const bgColor = visualPreset?.palette?.bg || '#111A20';
  const headingFont = visualPreset?.typography?.headingFont || 'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';

  const safeScenes = scenes && scenes.length > 0 ? scenes : [];
  const activeSceneIndex = Math.max(
    0,
    safeScenes.findIndex(
      (s) => rawFrame >= s.start_frame && rawFrame < s.start_frame + s.duration_frames
    )
  );
  const currentScene: SceneItem | undefined =
    safeScenes[activeSceneIndex] || safeScenes[safeScenes.length - 1];

  const sceneLocalFrame = currentScene
    ? Math.max(0, frame - currentScene.start_frame)
    : frame;
  const sceneDuration = currentScene ? Math.max(1, currentScene.duration_frames) : durationInFrames;

  const cutGlitch = safeScenes.reduce((acc, s, idx) => {
    if (idx === 0 || cutGlitchFrames <= 0) return acc;
    const dist = rawFrame - Math.round(s.start_frame || 0);
    if (dist >= 0 && dist < cutGlitchFrames) {
      return Math.max(acc, 1 - dist / cutGlitchFrames);
    }
    return acc;
  }, 0);

  const blenderSceneSrc =
    (currentScene?.id && sceneVideoMap?.[String(currentScene.id)]) ||
    sceneVideoMap?.[String(activeSceneIndex)] ||
    undefined;

  const gameplayBroll =
    !blenderSceneSrc &&
    ((currentScene?.broll_tag && brollMap?.[currentScene.broll_tag]) ||
      ((currentScene?.visual_type === 'gameplay' || currentScene?.broll_tag) && brollMap?.default) ||
      undefined);

  const activeMoodles = (currentScene?.moodles || [])
    .map(normalizeMoodle)
    .filter((m): m is CanonicalMoodle => m !== null);

  const chartData = Array.isArray(currentScene?.chart_data) ? currentScene.chart_data : [];
  const demoMode = resolveDemoMode(currentScene, activeMoodles, chartData);
  const isDangerMode = demoMode === 'sprint_danger' || demoMode === 'alert_combat';

  const headlineSpring = spring({
    frame: sceneLocalFrame,
    fps,
    config: { damping: 15, stiffness: 170, mass: 0.75 },
  });
  const headlineY = interpolate(headlineSpring, [0, 1], [24, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const activeCue = (captions || []).find(
    (cue) => rawFrame >= cue.start_frame && rawFrame <= cue.end_frame
  );

  // Telemetria demonstrativa animada por cena
  const sceneProg = Math.min(1, Math.max(0, sceneLocalFrame / Math.max(1, sceneDuration)));
  const staminaPct = activeMoodles.includes('exhausted')
    ? Math.round(interpolate(sceneProg, [0, 1], [48, 8]))
    : isDangerMode
      ? Math.round(interpolate(sceneProg, [0, 1], [86, 32]))
      : 94;
  const noisePct = isDangerMode ? Math.round(78 + Math.sin(frame * 0.25) * 14) : 18;
  const damagePct =
    demoMode === 'alert_combat'
      ? 5
      : activeMoodles.includes('exhausted')
        ? 50
        : 100;

  const sceneTextLower = `${currentScene?.headline || ''} ${currentScene?.narration || ''}`.toLowerCase();
  const showShiftKeycap =
    sceneTextLower.includes('shift') ||
    sceneTextLower.includes('correr') ||
    sceneTextLower.includes('corra') ||
    sceneTextLower.includes('andar');
  const pctMatch = String(currentScene?.headline || '').match(/[-+]?\d+\s*%/);
  const shiftPressed = isDangerMode && Math.floor(frame / 10) % 2 === 0;

  const maxChartVal = Math.max(
    1,
    ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0)))
  );

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden' }}>
      {/* Camada 3D Cinematográfica pré-renderizada via Blender Headless (EEVEE Next / GPU) */}
      {blenderSceneSrc ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={blenderSceneSrc}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Camada opcional de gameplay/B-roll por baixo (quando não há clipe Blender) */}
      {!blenderSceneSrc && gameplayBroll ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={gameplayBroll}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              opacity: 0.62,
              filter: 'contrast(1.1) saturate(0.92) brightness(0.78)',
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Camada 3D Isométrica Three.js (+ modelos .glb reais e sombras) quando não há render Blender na cena */}
      {!blenderSceneSrc ? (
        <AbsoluteFill style={{ opacity: gameplayBroll ? 0.76 : 1 }}>
          <ThreeCanvas
            orthographic
            shadows
            width={width}
            height={height}
            camera={{ position: [14, 13.8, 14], zoom: isVertical ? 54 : 68, near: 0.1, far: 140 }}
            gl={{ antialias: true, alpha: Boolean(gameplayBroll) }}
          >
            {!gameplayBroll ? <color attach="background" args={[bgColor]} /> : null}
            <fog attach="fog" args={[fogColor, 28, 72]} />
            <hemisphereLight args={['#9CC3E8', '#253830', 1.25]} />
            <ambientLight intensity={0.65} color="#B8CBE0" />
            <directionalLight castShadow position={[12, 22, 10]} intensity={1.85} color="#E6F0FF" />
            <directionalLight position={[-14, 10, -10]} intensity={0.65} color="#7DD3FC" />
            <pointLight
              position={[0, 6.5, 0]}
              intensity={14}
              color={isDangerMode ? '#FB923C' : accentColor}
              distance={22}
            />

            <IsometricCameraRig
              frame={frame}
              sceneLocalFrame={sceneLocalFrame}
              sceneDuration={sceneDuration}
              cameraPreset={currentScene?.camera_preset || 'overview'}
              isVertical={isVertical}
              cameraShake={cameraShake}
            />
            <SafehouseDiorama
              frame={frame}
              fps={fps}
              sceneLocalFrame={sceneLocalFrame}
              sceneDuration={sceneDuration}
              chartData={chartData}
              accentColor={accentColor}
              demoMode={demoMode}
              models3d={models3d}
            />

            {visualPreset?.shader ? (
              <ThreePostShaderPass
                shader={visualPreset.shader}
                frame={rawFrame}
                fps={fps}
                cutGlitch={cutGlitch}
              />
            ) : null}
          </ThreeCanvas>
        </AbsoluteFill>
      ) : null}

      {/* Modo limpo apenas de fundo 3D (para gerar capa ThumbnailStill sem HUD nem texto duplicado) */}
      {!cleanBackgroundOnly ? (
        <>
          {/* Moodles Reativos (discretos no canto superior direito — sem barra de canal nem CENA X/X) */}
          {activeMoodles.length > 0 ? (
            <div
              style={{
                position: 'absolute',
                top: isVertical ? 76 : 44,
                right: isVertical ? 36 : 48,
                display: 'flex',
                flexDirection: 'column',
                gap: 14,
                zIndex: 18,
              }}
            >
              {activeMoodles.slice(0, 6).map((moodleKey, idx) => {
                const meta = MOODLE_CATALOG[moodleKey];
                const pop = spring({
                  frame: Math.max(0, sceneLocalFrame - idx * 4),
                  fps,
                  config: { damping: 11, stiffness: 210, mass: 0.65 },
                });
                const alertPulse = 1 + Math.sin((frame + idx * 8) * 0.24) * 0.055;

                return (
                  <div
                    key={`${moodleKey}-${idx}`}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 12,
                      justifyContent: 'flex-end',
                      transform: `scale(${pop * alertPulse})`,
                      opacity: pop,
                    }}
                  >
                    <span
                      style={{
                        background: 'rgba(9, 14, 18, 0.9)',
                        border: `1.5px solid ${meta.ring}`,
                        color: '#F8FAFC',
                        padding: '6px 14px',
                        borderRadius: 8,
                        fontFamily: bodyFont,
                        fontSize: isVertical ? 18 : 15,
                        fontWeight: 800,
                        letterSpacing: '0.06em',
                      }}
                    >
                      {meta.label}
                    </span>
                    <div
                      style={{
                        width: isVertical ? 66 : 58,
                        height: isVertical ? 66 : 58,
                        borderRadius: '50%',
                        background: `radial-gradient(circle at 35% 30%, ${meta.ring}55, ${meta.bg})`,
                        border: `3px solid ${meta.ring}`,
                        boxShadow: `0 0 20px ${meta.ring}88`,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                      }}
                    >
                      <MoodleSvgIcon moodle={moodleKey} />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}

          {/* Card editorial limpo (headline da cena + gráfico quando houver dado) */}
          {currentScene ? (
            <div
              style={{
                position: 'absolute',
                left: isVertical ? 40 : 48,
                top: isVertical ? 76 : 44,
                maxWidth: isVertical ? '64%' : '42%',
                transform: `translateY(${headlineY}px)`,
                opacity: headlineSpring,
                zIndex: 16,
                display: 'flex',
                flexDirection: 'column',
                gap: 14,
              }}
            >
              <div
                style={{
                  background: 'rgba(10, 16, 22, 0.86)',
                  borderLeft: `5px solid ${isDangerMode ? '#EF4444' : accentColor}`,
                  borderRadius: '4px 16px 16px 4px',
                  padding: isVertical ? '18px 22px' : '16px 22px',
                  boxShadow: '0 14px 36px rgba(0,0,0,0.45)',
                }}
              >
                <h1
                  style={{
                    margin: 0,
                    fontFamily: headingFont,
                    fontSize: isVertical ? 44 : 40,
                    fontWeight: 900,
                    lineHeight: 1.1,
                    color: '#FFFFFF',
                  }}
                >
                  {currentScene.headline}
                </h1>
                {currentScene.subheadline ? (
                  <p
                    style={{
                      margin: '8px 0 0',
                      fontFamily: headingFont,
                      fontSize: isVertical ? 23 : 20,
                      color: '#CBD5E1',
                      lineHeight: 1.32,
                    }}
                  >
                    {currentScene.subheadline}
                  </p>
                ) : null}
              </div>

              {/* Gráfico 2D animado sincronizado quando houver chart_data */}
              {chartData.length > 0 ? (
                <div
                  style={{
                    background: 'rgba(10, 16, 22, 0.88)',
                    border: '1.5px solid rgba(148, 163, 184, 0.35)',
                    borderRadius: 14,
                    padding: '16px 18px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                    fontFamily: bodyFont,
                  }}
                >
                  {chartData.slice(0, 5).map((item, idx) => {
                    const grow = spring({
                      frame: Math.max(0, sceneLocalFrame - 4 - idx * 4),
                      fps,
                      config: { damping: 14, stiffness: 135 },
                    });
                    const pctWidth = Math.max(6, (Number(item.value || 0) / maxChartVal) * 100 * grow);
                    const paletteCycle = [accentColor, '#F59E0B', '#F97316', '#EF4444', '#38BDF8'];
                    const barColor = item.color || paletteCycle[idx % paletteCycle.length];
                    return (
                      <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                        <div
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            fontSize: isVertical ? 20 : 17,
                            color: '#F1F5F9',
                          }}
                        >
                          <span>{item.label}</span>
                          <strong style={{ color: barColor }}>
                            {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
                          </strong>
                        </div>
                        <div style={{ width: '100%', height: 10, borderRadius: 99, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
                          <div style={{ width: `${pctWidth}%`, height: '100%', borderRadius: 99, background: barColor }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Painel Demonstrativo de Telemetria + Ação Tática (parte inferior acima das legendas) */}
          <div
            style={{
              position: 'absolute',
              left: isVertical ? 40 : 48,
              right: isVertical ? 40 : undefined,
              width: isVertical ? undefined : 470,
              bottom: isVertical ? 360 : 150,
              zIndex: 17,
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
              fontFamily: bodyFont,
            }}
          >
            {showShiftKeycap || pctMatch ? (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 16,
                  background: isDangerMode ? 'rgba(127, 29, 29, 0.86)' : 'rgba(14, 38, 28, 0.88)',
                  border: `2px solid ${isDangerMode ? '#EF4444' : accentColor}`,
                  borderRadius: 14,
                  padding: '12px 18px',
                  boxShadow: '0 10px 26px rgba(0,0,0,0.45)',
                }}
              >
                {pctMatch ? (
                  <div
                    style={{
                      fontFamily: headingFont,
                      fontSize: isVertical ? 42 : 36,
                      fontWeight: 900,
                      color: '#FEF2F2',
                      lineHeight: 1,
                    }}
                  >
                    {pctMatch[0]}
                  </div>
                ) : (
                  <div
                    style={{
                      padding: '8px 18px',
                      borderRadius: 10,
                      background: shiftPressed ? '#EF4444' : '#1E293B',
                      border: `2px solid ${shiftPressed ? '#FCA5A5' : '#94A3B8'}`,
                      color: '#FFFFFF',
                      fontSize: isVertical ? 22 : 19,
                      fontWeight: 900,
                      transform: `translateY(${shiftPressed ? 3 : 0}px)`,
                      boxShadow: shiftPressed ? '0 0 18px rgba(239,68,68,0.75)' : '0 4px 0 #0F172A',
                    }}
                  >
                    ⇧ SHIFT
                  </div>
                )}
                <div style={{ flex: 1, color: '#F8FAFC', fontSize: isVertical ? 20 : 17, fontWeight: 700 }}>
                  {demoMode === 'walk_safe'
                    ? 'ANDAR NORMAL: mais rápido que a horda + energia preservada'
                    : demoMode === 'alert_combat'
                      ? 'EXAUSTÃO + PÂNICO: dano colapsa e combate fica fatal'
                      : 'CORRER SEM PARAR: alerta zumbis e derruba sua energia'}
                </div>
              </div>
            ) : null}

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, 1fr)',
                gap: 10,
                background: 'rgba(10, 16, 22, 0.86)',
                border: '1px solid rgba(148, 163, 184, 0.3)',
                borderRadius: 14,
                padding: '12px 14px',
              }}
            >
              {[
                { label: 'ENERGIA', val: staminaPct, color: staminaPct < 40 ? '#EF4444' : accentColor },
                { label: 'RUÍDO', val: noisePct, color: noisePct > 60 ? '#F97316' : '#38BDF8' },
                { label: 'DANO', val: damagePct, color: damagePct <= 50 ? '#EF4444' : '#4ADE80' },
              ].map((m) => (
                <div key={m.label} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: isVertical ? 16 : 14, color: '#CBD5E1' }}>
                    <span>{m.label}</span>
                    <strong style={{ color: m.color }}>{`${m.val}%`}</strong>
                  </div>
                  <div style={{ width: '100%', height: 8, borderRadius: 99, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
                    <div style={{ width: `${m.val}%`, height: '100%', borderRadius: 99, background: m.color }} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Legendas sincronizadas em safe zone vertical */}
          {activeCue ? (
            <div
              style={{
                position: 'absolute',
                left: isVertical ? 40 : 140,
                right: isVertical ? 40 : 140,
                bottom: isVertical ? 190 : 48,
                display: 'flex',
                justifyContent: 'center',
                zIndex: 20,
              }}
            >
              <div
                style={{
                  background: 'rgba(8, 13, 18, 0.92)',
                  border: `2px solid ${accentColor}AA`,
                  borderRadius: 18,
                  padding: isVertical ? '18px 26px' : '14px 28px',
                  fontFamily: headingFont,
                  fontSize: isVertical ? 42 : 34,
                  fontWeight: 900,
                  lineHeight: 1.24,
                  color: '#FFFFFF',
                  textAlign: 'center',
                  boxShadow: '0 14px 36px rgba(0,0,0,0.6)',
                }}
              >
                {activeCue.words && activeCue.words.length > 0
                  ? activeCue.words.map((w, idx) => {
                      const active = rawFrame >= w.start_frame && rawFrame <= w.end_frame;
                      return (
                        <span
                          key={`${w.word}-${idx}`}
                          style={{
                            color: active ? accentColor : '#FFFFFF',
                            marginRight: 10,
                            display: 'inline-block',
                          }}
                        >
                          {w.word}
                        </span>
                      );
                    })
                  : activeCue.text}
              </div>
            </div>
          ) : null}

          <ScreenShaderOverlay
            shader={visualPreset?.shader}
            cutGlitch={cutGlitch}
            subtleForHud
            isVertical={isVertical}
          />
        </>
      ) : null}

      {/* Narração principal */}
      {!cleanBackgroundOnly && audioSrc ? <Audio src={audioSrc} /> : null}

      {/* Eventos SFX sincronizados */}
      {!cleanBackgroundOnly
        ? (sfxEvents || []).map((ev, idx) =>
            ev.src ? (
              <Sequence
                key={ev.id || `sfx-${idx}`}
                from={Math.max(0, Math.round(ev.fromFrame || 0))}
                durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}
              >
                <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
              </Sequence>
            ) : null
          )
        : null}
    </AbsoluteFill>
  );
};
