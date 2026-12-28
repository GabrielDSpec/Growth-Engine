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
import type { CaptionCue, ChartItem, SceneItem, VideoProps } from '../types';

type CanonicalMoodle =
  | 'panic'
  | 'hunger'
  | 'bleeding'
  | 'infected'
  | 'exhausted'
  | 'heavy_load';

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
  if (key.includes('exaust') || key.includes('cans') || key.includes('tired')) return 'exhausted';
  if (key.includes('sobrec') || key.includes('peso') || key.includes('heavy')) return 'heavy_load';
  return null;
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

  const baseZoom = isVertical ? 46 : 62;
  let angle = Math.PI / 4 + Math.sin(frame * 0.015) * 0.06;
  const radius = 18;
  let elevation = 14.5;
  let zoom = baseZoom;
  let targetX = 0;
  let targetZ = 0;

  if (cameraPreset === 'orbit') {
    angle = Math.PI / 4 + interpolate(smoothT, [0, 1], [-0.32, 0.35], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    zoom = baseZoom * 1.04;
  } else if (cameraPreset === 'zoom_in') {
    zoom = interpolate(smoothT, [0, 1], [baseZoom * 0.92, baseZoom * 1.24], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'pan_left') {
    targetX = interpolate(smoothT, [0, 1], [2.2, -2.2], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'pan_right') {
    targetX = interpolate(smoothT, [0, 1], [-2.2, 2.2], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  } else if (cameraPreset === 'dramatic') {
    angle = Math.PI / 4 + interpolate(smoothT, [0, 1], [0.22, -0.18], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    elevation = interpolate(smoothT, [0, 1], [16.5, 11.5], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
    zoom = interpolate(smoothT, [0, 1], [baseZoom * 0.95, baseZoom * 1.18], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });
  }

  // Tremor determinístico sutil de câmera (dirigido por frame)
  const shakeX = cameraShake > 0 ? Math.sin(frame * 1.7) * cameraShake * 0.35 : 0;
  const shakeY = cameraShake > 0 ? Math.cos(frame * 2.1) * cameraShake * 0.25 : 0;

  camera.position.set(
    targetX + Math.cos(angle) * radius + shakeX,
    elevation + shakeY,
    targetZ + Math.sin(angle) * radius
  );
  if (camera instanceof THREE.OrthographicCamera) {
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
  }
  camera.lookAt(targetX, 1.1, targetZ);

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
    for (let i = 0; i < 120; i++) {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const s2 = Math.sin(i * 78.233) * 24634.6345;
      const s3 = Math.sin(i * 39.425) * 19191.1234;
      const f1 = s1 - Math.floor(s1);
      const f2 = s2 - Math.floor(s2);
      const f3 = s3 - Math.floor(s3);
      items.push({
        x: (f1 - 0.5) * 24,
        z: (f2 - 0.5) * 24,
        offset: f3 * 14,
        speed: 0.28 + f3 * 0.22,
        length: 0.55 + f1 * 0.45,
      });
    }
    return items;
  }, []);

  return (
    <group>
      {drops.map((drop, idx) => {
        const y = 12 - ((frame * drop.speed + drop.offset) % 13);
        return (
          <mesh key={idx} position={[drop.x, y, drop.z]} rotation={[0, 0, -0.1]}>
            <boxGeometry args={[0.028, drop.length, 0.028]} />
            <meshBasicMaterial color="#93C5FD" transparent opacity={0.34} />
          </mesh>
        );
      })}
    </group>
  );
};

const SafehouseDiorama: React.FC<{
  frame: number;
  fps: number;
  sceneLocalFrame: number;
  chartData: ChartItem[];
  accentColor: string;
}> = ({ frame, fps, sceneLocalFrame, chartData, accentColor }) => {
  const pulse = 1 + Math.sin(frame * 0.14) * 0.12;
  const ringExpand = ((frame % 60) / 60) * 5.2 + 1.4;
  const ringOpacity = Math.max(0, 0.55 * (1 - (frame % 60) / 60));

  const buildings = useMemo(
    () => [
      { pos: [-5.6, 1.8, -5.2] as [number, number, number], size: [3.4, 3.6, 3.2] as [number, number, number], color: '#1F2933', lit: true },
      { pos: [5.4, 2.3, -5.6] as [number, number, number], size: [3.8, 4.6, 3.4] as [number, number, number], color: '#18222B', lit: true },
      { pos: [-6.0, 1.3, 4.8] as [number, number, number], size: [3.0, 2.6, 3.0] as [number, number, number], color: '#242C29', lit: false },
      { pos: [5.8, 1.6, 5.2] as [number, number, number], size: [3.2, 3.2, 2.8] as [number, number, number], color: '#1B2422', lit: true },
    ],
    []
  );

  const maxVal = Math.max(
    1,
    ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0)))
  );

  return (
    <group>
      {/* Chão urbano escuro */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]}>
        <planeGeometry args={[48, 48]} />
        <meshStandardMaterial color="#0D1214" roughness={0.95} metalness={0.05} />
      </mesh>

      {/* Cruzamento de asfalto */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.005, 0]}>
        <planeGeometry args={[4.4, 34]} />
        <meshStandardMaterial color="#181E22" roughness={0.9} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.006, 0]}>
        <planeGeometry args={[34, 4.4]} />
        <meshStandardMaterial color="#181E22" roughness={0.9} />
      </mesh>

      {/* Grade isométrica tática */}
      <gridHelper args={[32, 32, '#2B4036', '#16221F']} position={[0, 0.02, 0]} />

      {/* Raio de som / zona de perigo pulsante no solo */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.04, 0]}>
        <ringGeometry args={[ringExpand - 0.14, ringExpand, 48]} />
        <meshBasicMaterial color="#EF4444" transparent opacity={ringOpacity} side={THREE.DoubleSide} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.035, 0]}>
        <ringGeometry args={[2.1, 2.22, 48]} />
        <meshBasicMaterial color={accentColor} transparent opacity={0.44} side={THREE.DoubleSide} />
      </mesh>

      {/* Prédios da Safehouse e quarteirão */}
      {buildings.map((b, idx) => (
        <group key={idx} position={b.pos}>
          <mesh>
            <boxGeometry args={b.size} />
            <meshStandardMaterial color={b.color} roughness={0.85} metalness={0.1} />
          </mesh>
          <mesh position={[0, b.size[1] / 2 + 0.08, 0]}>
            <boxGeometry args={[b.size[0] + 0.18, 0.16, b.size[2] + 0.18]} />
            <meshStandardMaterial color="#0F171A" roughness={0.8} />
          </mesh>
          {b.lit ? (
            <>
              <mesh position={[0, 0.2, b.size[2] / 2 + 0.03]}>
                <planeGeometry args={[0.9, 0.55]} />
                <meshBasicMaterial color="#FBBF24" />
              </mesh>
              <mesh position={[b.size[0] / 2 + 0.03, 0.2, 0]} rotation={[0, Math.PI / 2, 0]}>
                <planeGeometry args={[0.9, 0.55]} />
                <meshBasicMaterial color="#F59E0B" />
              </mesh>
            </>
          ) : null}
        </group>
      ))}

      {/* Poste central com luz âmbar */}
      <group position={[-2.6, 0, -2.6]}>
        <mesh position={[0, 2.2, 0]}>
          <cylinderGeometry args={[0.08, 0.1, 4.4, 8]} />
          <meshStandardMaterial color="#334155" metalness={0.5} roughness={0.5} />
        </mesh>
        <mesh position={[0.45, 4.3, 0]}>
          <boxGeometry args={[0.9, 0.12, 0.26]} />
          <meshStandardMaterial color="#475569" />
        </mesh>
        <mesh position={[0.75, 4.2, 0]}>
          <sphereGeometry args={[0.16 * pulse * 0.85, 12, 12]} />
          <meshBasicMaterial color="#FDE68A" />
        </mesh>
        <pointLight position={[0.75, 3.9, 0]} color="#F59E0B" intensity={14} distance={16} decay={1.6} />
      </group>

      {/* Gráficos 3D emergindo do chão */}
      {chartData.length > 0 ? (
        <group position={[0, 0, 0]}>
          {chartData.slice(0, 5).map((item, idx) => {
            const count = Math.min(5, chartData.length);
            const spacing = 1.65;
            const xPos = (idx - (count - 1) / 2) * spacing;
            const grow = spring({
              frame: Math.max(0, sceneLocalFrame - 4 - idx * 4),
              fps,
              config: { damping: 14, stiffness: 130 },
            });
            const targetHeight = Math.max(
              0.45,
              (Number(item.value || 0) / maxVal) * 4.4
            );
            const h = Math.max(0.05, targetHeight * grow);
            const barColor = item.color || (idx % 2 === 0 ? accentColor : '#F59E0B');

            return (
              <group key={`${item.label}-${idx}`} position={[xPos, 0, 0.2]}>
                <mesh position={[0, 0.06, 0]}>
                  <boxGeometry args={[1.18, 0.12, 1.18]} />
                  <meshStandardMaterial color="#1E293B" />
                </mesh>
                <mesh position={[0, h / 2 + 0.12, 0]}>
                  <boxGeometry args={[0.92, h, 0.92]} />
                  <meshStandardMaterial
                    color={barColor}
                    emissive={barColor}
                    emissiveIntensity={0.48}
                    roughness={0.3}
                    metalness={0.2}
                  />
                </mesh>
              </group>
            );
          })}
        </group>
      ) : (
        <mesh
          position={[0, 1.55 + Math.sin(frame * 0.09) * 0.18, 0]}
          rotation={[0.3, frame * 0.035, 0.2]}
        >
          <octahedronGeometry args={[0.78, 0]} />
          <meshStandardMaterial
            color="#EF4444"
            emissive="#EF4444"
            emissiveIntensity={0.72}
            wireframe
          />
        </mesh>
      )}

      <RainField frame={frame} />
    </group>
  );
};

