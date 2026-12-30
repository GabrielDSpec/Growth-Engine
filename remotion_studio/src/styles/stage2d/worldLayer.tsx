import React from 'react';
import { cameraTransform, type CameraState } from '../stage/camera';
import type { StageLayout } from '../types';

export interface WorldProps {
  layout: StageLayout;
  ground: number;
  cam: CameraState;
  sec: number;
  /** Banheiro com azulejo, quando a cena tem banho. */
  wet?: boolean;
  /** Onde a luz principal cai (x em pixels). */
  light: number;
}

/** Camada do cenário: `depth` 1 acompanha os atores; valores menores ficam ao fundo e se movem menos. */
export const Layer: React.FC<{ cam: CameraState; sec: number; depth: number; children: React.ReactNode }> = ({ cam, sec, depth, children }) => (
  <g transform={cameraTransform(cam, sec, depth)}>{children}</g>
);
