import React, { useMemo } from 'react';
import * as THREE from 'three';
import type { LoadedPack } from '../../../components/packLoader';
import { hash } from '../../primitives/timing';
import { Halo, useLook } from '../kit';
import { surface, tvStatic, type SurfaceName } from '../materials/consoleAtlas';
import { wetFloor, type ConsoleLook } from '../materials/retroShader';
import type { Mood3D } from '../worlds/shared';
import { bakePack, LAMPS, type Baked } from './bake';
import { layoutPack } from './recipes';

/** Textura pixelada de cada material do pacote; fora dos consoles a cor lisa basta. */
const SURFACES: Record<string, SurfaceName> = {
  asphalt: 'asphalt', asphaltDark: 'asphalt', concrete: 'concrete', concreteDark: 'concrete', kerb: 'concrete', plaster: 'concrete', dado: 'concrete', ceiling: 'concrete', trash: 'concrete',
  brick: 'brick', brickDark: 'brick', metal: 'metal', metalDark: 'metal', dumpster: 'metal', door: 'metal', doorDark: 'metal', rust: 'metal', pipe: 'metal', pipeRed: 'metal',
  booth: 'metal', wood: 'wood', woodDark: 'wood', floor: 'wood', cardboard: 'wood', wallpaper: 'wallpaper', lino: 'lino', linoDark: 'lino',
};

/** Lâmpadas que falham: o valor muda em degraus e é o mesmo em qualquer máquina. */
function flicker(role: string, sec: number): number {
  const step = Math.floor(sec * 12);
  if (role === 'glowScreen') return 0.78 + 0.3 * hash(step, 3);
  if (role === 'glowTube') return hash(Math.floor(sec * 1.3), 5) > 0.72 && hash(step, 9) > 0.45 ? 0.45 : 1;
  if (role === 'glowNeon') return hash(step, 7) > 0.93 ? 0.55 : 1;
  return 1;
}

/** Pisos que brilham molhados e quanto. */
const WET: Record<string, number> = { puddle: 1, asphalt: 0.4, asphaltDark: 0.5, lino: 0.3, linoDark: 0.3 };

const skinOf = (role: string, sec: number, size: number) => (role === 'glowScreen' ? tvStatic(Math.floor(sec * 12) % 4) : SURFACES[role] ? surface(SURFACES[role], size) : null);

// O mesmo cenário assado serve a todos os quadros da página.
const cache = new Map<string, Baked>();

/** Cenário do Packsmith: peças posicionadas pelas medidas do pacote, juntas por material e com a luz assada. */
export const WorldPack3D: React.FC<{ look?: ConsoleLook; world: string; pack: LoadedPack; styleId: string; mood: Mood3D; vertical: boolean; sec: number; without?: string[] }> = ({ look, world, pack, styleId, mood, vertical, sec, without }) => {
  const { finish, shader } = useLook();
  const half = vertical ? 1.75 : 3.3;
  const key = `${pack.name}|${styleId}|${vertical}|${without || ''}`;
  const baked = useMemo(() => {
    const ready = cache.get(key) || bakePack(pack.scenes, pack.meta, layoutPack(world, pack.meta, half, vertical, without).placed, mood);
    cache.set(key, ready);
    return ready;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const texelled = finish === 'texel';
  const lamps = useMemo(() => baked.lights.map(({ role, at }) => ({ at, color: new THREE.Color(LAMPS[role].color).multiplyScalar(LAMPS[role].k * 0.5) })), [baked]);
  const wired = (role: string) => {
    if (!texelled || !shader) return {};
    const own = look?.gloss && WET[role] ? wetFloor(shader, lamps, look.gloss * WET[role]) : shader;
    return { onBeforeCompile: own.apply, customProgramCacheKey: () => own.key };
  };

  return (
    <group>
      {baked.groups.map(({ role, geometry }) => (
        <mesh key={role} geometry={geometry} frustumCulled={false}>
          <meshBasicMaterial
            vertexColors map={texelled ? skinOf(role, sec, look?.texture || 64) : null} color={role.startsWith('glow') ? new THREE.Color().setScalar(flicker(role, sec)) : '#FFFFFF'}
            fog={!role.startsWith('glow')} toneMapped={false} {...wired(role)}
          />
        </mesh>
      ))}
      {baked.lights.map(({ role, at }, i) => {
        const k = flicker(role, sec);
        const { color, range } = LAMPS[role];
        const big = role === 'glowLamp' && at.y > 3;
        // Nos consoles, toda luz de teto ou de mesa desenha seu cone no ar.
        const beam = !look || big ? null : role === 'glowTube' ? { y: at.y, r: 1.05, k: 0.07 } : role === 'glowLamp' ? { y: 0.45, r: 0.36, k: 0.2 } : null;
        return (
          <React.Fragment key={i}>
            <Halo at={[at.x, at.y, at.z + 0.12]} size={range * 0.42} color={color} opacity={0.5 * k} />
            {beam ? (
              <mesh position={[at.x, at.y - beam.y / 2, at.z]}>
                <cylinderGeometry args={[beam.r * 0.2, beam.r, beam.y, 10, 1, true]} />
                <meshBasicMaterial color={color} transparent opacity={beam.k * k} blending={THREE.AdditiveBlending} depthWrite={false} side={THREE.DoubleSide} fog={false} toneMapped={false} />
              </mesh>
            ) : null}
            {big ? (
              <>
                <mesh position={[at.x, at.y / 2, at.z]}>
                  <cylinderGeometry args={[0.12, 1.15, at.y, 14, 1, true]} />
                  <meshBasicMaterial color={color} transparent opacity={0.1} blending={THREE.AdditiveBlending} depthWrite={false} side={THREE.DoubleSide} fog={false} toneMapped={false} />
                </mesh>
                <group position={[at.x, 0.03, at.z + 0.5]} rotation={[-Math.PI / 2, 0, 0]}><Halo at={[0, 0, 0]} size={[2.6, 4.2, 1]} color={color} opacity={0.42} /></group>
              </>
            ) : null}
          </React.Fragment>
        );
      })}
    </group>
  );
};
