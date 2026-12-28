import { Suspense, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment, Lightformer } from "@react-three/drei";
import { InstancedRigidBodies, Physics, type InstancedRigidBodyProps } from "@react-three/rapier";
import { color, densityFogFactor, fog } from "three/tsl";

function ProceduralFog() {
  const { scene } = useThree();

  useEffect(() => {
    const tslScene = scene as THREE.Scene & { fogNode?: unknown };
    tslScene.fogNode = fog(color(0x060812), densityFogFactor(0.045));
    return () => {
      tslScene.fogNode = null;
    };
  }, [scene]);

  return null;
}

function ProceduralSwarm({ count = 24 }: { count?: number }) {
  const meshRef = useRef<THREE.InstancedMesh>(null);

  const instances = useMemo<InstancedRigidBodyProps[]>(() => {
    return Array.from({ length: count }, (_, i) => {
      const angle = (i / count) * Math.PI * 2;
      const radius = 2.4 + (i % 3) * 0.55;
      return {
        key: `swarm-${i}`,
        position: [Math.cos(angle) * radius, ((i % 4) - 1.5) * 0.65, Math.sin(angle) * radius],
        rotation: [i * 0.25, i * 0.4, 0],
      };
    });
  }, [count]);

  useFrame((_, delta) => {
    if (meshRef.current) {
      meshRef.current.rotation.y += Math.min(delta, 0.05) * 0.25;
    }
  });

  return (
    <InstancedRigidBodies instances={instances} colliders="ball" restitution={0.65}>
      <instancedMesh ref={meshRef} args={[undefined, undefined, count]}>
        <icosahedronGeometry args={[0.36, 2]} />
        <meshStandardMaterial metalness={0.8} roughness={0.2} />
      </instancedMesh>
    </InstancedRigidBodies>
  );
}

export function ProductionStage() {
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  return (
    <Canvas
      dpr={[1, 2]}
      onCreated={(state) => {
        const dom = (
          (state as { renderer?: { domElement?: HTMLCanvasElement }; gl?: { domElement?: HTMLCanvasElement } })
            .renderer ?? state.gl
        )?.domElement;
        dom?.addEventListener("webglcontextlost", (e: Event) => e.preventDefault());
      }}
    >
      <ProceduralFog />
      <Environment resolution={256}>
        <Lightformer form="rect" intensity={2.4} position={[4, 6, 4]} scale={[6, 4, 1]} color="#fff4e6" />
        <Lightformer form="ring" intensity={1.6} position={[-5, 2, -4]} scale={5} color="#66ccff" />
      </Environment>
      <directionalLight position={[4, 6, 4]} intensity={2.0} />
      <Suspense fallback={null}>
        <Physics paused={reduced}>
          <ProceduralSwarm count={24} />
        </Physics>
      </Suspense>
    </Canvas>
  );
}
