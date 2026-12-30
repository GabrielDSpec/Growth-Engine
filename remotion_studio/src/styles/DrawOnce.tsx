import React, { useLayoutEffect } from 'react';
import { useThree } from '@react-three/fiber';

/**
 * Desenha a cena uma única vez por quadro, depois que tudo está no lugar: vai por último dentro de um
 * `ThreeCanvas` com `frameloop="never"`. O laço contínuo do R3F repetiria o desenho dezenas de vezes por quadro.
 */
export const DrawOnce: React.FC = () => {
  const advance = useThree((state) => state.advance);
  // Mudança de tamanho limpa o canvas: assinar `size` refaz o desenho.
  useThree((state) => state.size);
  useLayoutEffect(() => advance(0));
  return null;
};
