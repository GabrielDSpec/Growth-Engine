import * as THREE from 'three';

/** Ajuste de shader com chave própria: sem ela o three reaproveitaria o programa de outro acabamento. */
export interface Shader {
  key: string;
  apply: (shader: THREE.WebGLProgramParametersWithUniforms) => void;
}

export interface FinishOptions {
  /** Contraluz na borda da silhueta (Fresnel). */
  rim?: [color: string, strength: number];
  /** Degradê vertical do corpo: multiplicador perto do chão e no alto. */
  shade?: [low: string, high: string];
  /** Superfície modelada à mão: amassados leves e marcas de dedo. */
  clay?: boolean;
  /** Superfície lida como pontos de um escâner a laser. */
  points?: [low: string, high: string, back: string];
  /** Leitura densa: pontos menores, cor própria da peça e vão mais claro, para rosto e roupa continuarem legíveis. */
  dense?: boolean;
  /** Vidro: opacidade de frente (0 a 1); a borda é sempre quase opaca. */
  glass?: number;
}

const vec3 = (hex: string) => {
  const c = new THREE.Color(hex);
  return `vec3(${c.r.toFixed(4)}, ${c.g.toFixed(4)}, ${c.b.toFixed(4)})`;
};

const NOISE = `
float vfNoise(vec3 p) {
  return (sin(p.x * 1.7 + p.y * 2.3) + sin(p.y * 3.1 - p.z * 1.9) + sin(p.z * 2.7 + p.x * 2.1)) / 3.0;
}
`;

/** Acabamento leve sobre os materiais do three: poucas contas por pixel, viável sem placa de vídeo. */
export function finishShader(options: FinishOptions): Shader {
  const { rim, shade, clay, points, dense, glass } = options;
  return {
    key: `finish-${JSON.stringify(options)}`,
    apply: (shader) => {
      shader.vertexShader = `varying vec3 vStage;\n${NOISE}${shader.vertexShader}`;
      if (clay) {
        shader.vertexShader = shader.vertexShader.replace(
          '#include <begin_vertex>',
          `#include <begin_vertex>
          float vfScale = max(1e-4, length(modelMatrix[0].xyz));
          transformed += objectNormal * vfNoise(position * vfScale * 9.0) * 0.012 / vfScale;`
        );
      }
      shader.vertexShader = shader.vertexShader.replace(
        '#include <project_vertex>',
        `#include <project_vertex>
        vec4 vfWorld = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          vfWorld = instanceMatrix * vfWorld;
        #endif
        vStage = (modelMatrix * vfWorld).xyz;`
      );
      let paint = '';
      if (shade) paint += `outgoingLight *= mix(${vec3(shade[0])}, ${vec3(shade[1])}, smoothstep(0.0, 1.9, vStage.y));\n`;
      if (rim || glass) paint += 'float vfEdge = pow(1.0 - clamp(dot(normal, normalize(vViewPosition)), 0.0, 1.0), 2.6);\n';
      if (rim) paint += `outgoingLight += ${vec3(rim[0])} * vfEdge * ${rim[1].toFixed(3)} * clamp(dot(outgoingLight, vec3(0.4, 0.5, 0.1)) * 2.4 + 0.12, 0.0, 1.0);\n`;
      if (glass) paint += `diffuseColor.a = mix(${glass.toFixed(3)}, 0.96, vfEdge);\n`;
      if (points) {
        // A malha de pontos dobra de tamanho com a distância, para não virar chuvisco no fundo.
        paint += `
        vec3 vfN = abs(inverseTransformDirection(normal, viewMatrix));
        float vfStep = ${dense ? '0.021' : '0.034'} * exp2(floor(log2(max(1.0, length(vViewPosition) / 6.0))));
        vec2 vfUv = vfN.y > max(vfN.x, vfN.z) ? vStage.xz : (vfN.x > vfN.z ? vStage.zy : vStage.xy);
        vec2 vfCell = fract(vfUv / vfStep) - 0.5;
        float vfDot = 1.0 - smoothstep(0.22, 0.38, length(vfCell));
        float vfLum = dot(outgoingLight, vec3(0.3, 0.6, 0.1));
        vec3 vfHeight = mix(${vec3(points[0])}, ${vec3(points[1])}, clamp(vStage.y / 3.4, 0.0, 1.0));
        vec3 vfTone = ${dense ? 'mix(vfHeight, diffuseColor.rgb * 1.7 + 0.06, 0.85) * (0.85 + vfLum * 0.6)' : 'mix(vfHeight, diffuseColor.rgb * 1.5, 0.45) * (0.45 + vfLum * 1.1)'};
        outgoingLight = mix(${dense ? 'vfTone * 0.42' : vec3(points[2])}, vfTone, vfDot);\n`;
      }
      shader.fragmentShader = `varying vec3 vStage;\n${NOISE}${shader.fragmentShader}`.replace('#include <opaque_fragment>', `${paint}#include <opaque_fragment>`);
      if (clay) {
        shader.fragmentShader = shader.fragmentShader.replace(
          '#include <normal_fragment_maps>',
          `#include <normal_fragment_maps>
          normal = normalize(normal + 0.16 * vec3(vfNoise(vStage * 26.0), vfNoise(vStage.yzx * 31.0), 0.0) + 0.05 * sin(vStage.y * 190.0 + vfNoise(vStage * 9.0) * 5.0));`
        );
      }
    },
  };
}
