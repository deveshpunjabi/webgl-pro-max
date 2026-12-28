import * as THREE from "three";
import { SSAOPass } from "three/addons/postprocessing/SSAOPass.js";
import { LightProbe } from "three";
import { EffectComposer } from "@react-three/postprocessing";
import { WebGPURenderer } from "three/webgpu";
import { viewportResolution } from "three/tsl";
import { useFrame } from "@react-three/fiber";
import { Environment } from "@react-three/drei";

export function BrokenHero({ setProgress }: { setProgress: (v: number) => void }) {
  const mat = new THREE.ShaderMaterial({});
  const clock = new THREE.Clock();
  const shadowType = THREE.PCFSoftShadowMap;
  const url = "https://cdn.example.com/models/product.glb";
  useFrame((_, delta) => {
    setProgress(delta);
  });
  return (
    <EffectComposer>
      <Environment preset="studio" />
      <mesh
        material={mat}
        userData={{ url, pass: SSAOPass, probe: LightProbe, gpu: WebGPURenderer, clock, shadowType, viewportResolution }}
      />
    </EffectComposer>
  );
}
