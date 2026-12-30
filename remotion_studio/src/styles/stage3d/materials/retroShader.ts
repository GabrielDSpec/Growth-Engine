import * as THREE from 'three';

/**
 * Aparência de console de 2000: vértices presos numa grade de tela e cor reduzida com dithering.
 * A grade é uma fração da resolução do quadro, então o tremor tem o mesmo tamanho em 9:16 e 16:9.
 */
export function retroCompiler(width: number, height: number): (shader: THREE.WebGLProgramParametersWithUniforms) => void {
  const grid = new THREE.Vector2(width / 3, height / 3);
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
        float threshold = (float(bayer[cell.y * 4 + cell.x]) + 0.5) / 16.0 - 0.5;
        gl_FragColor.rgb = floor(gl_FragColor.rgb * 23.0 + 0.5 + threshold) / 23.0;
      }`
    );
  };
}
