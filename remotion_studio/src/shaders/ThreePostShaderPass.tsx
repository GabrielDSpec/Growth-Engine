import React, { useEffect, useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import type { ShaderParams } from '../types';

const VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

const FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D tDiffuse;
  uniform vec2 uResolution;
  uniform float uFrame;
  uniform float uFps;
  uniform float uGrain;
  uniform float uVignette;
  uniform float uChromatic;
  uniform float uScanlines;
  uniform float uCrtCurvature;
  uniform float uDithering;
  uniform float uColorQuantize;
  uniform float uBloom;
  uniform float uHalftone;
  uniform float uSelectiveRed;
  uniform float uSpotlight;
  uniform float uTemperature;
  uniform float uCutGlitch;
  uniform float uTealOrange;
  uniform float uNightVision;

  varying vec2 vUv;

  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }

  // Matriz Bayer 4x4 deterministica sem arrays indexados dinamicamente (compativel WebGL1/ANGLE/SwiftShader)
  float bayer4x4(vec2 coord) {
    float x = mod(floor(coord.x), 4.0);
    float y = mod(floor(coord.y), 4.0);
    float idx = y * 4.0 + x;
    if (idx < 0.5) return 0.0 / 16.0;
    if (idx < 1.5) return 8.0 / 16.0;
    if (idx < 2.5) return 2.0 / 16.0;
    if (idx < 3.5) return 10.0 / 16.0;
    if (idx < 4.5) return 12.0 / 16.0;
    if (idx < 5.5) return 4.0 / 16.0;
    if (idx < 6.5) return 14.0 / 16.0;
    if (idx < 7.5) return 6.0 / 16.0;
    if (idx < 8.5) return 3.0 / 16.0;
    if (idx < 9.5) return 11.0 / 16.0;
    if (idx < 10.5) return 1.0 / 16.0;
    if (idx < 11.5) return 9.0 / 16.0;
    if (idx < 12.5) return 15.0 / 16.0;
    if (idx < 13.5) return 7.0 / 16.0;
    if (idx < 14.5) return 13.0 / 16.0;
    return 5.0 / 16.0;
  }

  vec2 applyCrtCurvature(vec2 uv, float amount) {
    vec2 centered = uv * 2.0 - 1.0;
    vec2 offset = centered.yx / mix(8.0, 2.8, clamp(amount, 0.0, 1.0));
    centered = centered + centered * offset * offset;
    return centered * 0.5 + 0.5;
  }

  void main() {
    float timeSec = uFrame / max(1.0, uFps);
    vec2 uv = vUv;

    // 1. Curvatura CRT
    if (uCrtCurvature > 0.001) {
      uv = applyCrtCurvature(uv, uCrtCurvature);
      if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
        gl_FragColor = vec4(0.015, 0.015, 0.02, 1.0);
        return;
      }
    }

    // 2. Onda de tracking VHS + glitch nos cortes
    if (uCutGlitch > 0.001 || uScanlines > 0.25) {
      float band = sin(uv.y * 28.0 + uFrame * 0.65);
      float tear = step(0.88, hash12(vec2(floor(uv.y * 40.0), uFrame))) * uCutGlitch * 0.032;
      float vhsDrift = (uScanlines > 0.25 ? band * 0.0012 * uScanlines : 0.0);
      uv.x = clamp(uv.x + tear + vhsDrift, 0.0, 1.0);
    }

    // 3. Pixelizacao sutil quando Bayer dithering forte esta ativo (PS1/Indie)
    vec2 sampleUv = uv;
    float pixelStep = uDithering > 0.35 ? 2.5 : 1.0;
    if (pixelStep > 1.01) {
      vec2 grid = uResolution / pixelStep;
      sampleUv = (floor(uv * grid) + 0.5) / grid;
    }

    // 4. Aberracao cromatica RGB (reforcada nos cortes)
    // Converte linear -> sRGB pois renderizar em WebGLRenderTarget no Three.js entrega valores lineares
    float chroma = (uChromatic * 0.0055) + (uCutGlitch * 0.009);
    vec4 baseSample = texture2D(tDiffuse, sampleUv);
    vec3 color = baseSample.rgb;
    if (chroma > 0.0001) {
      float r = texture2D(tDiffuse, clamp(sampleUv + vec2(chroma, 0.0), 0.0, 1.0)).r;
      float b = texture2D(tDiffuse, clamp(sampleUv - vec2(chroma, 0.0), 0.0, 1.0)).b;
      color = vec3(r, color.g, b);
    }

    // 5. Bloom aproximado em 1 pass (8 taps radiais sobre areas brilhantes em espaco linear)
    if (uBloom > 0.001) {
      vec3 glow = vec3(0.0);
      vec2 texel = (1.0 / max(uResolution, vec2(1.0))) * (2.5 + uBloom * 4.5);
      vec2 dirs[8];
      dirs[0] = vec2(1.0, 0.0);
      dirs[1] = vec2(-1.0, 0.0);
      dirs[2] = vec2(0.0, 1.0);
      dirs[3] = vec2(0.0, -1.0);
      dirs[4] = vec2(0.707, 0.707);
      dirs[5] = vec2(-0.707, 0.707);
      dirs[6] = vec2(0.707, -0.707);
      dirs[7] = vec2(-0.707, -0.707);
      for (int i = 0; i < 8; i++) {
        vec3 s = texture2D(tDiffuse, clamp(sampleUv + dirs[i] * texel, 0.0, 1.0)).rgb;
        float lum = dot(s, vec3(0.299, 0.587, 0.114));
        glow += s * smoothstep(0.32, 0.90, lum);
      }
      color += (glow / 8.0) * uBloom * 0.9;
    }

    // Conversao Linear -> sRGB (evita esmagamento de sombras para preto absoluto no WebGLRenderTarget)
    color = pow(max(color, vec3(0.0)), vec3(1.0 / 2.2));

    // 6. Noir com destaque seletivo em vermelho carmesim
    if (uSelectiveRed > 0.001) {
      float luma = dot(color, vec3(0.299, 0.587, 0.114));
      float contrastLuma = clamp((luma - 0.5) * 1.38 + 0.48, 0.0, 1.0);
      vec3 mono = vec3(contrastLuma);
      float redDominance = smoothstep(0.10, 0.30, color.r - max(color.g, color.b));
      vec3 crimson = vec3(min(1.0, color.r * 1.25), color.g * 0.25, color.b * 0.25);
      vec3 noirColor = mix(mono, crimson, redDominance);
      color = mix(color, noirColor, uSelectiveRed);
    }

    // 7. Holofote tungstenio animado
    if (uSpotlight > 0.001) {
      vec2 spotCenter = vec2(0.5 + sin(timeSec * 0.65) * 0.16, 0.48 + cos(timeSec * 0.45) * 0.10);
      float d = distance(uv, spotCenter);
      float beam = smoothstep(0.78, 0.08, d);
      color *= mix(0.68, 1.24, beam * uSpotlight + (1.0 - uSpotlight));
      color += vec3(0.08, 0.05, 0.02) * beam * uSpotlight;
    }

    // 8. Temperatura de cor (0.5 neutro, <0.5 frio, >0.5 quente) + Teal&Orange + NightVision CCTV
    float tempDelta = (uTemperature - 0.5) * 0.32;
    color.r = clamp(color.r + tempDelta, 0.0, 1.0);
    color.b = clamp(color.b - tempDelta, 0.0, 1.0);

    if (uTealOrange > 0.001) {
      float lumTo = dot(color, vec3(0.299, 0.587, 0.114));
      vec3 tealShadow = vec3(color.r * 0.78, color.g * 1.04, min(1.0, color.b * 1.18 + 0.04));
      vec3 orangeHigh = vec3(min(1.0, color.r * 1.18 + 0.05), min(1.0, color.g * 1.04), color.b * 0.80);
      vec3 graded = mix(tealShadow, orangeHigh, smoothstep(0.25, 0.78, lumTo));
      color = mix(color, graded, uTealOrange * 0.75);
    }

    if (uNightVision > 0.001) {
      float lumNv = dot(color, vec3(0.299, 0.587, 0.114));
      vec3 nv = vec3(lumNv * 0.38, min(1.0, lumNv * 1.24 + 0.04), lumNv * 0.44);
      color = mix(color, nv, uNightVision * 0.85);
    }

    // 9. Bayer 4x4 Ordered Dithering + Quantizacao de paleta (PS1/Indie)
    if (uDithering > 0.001) {
      float levels = max(3.0, uColorQuantize > 1.0 ? uColorQuantize : 6.0);
      float threshold = bayer4x4(floor(gl_FragCoord.xy / pixelStep)) - 0.5;
      vec3 dithered = floor((color + threshold * (0.95 / levels)) * levels + 0.5) / levels;
      color = mix(color, clamp(dithered, 0.0, 1.0), uDithering);
    }

    // 10. Scanlines CRT/Tech
    if (uScanlines > 0.001) {
      float scan = sin(uv.y * uResolution.y * 1.15) * 0.5 + 0.5;
      color *= 1.0 - (uScanlines * 0.34 * (1.0 - scan));
    }

    // 11. Halftone sutil
    if (uHalftone > 0.001) {
      vec2 cell = fract(gl_FragCoord.xy / 6.0) - 0.5;
      float dotMask = smoothstep(0.32, 0.20, length(cell));
      color = mix(color, color * (0.86 + 0.14 * dotMask), uHalftone);
    }

    // 12. Film grain procedural deterministico
    if (uGrain > 0.001) {
      float n = hash12(floor(gl_FragCoord.xy) + vec2(uFrame * 17.0, uFrame * 31.0)) - 0.5;
      color += vec3(n * uGrain * 0.28);
    }

    // 13. Vinheta suave (preserva legibilidade nas bordas)
    if (uVignette > 0.001) {
      float dist = distance(uv, vec2(0.5));
      float vig = smoothstep(1.05, 0.34, dist);
      color *= mix(1.0, max(0.32, vig), uVignette * 0.75);
    }

    gl_FragColor = vec4(clamp(color, 0.0, 1.0), baseSample.a);
  }
