# 3D Physics & Motion (`@react-three/rapier`, Springs & Zero-Rerender `useFrame`)

Use `@react-three/rapier` for rigid-body collisions, orbital attractors, and interactive hero physics while preserving a strict 60 FPS frame budget.

## 1. `<Physics>` Inside `<Suspense>`

Rapier loads WebAssembly asynchronously. Always wrap `<Physics>` inside `<Suspense>` with a lightweight fallback so initial paint never stalls or throws:

```tsx
"use client";

import { Suspense } from "react";
import { Canvas } from "@react-three/fiber";
import { Environment, Lightformer } from "@react-three/drei";
import { Physics, RigidBody } from "@react-three/rapier";

export function PhysicsStage() {
  return (
    <Canvas
      dpr={[1, 2]}
      shadows
      camera={{ position: [0, 2, 8], fov: 45 }}
      onCreated={(state) => {
        const dom = ((state as { renderer?: { domElement?: HTMLCanvasElement }; gl?: { domElement?: HTMLCanvasElement } }).renderer ?? state.gl)?.domElement;
        dom?.addEventListener("webglcontextlost", (e) => e.preventDefault());
      }}
    >
      <Environment resolution={256}>
        <Lightformer form="rect" intensity={2.4} position={[4, 6, 4]} scale={[6, 4, 1]} color="#fff4e6" />
        <Lightformer form="ring" intensity={1.5} position={[-5, 2, -4]} scale={5} color="#66ccff" />
      </Environment>
      <directionalLight position={[5, 8, 5]} intensity={2.2} castShadow />
      <Suspense fallback={null}>
        <Physics gravity={[0, -9.81, 0]}>
          <RigidBody colliders="hull" restitution={0.65} friction={0.4}>
            <mesh castShadow>
              <icosahedronGeometry args={[0.9, 1]} />
              <meshStandardMaterial roughness={0.25} metalness={0.8} />
            </mesh>
          </RigidBody>
          <RigidBody type="fixed" colliders="cuboid">
            <mesh position={[0, -2, 0]} receiveShadow>
              <boxGeometry args={[12, 0.4, 12]} />
              <meshStandardMaterial roughness={0.8} />
            </mesh>
          </RigidBody>
        </Physics>
      </Suspense>
    </Canvas>
  );
}
```

## 2. Instanced Physics Budgets (`<InstancedRigidBodies>`)

Never render dozens of standalone `<RigidBody>` nodes inside `.map()`, which multiplies draw calls and React reconciliation work. Use `<InstancedRigidBodies>` + `<instancedMesh>` to keep swarms at **1 draw call**:

```tsx
import { useMemo } from "react";
import { InstancedRigidBodies, type InstancedRigidBodyProps } from "@react-three/rapier";

export function InstancedDebrisField({ count = 48 }: { count?: number }) {
  const instances = useMemo<InstancedRigidBodyProps[]>(() => {
    return Array.from({ length: count }, (_, i) => ({
      key: `body-${i}`,
      position: [(i % 6) * 0.9 - 2.2, 2 + Math.floor(i / 6) * 0.85, ((i * 3) % 5) - 2],
      rotation: [i * 0.2, i * 0.3, 0],
    }));
  }, [count]);

  return (
    <InstancedRigidBodies instances={instances} colliders="ball" restitution={0.7}>
      <instancedMesh args={[undefined, undefined, count]} castShadow>
        <icosahedronGeometry args={[0.28, 1]} />
        <meshStandardMaterial roughness={0.2} metalness={0.85} />
      </instancedMesh>
    </InstancedRigidBodies>
  );
}
```

## 3. Pointer & Spring Physics

Drive cursor interaction without React state updates:

- Project pointer NDC (`state.pointer.x`, `state.pointer.y`) onto an interaction plane or update a kinematic Rapier collider (`bodyRef.current.setNextKinematicTranslation(...)`) inside `useFrame`.
- Apply spring attraction/damping using exponential decay:
  `velocity += (target - current) * stiffness * dt; velocity *= Math.exp(-damping * dt); current += velocity * dt;`
- For non-kinematic bodies, apply bounded impulses (`applyImpulse({ x, y, z }, true)`) throttled by distance to pointer so bodies settle cleanly into sleep state.

## 4. Zero-Rerender `useFrame` Rule

Calling React `setState` inside `useFrame` triggers full component-tree reconciliation 60–120 times per second and destroys frame pacing.

- **Banned:** `useFrame(() => { setProgress(p); })` or `setActiveIndex(...)` inside `useFrame`.
- **Required:** Mutate `meshRef.current.rotation`, `materialRef.current.uniforms.uTime.value`, `instancedMesh.setMatrixAt(i, dummy.matrix)`, or Rapier `RigidBodyApi` refs directly. Only dispatch React state on discrete user events (`onClick`, pointer enter/leave, threshold crossings via a ref guard).
