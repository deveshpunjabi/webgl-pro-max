# Vanilla Three.js r188 (Zero React / Path 0)

Use this path when `package.json` depends on `three` without `@react-three/fiber` (Vite, Astro, plain TypeScript/JavaScript, or single-file HTML demos).

## 1. Renderer Initialization (WebGPURenderer or WebGLRenderer)

- **WebGPU with automatic WebGL2 fallback (`three/webgpu`):** Instantiate `WebGPURenderer`, `await renderer.init()` once at startup, then render synchronously via `renderer.setAnimationLoop(...)` (never call deprecated `renderAsync()`/`computeAsync()`).
- **WebGL2 (`three`):** Instantiate `WebGLRenderer({ antialias: true, powerPreference: "high-performance" })`, clamp pixel ratio `Math.min(window.devicePixelRatio, 2)`, set `THREE.ACESFilmicToneMapping`, `THREE.SRGBColorSpace`, and `THREE.PCFShadowMap` (never removed `PCFSoftShadowMap`).

## 2. Production Lifecycle Template (`THREE.Timer`, Procedural IBL, `ResizeObserver`, Teardown)

```ts
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export function mountThreeStage(container: HTMLElement): () => void {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x090b10);
  scene.fog = new THREE.FogExp2(0x090b10, 0.045);

  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(0, 1.2, 6.2);

  // Procedural HDR studio IBL (zero external .hdr CDN fetches)
  const pmrem = new THREE.PMREMGenerator(renderer);
  const roomEnv = new RoomEnvironment();
  const envTarget = pmrem.fromScene(roomEnv, 0.04);
  scene.environment = envTarget.texture;
  scene.environmentIntensity = 1.1;

  const keyLight = new THREE.DirectionalLight(0xfff4e6, 2.2);
  keyLight.position.set(5, 6, 4);
  const rimLight = new THREE.DirectionalLight(0x66ccff, 1.4);
  rimLight.position.set(-5, 2, -4);
  scene.add(keyLight, rimLight);

  const geometry = new THREE.TorusKnotGeometry(1.1, 0.34, 160, 32);
  const material = new THREE.MeshPhysicalMaterial({
    color: 0xdbeafe,
    roughness: 0.12,
    metalness: 0.15,
    transmission: 0.9,
    thickness: 1.2,
    ior: 1.45,
    iridescence: 0.8,
  });
  const hero = new THREE.Mesh(geometry, material);
  scene.add(hero);

  const resize = () => {
    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  };
  const ro = new ResizeObserver(resize);
  ro.observe(container);
  resize();

  const onContextLost = (e: Event) => {
    e.preventDefault();
    renderer.setAnimationLoop(null);
  };
  const onContextRestored = () => {
    renderer.render(scene, camera);
  };
  renderer.domElement.addEventListener("webglcontextlost", onContextLost);
  renderer.domElement.addEventListener("webglcontextrestored", onContextRestored);

  const timer = new THREE.Timer();
  timer.connect(document);

  if (reduced) {
    renderer.render(scene, camera);
  } else {
    renderer.setAnimationLoop(() => {
      timer.update();
      const dt = Math.min(timer.getDelta(), 0.05);
      hero.rotation.y += dt * 0.45;
      renderer.render(scene, camera);
    });
  }

  return () => {
    renderer.setAnimationLoop(null);
    timer.dispose();
    ro.disconnect();
    renderer.domElement.removeEventListener("webglcontextlost", onContextLost);
    renderer.domElement.removeEventListener("webglcontextrestored", onContextRestored);
    geometry.dispose();
    material.dispose();
    envTarget.dispose();
    roomEnv.dispose();
    pmrem.dispose();
    renderer.dispose();
    renderer.domElement.remove();
  };
}
```

## 3. Vanilla Verification Checklist

- Replace `new THREE.Clock()` with `new THREE.Timer()` (`timer.connect(document)` prevents tab-switch delta spikes).
- Always dispose every geometry, material, render target (`envTarget`), `RoomEnvironment`, `PMREMGenerator`, `Timer`, and `renderer` inside the cleanup callback.
