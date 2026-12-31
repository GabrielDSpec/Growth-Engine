import React, { useMemo } from 'react';
import { MathUtils, PlaneGeometry, type Texture } from 'three';
import type { Lens } from '../camera3d';

const DEPTH = -11;
const MARGIN = 1.18;

/**
 * Ciclorama curvo com a imagem do cenário e um chão tingido à frente. A imagem vai do horizonte ao topo da tela,
 * como no palco 2D: o que foi desenhado aparece inteiro na altura, qualquer que seja o plano.
 */
export const Backdrop3D: React.FC<{ texture: Texture; floor: string; lens: Lens; aspect: number }> = ({ texture, floor, lens, aspect }) => {
  const [px, py, pz] = lens.position;
  const [tx, ty, tz] = lens.target;
  // Onde o centro do quadro bate no fundo, e quanto se vê ali.
  const k = (DEPTH - pz) / (tz - pz);
  const centre = [px + (tx - px) * k, py + (ty - py) * k];
  const view = 2 * Math.hypot(centre[0] - px, centre[1] - py, DEPTH - pz) * Math.tan(MathUtils.degToRad(lens.fov) / 2);
  const width = view * aspect * MARGIN;
  const height = Math.max(view * 0.5, centre[1] + (view * MARGIN) / 2);

  const wall = useMemo(() => {
    const geometry = new PlaneGeometry(1, 1, 24, 1);
    const spot = geometry.attributes.position;
    // As pontas vêm para a frente, como um fundo infinito de estúdio.
    for (let i = 0; i < spot.count; i++) spot.setZ(i, (spot.getX(i) * 2) ** 2 * 1.5);
    return geometry;
  }, []);
  const cover = useMemo(() => {
    const copy = texture.clone();
    copy.needsUpdate = true;
    return copy;
  }, [texture]);
  // Recorte "cover" preso à base: a imagem não estica, qualquer que seja a proporção dela.
  const image = texture.image as { width: number; height: number };
  const ratio = image.width / image.height / (width / height);
  cover.repeat.set(Math.min(1, 1 / ratio), Math.min(1, ratio));
  cover.offset.set((1 - cover.repeat.x) / 2, 0);

  return (
    <group>
      <mesh geometry={wall} position={[centre[0], height / 2, DEPTH]} scale={[width, height, 1]}>
        <meshBasicMaterial map={cover} toneMapped={false} fog={false} />
      </mesh>
      <mesh position={[0, -0.01, DEPTH / 2 + 5]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[48, -DEPTH + 10]} />
        <meshLambertMaterial color={floor} />
      </mesh>
    </group>
  );
};
