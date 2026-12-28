# 3D Scene Archetypes, Studio Lighting & Art Direction

Use this guide when designing interactive 3D websites, shader heroes, and product stages so Three.js / R3F scenes look like studio-lit interactive craft rather than flat primitive demos.

## 1. Studio Lighting Rig (Zero External `.hdr` Files)

Never light PBR glass or brushed metal with flat `AmbientLight` alone. Generate a procedural HDR softbox studio environment using `PMREMGenerator` + `RoomEnvironment` (or R3F `<Environment resolution={256}>` with `<Lightformer>` panels):

```tsx
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.15;
renderer.outputColorSpace = THREE.SRGBColorSpace;

const pmrem = new THREE.PMREMGenerator(renderer);
const roomEnv = new RoomEnvironment();
const envTarget = pmrem.fromScene(roomEnv, 0.04);
scene.environment = envTarget.texture;
scene.environmentIntensity = 1.1;

// Shape silhouettes with directional key + opposing cool/warm rim lights
const keyLight = new THREE.DirectionalLight(0xfff4e6, 2.2);
keyLight.position.set(5, 6, 4);
const rimLight = new THREE.DirectionalLight(0x66ccff, 1.6);
rimLight.position.set(-5, 2, -4);
scene.add(keyLight, rimLight);

// Always dispose roomEnv, envTarget, and pmrem on unmount
```

- **Selective Bloom:** Keep `luminanceThreshold >= 0.85` (WebGL2 `EffectComposer` or WebGPU `RenderPipeline` bloom node) so only crisp specular edges and emissive accents glow—never wash out the whole scene.
- **Horizon Melt:** Match `scene.fog` (or TSL `densityFogFactor`) to `scene.background` so procedural terrain planes fade cleanly into the backdrop with no hard rectangle seams.

## 2. Five Viral 3D Scene Archetypes

Pick **one** primary archetype matching the brand tone (avoid generic dark-purple spinning cubes):

### A. Faceted Refractive Prism / Crystal Hero
- **Visual signature:** High-contrast faceted glass polyhedron (`IcosahedronGeometry(1.3, 0)` with flat normals, or multi-ring sculptural `TorusKnotGeometry`) framed behind or beside editorial display typography.
- **Material recipe:** `MeshPhysicalMaterial` with `transmission: 1.0`, `thickness: 1.4`, `ior: 1.5`, `dispersion: 0.45`, `roughness: 0.06`, `iridescence: 0.85`, `iridescenceIOR: 1.3`, `clearcoat: 1.0`, paired with brushed dark anodized titanium orbital rings (`metalness: 0.92`, `roughness: 0.22`).

### B. Interactive Frosted Glass Pedestal / Theme Switcher
- **Visual signature:** Clean light or dark cyclorama stage with floating frosted glass modules (`RoundedBoxGeometry` or beveled `ExtrudeGeometry`) above a circular plinth casting tinted bounce light.
- **Interaction:** Bottom compact theme pills (`Ocean`, `Amber`, `Obsidian`) smoothly lerp emissive/tint uniforms inside `useFrame` via refs (zero React re-renders on the frame loop).

### C. Morphing GPU Particle Sculpture & Editorial Ribbon
- **Visual signature:** Works on **both** light editorial stone canvases (`#EFECE6` / `#FAFAFA`) and dark canvases. A single `BufferGeometry` stores 2–4 procedural target shapes (`Torus`, `Ribbon`, `Diamond`, `Lattice`) as vertex attributes (`aTargetA`, `aTargetB`) and blends them via `uMorph` in the vertex shader with cursor curl-noise repulsion.
- **Budget:** `2,000`–`6,000` particles on desktop (`<= 1,000` on mobile), `depthWrite: false`, smooth radial falloff in fragment shader.

### D. Instanced Orbital Sphere Cluster (Physics / Spring Swarm)
- **Visual signature:** 48–120 glossy metallic and glass spheres clustered around an emissive core using a single `InstancedMesh` (1 draw call) or `<InstancedRigidBodies>`, parting smoothly around the pointer raycast target and springing back.

### E. Topographical Parallax Slab & Shader Silk
- **Visual signature:** Monochrome or muted editorial palette with a tilted displacement terrain plane (multi-octave FBM noise) or domain-warped liquid-metal silk plane reacting to smoothed pointer velocity (`uMouse`, `uVelocity`), finished with subtle fragment dithering/grain to prevent 8-bit color banding.

## 3. HTML-Over-WebGL Art Direction Rules

- **Asymmetric composition:** Offset the 3D focal object into the right 55% or lower spotlight zone when pairing with left-aligned hero headlines; use a subtle radial contrast scrim behind text so readability stays `>= 4.5:1` over moving highlights.
- **No scroll traps:** Keep the fixed full-viewport canvas container at `pointer-events: none` and track pointer parallax on `window` (`pointermove`) so vertical page scroll always works naturally; enable direct canvas orbit drag only inside explicit configurator stages.
- **Theme diversity:** Match the brand rather than defaulting to neon purple—pair warm stone/ivory light scenes with dark ink typography, or deep carbon obsidian (`#090b10`) with calibrated cyan/amber/ivory specular accents.
- **Multi-part hierarchy:** Combine one hero focal sculpture + one subtle secondary framing element (machined orbital rings, instanced micro-particles, or horizon contour grid) instead of dropping a single bare primitive in an empty void.
