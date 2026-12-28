# Performance Budgets & Three.js r188 Compliance

Enforce these budgets and API migrations on every 3D deliverable to maintain 60 FPS and zero runtime/bundle failures on Three.js r188+.

## 1. Hard Performance Budgets

| Metric | Budget | Enforcement Pattern |
|---|---|---|
| **Draw calls** | `< 60` per frame | Batch repeated meshes via `InstancedMesh` / `<InstancedRigidBodies>`; merge static geometry |
| **Pixel ratio** | `dpr={[1, 2]}` | Clamp `Math.min(window.devicePixelRatio, 2)` on `<Canvas>` or renderer |
| **Frame time** | `<= 16.6ms` (`60 FPS`) | Zero `setState` in `useFrame`; zero per-frame object allocations (`new THREE.Vector3()` outside `useFrame`) |
| **Triangles** | `<= 150k` visible | Use procedural LOD/subdivision caps; avoid high-poly meshes behind opaque panels |

## 2. Three.js r181–r188 Breaking Changes

Verify all imports and properties against Three.js r181–r188:

| Removed / Changed API | Status | Required Replacement |
|---|---|---|
| `GTAOPass`, `SSAOPass`, `SAOPass`, `SSRPass`, `TAARenderPass` | Removed addon passes (r188) | Use WebGPU TSL post-processing (`three/addons/tsl/display/*`) or `@react-three/postprocessing` N8AO/Bloom on WebGL2 |
| `Refractor`, `Water2`, `ProgressiveLightMap`, `SSRShader`, `ReflectorForSSRPass`, `WaterRefractionShader` | Removed legacy addons (r188) | Implement procedural TSL/GLSL refraction or `MeshPhysicalMaterial` (`transmission`) |
| `CubeUVReflectionMapping` | Removed constant (r187) | Use `PMREMGenerator` or `EquirectangularReflectionMapping` with procedural `<Environment>` |
| `LightProbe`, `LightProbeGenerator` | Deprecated / non-lighting (r188) | Remove or replace with procedural PMREM `<Environment>` (`<Lightformer>`/`RoomEnvironment`) + directional lights |
| `THREE.PostProcessing` | Renamed in r183+ | Migrate to `RenderPipeline` (`three/webgpu`) + `three/addons/tsl/display/*` |
| `new THREE.Clock()` | Deprecated in r183 | Migrate to `new THREE.Timer()` (`timer.connect(document)` + `timer.update()`) |
| `THREE.PCFSoftShadowMap` | Deprecated/removed in r186 | Use `THREE.PCFShadowMap` (inherently soft in r186+) |
| `renderAsync()` / `computeAsync()` | Deprecated in r181 | `await renderer.init()` once, then call synchronous `renderer.render()` / `renderer.compute()` |
| `rangeFog`, `viewportResolution` | Removed in r186 | Migrate to `densityFogFactor` and `screenSize` from `three/tsl` |
| `trackTimestamp` | Deprecated/removed | Migrate GPU profiling to `GPUTimer` |
| `<Environment preset="...">` | Remote CDN `.hdr` fetch | Use procedural `<Environment resolution={256}><Lightformer ... /></Environment>` or `RoomEnvironment` |

## 3. PBR Specular Blowout Warning (`AmbientLight` / `HemisphereLight`)

Using high-intensity `AmbientLight` or `HemisphereLight` without an environment map (`scene.environment` / `<Environment>`) floods diffuse irradiance uniformly across metallic and clearcoat surfaces, blowing out specular highlights and flattening depth.

- **Avoid:** Bare `<ambientLight intensity={1.2} />` or `<hemisphereLight intensity={1.5} />` as the primary light rig on `MeshStandardMaterial` / `MeshPhysicalMaterial`.
- **Use instead:** Attach an environment map (`<Environment>` / `PMREMGenerator`), keep fill `ambientLight` at `<= 0.15` (or omit it), and shape contrast with a directional key light + cool/warm rim light.

## 4. Imperative Resource Disposal Checklist

Declarative R3F JSX elements auto-dispose on unmount, **but any imperative `new THREE.*` allocation MUST be disposed explicitly**:

```tsx
useEffect(() => {
  const geometry = new THREE.IcosahedronGeometry(1.2, 4);
  const material = new THREE.ShaderMaterial({ vertexShader, fragmentShader, uniforms });
  const texture = new THREE.DataTexture(data, 64, 64);
  texture.needsUpdate = true;

  return () => {
    geometry.dispose();
    material.dispose();
    texture.dispose();
  };
}, []);
```

- Always dispose `WebGLRenderTarget`, `BufferGeometry`, `Material`, `Texture`, and custom `WebGLRenderer` instances on unmount.

## 5. Context Loss & Reduced-Motion Fallbacks

- Attach cross-version R3F v9/v10-safe listeners via `onCreated={(state) => { const dom = (state.renderer ?? state.gl)?.domElement; dom?.addEventListener("webglcontextlost", (e) => e.preventDefault()); }}` (using `state.renderer ?? state.gl` avoids `TypeError` when `state.renderer` is undefined in R3F v9 or `state.gl` is null in R3F v10 WebGPU).
- Detect `prefers-reduced-motion: reduce` and WebGL unavailability cleanly so mobile/low-power devices fall back to a static poster frame without throwing uncaught exceptions.
