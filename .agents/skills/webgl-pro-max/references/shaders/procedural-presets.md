# Procedural Shader Presets (GLSL + TSL)

Use these four procedural shader archetypes when `SHADER_COMPLEXITY >= 2`. Keep Path A (WebGL2 GLSL `ShaderMaterial`) strictly separate from Path B (WebGPU TSL `three/tsl` node materials).

## 1. Iridescent Liquid Glass

### WebGL2 GLSL (`ShaderMaterial`)

```tsx
import * as THREE from "three";

export const glassVertexShader = /* glsl */ `
  uniform float uTime;
  varying vec3 vNormalV;
  varying vec3 vViewDir;

  void main() {
    vec3 displaced = position + normal * (sin(position.y * 3.0 + uTime * 1.4) * 0.06);
    vec4 mvPos = modelViewMatrix * vec4(displaced, 1.0);
    vNormalV = normalize(normalMatrix * normal);
    vViewDir = normalize(-mvPos.xyz);
    gl_Position = projectionMatrix * mvPos;
  }
`;

export const glassFragmentShader = /* glsl */ `
  uniform float uTime;
  varying vec3 vNormalV;
  varying vec3 vViewDir;

  void main() {
    float fresnel = pow(1.0 - max(dot(normalize(vNormalV), normalize(vViewDir)), 0.0), 3.0);
    vec3 spectrum = 0.5 + 0.5 * cos(uTime * 0.6 + fresnel * 6.28318 + vec3(0.0, 2.094, 4.188));
    vec3 base = mix(vec3(0.05, 0.07, 0.14), spectrum, fresnel * 0.85);
    gl_FragColor = vec4(base, 0.92);
  }
`;

export function createGlassMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: glassVertexShader,
    fragmentShader: glassFragmentShader,
    uniforms: { uTime: { value: 0 } },
    transparent: true,
  });
}
```

### WebGPU TSL Notes (`three/tsl`)

- Use `MeshPhysicalNodeMaterial` with `iridescence: 1.0`, `transmission: 0.9`, `roughness: 0.08`, and displace `positionNode` via `positionLocal.add(normalLocal.mul(sin(positionLocal.y.mul(3.0).add(time)).mul(0.06)))`.
- Drive Fresnel rim color with `dot(normalView, positionViewDirection).oneMinus().pow(3.0)`.

## 2. Simplex Noise Terrain

### WebGL2 GLSL (`ShaderMaterial`)

```glsl
// Vertex displacement using deterministic 2D gradient noise
float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float valueNoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash21(i), hash21(i + vec2(1.0, 0.0)), u.x),
    mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}
```

- Sample two octaves (`0.65 * n1 + 0.35 * n2`) in the vertex shader on a `PlaneGeometry(24, 24, 96, 96)` rotated `-Math.PI / 2`, pass elevation `vHeight` to the fragment shader, and blend contour lines with `smoothstep`.
- **WebGPU TSL Note:** Import `mx_noise_float` from `three/tsl` and displace `positionLocal.add(vec3(0, mx_noise_float(positionLocal.xz.mul(0.35).add(time.mul(0.2))), 0))`.

## 3. GPU Particle Field

Keep particle updates entirely on the GPU so CPU overhead stays near zero:

```tsx
const vertexShader = /* glsl */ `
  uniform float uTime;
  uniform float uPixelRatio;
  attribute float aScale;
  attribute vec3 aPhase;
  varying float vAlpha;

  void main() {
    vec3 pos = position;
    pos.y += sin(uTime * 0.8 + aPhase.x) * 0.35;
    pos.x += cos(uTime * 0.6 + aPhase.y) * 0.25;
    vec4 mvPos = modelViewMatrix * vec4(pos, 1.0);
    gl_PointSize = clamp((42.0 * aScale * uPixelRatio) / max(-mvPos.z, 0.5), 1.5, 24.0);
    vAlpha = smoothstep(26.0, 4.0, -mvPos.z);
    gl_Position = projectionMatrix * mvPos;
  }
export const particleFragmentShader = /* glsl */ `
  uniform vec3 uColor;
  varying float vAlpha;

  void main() {
    float dist = length(gl_PointCoord - vec2(0.5));
    if (dist > 0.5) discard;
    float softDisc = smoothstep(0.5, 0.08, dist);
    gl_FragColor = vec4(uColor, softDisc * vAlpha);
  }
`;
```

- **Budget:** Cap point counts (`1500`–`4000` on desktop, `<= 800` on mobile) and set `depthWrite={false}` + `transparent` + `AdditiveBlending`.
- **WebGPU TSL Note:** Use `InstancedMesh` with `SpriteNodeMaterial` and `positionNode` driven by `instanceIndex` hashes instead of legacy `gl_PointSize` (WebGPU points are fixed at `1px`).

## 4. Volumetric Atmospheric Fog

- **WebGL2 GLSL:** Render an inverted back-face sphere (`THREE.BackSide`, `depthWrite: false`, `transparent: true`) around the hero stage using view-space vectors (`vNormalV = normalize(normalMatrix * normal)`, `vViewDir = normalize(-mvPos.xyz)`) with smooth radial falloff `pow(1.0 - abs(dot(normalize(vNormalV), normalize(vViewDir))), 2.5)` blended with `scene.fog = new THREE.FogExp2(0x060812, 0.045)`.
- **WebGPU TSL:** Import `fog`, `color`, and `densityFogFactor` from `'three/tsl'` and assign `scene.fogNode = fog(color(0x060812), densityFogFactor(0.045))` (or compose height mist inside `RenderPipeline`).

## Cleanup Checklist

- Dispose every imperatively created `ShaderMaterial`, `BufferGeometry`, and `DataTexture` inside `useEffect(() => () => { ...dispose(); }, [])`.