`;

export const ThreePostShaderPass: React.FC<{
  shader: ShaderParams;
  frame: number;
  fps: number;
  cutGlitch: number;
}> = ({ shader, frame, fps, cutGlitch }) => {
  const { gl, scene, camera, size } = useThree();
  const dpr = gl.getPixelRatio ? gl.getPixelRatio() : 1;

  const targetWidth = Math.max(1, Math.floor(size.width * dpr));
  const targetHeight = Math.max(1, Math.floor(size.height * dpr));

  const renderTarget = useMemo(() => {
    return new THREE.WebGLRenderTarget(targetWidth, targetHeight, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      depthBuffer: true,
      stencilBuffer: false,
    });
  }, [targetWidth, targetHeight]);

  const { postScene, postCamera, material, geometry } = useMemo(() => {
    const pScene = new THREE.Scene();
    const pCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const geom = new THREE.PlaneGeometry(2, 2);
    const mat = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      depthTest: false,
      depthWrite: false,
      transparent: true,
      uniforms: {
        tDiffuse: { value: null },
        uResolution: { value: new THREE.Vector2(targetWidth, targetHeight) },
        uFrame: { value: 0 },
        uFps: { value: 30 },
        uGrain: { value: 0 },
        uVignette: { value: 0 },
        uChromatic: { value: 0 },
        uScanlines: { value: 0 },
        uCrtCurvature: { value: 0 },
        uDithering: { value: 0 },
        uColorQuantize: { value: 0 },
        uBloom: { value: 0 },
        uHalftone: { value: 0 },
        uSelectiveRed: { value: 0 },
        uSpotlight: { value: 0 },
        uTemperature: { value: 0.5 },
        uCutGlitch: { value: 0 },
        uTealOrange: { value: 0 },
        uNightVision: { value: 0 },
      },
    });
    const quad = new THREE.Mesh(geom, mat);
    pScene.add(quad);
    return { postScene: pScene, postCamera: pCam, material: mat, geometry: geom };
  }, []);

  useEffect(() => {
    return () => {
      renderTarget.dispose();
    };
  }, [renderTarget]);

  useEffect(() => {
    return () => {
      geometry.dispose();
      material.dispose();
    };
  }, [geometry, material]);

  useFrame((state) => {
    if (!shader || shader.mode === 'none') {
      state.gl.setRenderTarget(null);
      state.gl.render(state.scene, state.camera);
      return;
    }

    material.uniforms.tDiffuse.value = renderTarget.texture;
    material.uniforms.uResolution.value.set(targetWidth, targetHeight);
    material.uniforms.uFrame.value = frame;
    material.uniforms.uFps.value = fps;
    material.uniforms.uGrain.value = Number(shader.grain || 0);
    material.uniforms.uVignette.value = Number(shader.vignette || 0);
    material.uniforms.uChromatic.value = Number(shader.chromaticAberration || 0);
    material.uniforms.uScanlines.value = Number(shader.scanlines || 0);
    material.uniforms.uCrtCurvature.value = Number(shader.crtCurvature || 0);
    material.uniforms.uDithering.value = Number(shader.dithering || 0);
    material.uniforms.uColorQuantize.value = Number(shader.colorQuantize || 0);
    material.uniforms.uBloom.value = Number(shader.bloom || 0);
    material.uniforms.uHalftone.value = Number(shader.halftone || 0);
    material.uniforms.uSelectiveRed.value = Number(shader.selectiveRed || 0);
    material.uniforms.uSpotlight.value = Number(shader.spotlight || 0);
    material.uniforms.uTemperature.value = Number(
      shader.temperature !== undefined ? shader.temperature : 0.5
    );
    material.uniforms.uCutGlitch.value = Number(cutGlitch || 0);
    material.uniforms.uTealOrange.value = Number(shader.tealOrange || 0);
    material.uniforms.uNightVision.value = Number(shader.nightVision || 0);

    state.gl.setRenderTarget(renderTarget);
    state.gl.clear();
    state.gl.render(scene, camera);
    state.gl.setRenderTarget(null);
    state.gl.render(postScene, postCamera);
  }, 1);

  return null;
};
