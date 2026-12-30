import * as THREE from 'three';
import type { Shader } from './finishes';

/** Limites de cada geração de console. */
export interface ConsoleLook {
  id: string;
  /** Passo da grade onde os vértices grudam, em pixels da imagem reduzida: quanto maior, mais a geometria treme. */
  snap: number;
  /** Níveis por canal de cor: 32 = 15 bits. */
  levels: number;
  /** Força do pontilhado Bayer 4×4, em níveis de cor. */
  dither: number;
  /** Lado das texturas dos cenários. */
  texture: number;
  /** Neblina que fecha em curva, colada na câmera. */
  dense?: boolean;
  /** Reflexo das lâmpadas no piso molhado. */
  gloss?: number;
}

export const CONSOLES: Record<string, ConsoleLook> = {
  ps1: { id: 'ps1', snap: 2, levels: 32, dither: 1.25, texture: 64, dense: true },
  ps2: { id: 'ps2', snap: 1, levels: 48, dither: 0.6, texture: 128, gloss: 0.55 },
};

/** Vértices presos numa grade de tela e cor reduzida com pontilhado; `width` e `height` são os da imagem reduzida. */
export function retroCompiler(width: number, height: number, look: ConsoleLook): Shader['apply'] {
  const grid = new THREE.Vector2(width / 2 / look.snap, height / 2 / look.snap);
  const top = (look.levels - 1).toFixed(1);
  return (shader) => {
    shader.uniforms.uSnap = { value: grid };
    shader.vertexShader = `uniform vec2 uSnap;\n${shader.vertexShader}`.replace(
      '#include <project_vertex>',
      `#include <project_vertex>
      if (gl_Position.w > 0.0) {
        gl_Position.xy = floor(gl_Position.xy / gl_Position.w * uSnap + 0.5) / uSnap * gl_Position.w;
      }`
    );
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <dithering_fragment>',
      `#include <dithering_fragment>
      {
        ivec2 cell = ivec2(mod(gl_FragCoord.xy, 4.0));
        int bayer[16] = int[16](0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5);
        float threshold = ((float(bayer[cell.y * 4 + cell.x]) + 0.5) / 16.0 - 0.5) * ${look.dither.toFixed(2)};
        gl_FragColor.rgb = floor(clamp(gl_FragColor.rgb, 0.0, 1.0) * ${top} + 0.5 + threshold) / ${top};
      }`
    );
  };
}

const MAX_LAMPS = 6;

/** Piso molhado: cada lâmpada vira um risco de luz esticado na direção da câmera, como nos jogos da época. */
export function wetFloor(base: Shader, lamps: { at: THREE.Vector3; color: THREE.Color }[], gloss: number): Shader {
  const used = lamps.slice(0, MAX_LAMPS);
  if (!used.length) return base;
  return {
    key: `${base.key}-wet${used.length}-${gloss}`,
    apply: (shader) => {
      base.apply(shader);
      shader.uniforms.uLampAt = { value: used.map((l) => l.at) };
      shader.uniforms.uLampColor = { value: used.map((l) => l.color) };
      shader.vertexShader = `varying vec3 vWet;\n${shader.vertexShader}`.replace('#include <project_vertex>', '#include <project_vertex>\nvWet = (modelMatrix * vec4(transformed, 1.0)).xyz;');
      shader.fragmentShader = `varying vec3 vWet;\nuniform vec3 uLampAt[${used.length}];\nuniform vec3 uLampColor[${used.length}];\n${shader.fragmentShader}`.replace(
        '#include <opaque_fragment>',
        `{
          vec3 bounce = reflect(normalize(vWet - cameraPosition), vec3(0.0, 1.0, 0.0));
          float grain = 0.55 + 0.45 * fract(sin(dot(floor(vWet.xz * 40.0), vec2(12.9898, 78.233))) * 43758.5453);
          for (int i = 0; i < ${used.length}; i++) {
            vec3 way = uLampAt[i] - vWet;
            vec2 side = normalize(vec2(-bounce.z, bounce.x));
            float off = dot(way.xz, side) / max(length(way), 0.2);
            float rise = way.y / max(length(way), 0.2) - bounce.y;
            float facing = step(0.0, dot(way.xz, bounce.xz));
            outgoingLight += uLampColor[i] * facing * exp(-off * off * 60.0 - rise * rise * 9.0) * grain * ${gloss.toFixed(2)};
          }
        }
        #include <opaque_fragment>`
      );
    },
  };
}