export const ProjectZomboid3D: React.FC<VideoProps> = ({
  title,
  channelName,
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isVertical = aspectRatio === '9:16' || videoFormat === 'short_9_16';

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cameraShake = visualPreset?.motion?.cameraShake || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 0;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const accentColor = visualPreset?.palette?.accent || '#B7F34D';
  const fogColor = visualPreset?.palette?.fog || '#080C0E';
  const bgColor = visualPreset?.palette?.bg || '#070A0C';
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

  const gameplayBroll =
    (currentScene?.broll_tag && brollMap?.[currentScene.broll_tag]) ||
    ((currentScene?.visual_type === 'gameplay' || currentScene?.broll_tag) && brollMap?.default) ||
    undefined;

  const activeMoodles = (currentScene?.moodles || [])
    .map(normalizeMoodle)
    .filter((m): m is CanonicalMoodle => m !== null);

  const chartData = Array.isArray(currentScene?.chart_data) ? currentScene.chart_data : [];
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

  const simMinutes = 40 + Math.floor(rawFrame / 18);
  const clockHour = String(21 + Math.floor(simMinutes / 60)).padStart(2, '0');
  const clockMin = String(simMinutes % 60).padStart(2, '0');

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden' }}>
      {/* Camada opcional de gameplay/B-roll por baixo */}
      {gameplayBroll ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={gameplayBroll}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              opacity: 0.56,
              filter: 'contrast(1.1) saturate(0.88) brightness(0.72)',
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Camada 3D Isométrica + Motor de Pós-Processamento GLSL (WebGLRenderTarget) */}
      <AbsoluteFill style={{ opacity: gameplayBroll ? 0.68 : 1 }}>
        <ThreeCanvas
          orthographic
          width={width}
          height={height}
          camera={{ position: [14, 14.5, 14], zoom: isVertical ? 46 : 62, near: 0.1, far: 120 }}
          gl={{ antialias: true, alpha: Boolean(gameplayBroll) }}
        >
          {!gameplayBroll ? <color attach="background" args={[bgColor]} /> : null}
          <fog attach="fog" args={[fogColor, 14, 42]} />
          <ambientLight intensity={0.44} color="#94A3B8" />
          <directionalLight position={[10, 18, 8]} intensity={1.18} color="#CBD5E1" />
          <pointLight position={[0, 5.5, 0]} intensity={10} color={accentColor} distance={16} />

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
            chartData={chartData}
            accentColor={accentColor}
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

      {/* Vinheta atmosférica */}
      <AbsoluteFill
        style={{
          background:
            'radial-gradient(circle at center, transparent 42%, rgba(4, 7, 9, 0.72) 100%)',
          pointerEvents: 'none',
        }}
      />

      {/* HUD Superior Tático estilo Sobrevivência */}
      <div
        style={{
          position: 'absolute',
          top: isVertical ? 44 : 28,
          left: isVertical ? 40 : 48,
          right: isVertical ? 40 : 48,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontFamily: bodyFont,
          color: '#E2E8F0',
          zIndex: 15,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 14,
            background: 'rgba(11, 16, 20, 0.84)',
            border: `1.5px solid ${accentColor}77`,
            borderRadius: 12,
            padding: '10px 18px',
          }}
        >
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              background: accentColor,
              boxShadow: `0 0 10px ${accentColor}`,
            }}
          />
          <strong style={{ fontSize: isVertical ? 22 : 19, letterSpacing: '0.06em' }}>
            {(channelName || 'ZOMBOID TACTICAL').toUpperCase()}
          </strong>
          <span style={{ opacity: 0.65, fontSize: isVertical ? 18 : 16 }}>
            {`CENA ${activeSceneIndex + 1}/${Math.max(1, safeScenes.length)}`}
          </span>
        </div>

        <div
          style={{
            background: 'rgba(11, 16, 20, 0.88)',
            border: '1.5px solid rgba(245, 158, 11, 0.55)',
            borderRadius: 12,
            padding: '8px 18px',
            display: 'flex',
            alignItems: 'center',
            gap: 14,
            fontSize: isVertical ? 22 : 20,
            fontWeight: 700,
          }}
        >
          <span style={{ color: '#FBBF24' }}>{`${clockHour}:${clockMin}`}</span>
          <span style={{ color: '#94A3B8', fontSize: 16 }}>DIA 01 · 14°C</span>
        </div>
      </div>

      {/* Moodles Reativos */}
      {activeMoodles.length > 0 ? (
        <div
          style={{
            position: 'absolute',
            top: isVertical ? 140 : 112,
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
                    background: 'rgba(9, 13, 16, 0.86)',
                    border: `1px solid ${meta.ring}99`,
                    color: '#F8FAFC',
                    padding: '5px 12px',
                    borderRadius: 8,
                    fontFamily: bodyFont,
                    fontSize: isVertical ? 18 : 15,
                    fontWeight: 700,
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
                    background: `radial-gradient(circle at 35% 30%, ${meta.ring}44, ${meta.bg})`,
                    border: `3px solid ${meta.ring}`,
                    boxShadow: `0 0 18px ${meta.ring}66`,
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

      {/* Card tático de título + estatísticas */}
      {currentScene ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 40 : 48,
            top: isVertical ? 140 : 118,
            maxWidth: isVertical ? '66%' : '44%',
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
              background: 'rgba(10, 15, 19, 0.84)',
              borderLeft: `5px solid ${accentColor}`,
              borderRadius: '4px 16px 16px 4px',
              padding: isVertical ? '20px 24px' : '18px 24px',
              boxShadow: '0 14px 36px rgba(0,0,0,0.45)',
            }}
          >
            <div
              style={{
                fontFamily: bodyFont,
                fontSize: isVertical ? 17 : 14,
                color: accentColor,
                letterSpacing: '0.08em',
                marginBottom: 6,
                textTransform: 'uppercase',
              }}
            >
              {title || 'RELATÓRIO DE SOBREVIVÊNCIA'}
            </div>
            <h1
              style={{
                margin: 0,
                fontFamily: headingFont,
                fontSize: isVertical ? 44 : 40,
                fontWeight: 800,
                lineHeight: 1.12,
                color: '#F8FAFC',
              }}
            >
              {currentScene.headline}
            </h1>
            {currentScene.subheadline ? (
              <p
                style={{
                  margin: '8px 0 0',
                  fontFamily: headingFont,
                  fontSize: isVertical ? 24 : 20,
                  color: '#CBD5E1',
                  lineHeight: 1.32,
                }}
              >
                {currentScene.subheadline}
              </p>
            ) : null}
          </div>

          {chartData.length > 0 ? (
            <div
              style={{
                background: 'rgba(10, 15, 19, 0.82)',
                border: '1px solid rgba(148, 163, 184, 0.28)',
                borderRadius: 14,
                padding: '14px 18px',
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
                fontFamily: bodyFont,
              }}
            >
              {chartData.slice(0, 5).map((item, idx) => (
                <div
                  key={`${item.label}-${idx}`}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: 14,
                    fontSize: isVertical ? 20 : 17,
                    color: '#E2E8F0',
                  }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                    <span
                      style={{
                        width: 11,
                        height: 11,
                        borderRadius: 3,
                        backgroundColor: item.color || accentColor,
                      }}
                    />
                    {item.label}
                  </span>
                  <strong style={{ color: item.color || accentColor }}>
                    {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
                  </strong>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Legendas sincronizadas */}
      {activeCue ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 42 : 140,
            right: isVertical ? 42 : 140,
            bottom: isVertical ? 120 : 54,
            display: 'flex',
            justifyContent: 'center',
            zIndex: 20,
          }}
        >
          <div
            style={{
              background: 'rgba(7, 11, 14, 0.88)',
              border: `1.5px solid ${accentColor}88`,
              borderRadius: 16,
              padding: isVertical ? '18px 24px' : '14px 28px',
              fontFamily: headingFont,
              fontSize: isVertical ? 38 : 34,
              fontWeight: 800,
              lineHeight: 1.28,
              color: '#F8FAFC',
              textAlign: 'center',
              boxShadow: '0 14px 36px rgba(0,0,0,0.55)',
            }}
          >
            {activeCue.words && activeCue.words.length > 0
              ? activeCue.words.map((w, idx) => {
                  const active = rawFrame >= w.start_frame && rawFrame <= w.end_frame;
                  return (
                    <span
                      key={`${w.word}-${idx}`}
                      style={{
                        color: active ? accentColor : '#F8FAFC',
                        marginRight: 9,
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

      {/* Overlay sutil sobre HUD para integrar scanlines/glitch do preset */}
      <ScreenShaderOverlay
        shader={visualPreset?.shader}
        cutGlitch={cutGlitch}
        subtleForHud
        isVertical={isVertical}
      />

      {/* Narração principal */}
      {audioSrc ? <Audio src={audioSrc} /> : null}

      {/* Eventos SFX sincronizados */}
      {(sfxEvents || []).map((ev, idx) =>
        ev.src ? (
          <Sequence
            key={ev.id || `sfx-${idx}`}
            from={Math.max(0, Math.round(ev.fromFrame || 0))}
            durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}
          >
            <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
          </Sequence>
        ) : null
      )}
    </AbsoluteFill>
  );
};
