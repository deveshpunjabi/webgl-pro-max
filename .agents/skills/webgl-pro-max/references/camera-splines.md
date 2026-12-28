# Camera Splines (GSAP ScrollTrigger + CatmullRomCurve3)

Use scroll-scrubbed spline rigs when `CINEMA_LEVEL >= 2` to guide the viewer smoothly across 3D waypoints without triggering React re-renders.

## Architecture Principles

1. **Decouple Scroll from React State:** Write GSAP `ScrollTrigger` progress (`0` to `1`) into a mutable `progressRef = useRef(0)` — never `useState`.
2. **Sample Curve in `useFrame`:** Evaluate `curve.getPointAt(t)` and `lookCurve.getPointAt(t)` inside `useFrame`, then apply frame-rate-independent damping (`1 - Math.exp(-lambda * delta)`).
3. **Reduced-Motion Safety:** When `prefers-reduced-motion: reduce` matches, snap directly to discrete resting poses or render the static hero pose without scrub interpolation.

## R3F Camera Rig Pattern

```tsx
"use client";

import { useEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

const WAYPOINTS = [
  new THREE.Vector3(0, 1.4, 7.5),
  new THREE.Vector3(3.2, 2.0, 4.8),
  new THREE.Vector3(-2.6, 1.1, 3.6),
  new THREE.Vector3(0, 0.9, 5.2),
];

const LOOK_TARGETS = [
  new THREE.Vector3(0, 0.4, 0),
  new THREE.Vector3(0.4, 0.6, 0),
  new THREE.Vector3(-0.3, 0.3, 0),
  new THREE.Vector3(0, 0.4, 0),
];

export function ScrollCameraRig({ triggerSelector }: { triggerSelector: string }) {
  const { camera } = useThree();
  const progressRef = useRef(0);
  const smoothedProgress = useRef(0);
  const reducedMotionRef = useRef(false);

  const posCurve = useMemo(() => new THREE.CatmullRomCurve3(WAYPOINTS, false, "catmullrom", 0.5), []);
  const lookCurve = useMemo(() => new THREE.CatmullRomCurve3(LOOK_TARGETS, false, "catmullrom", 0.5), []);
  const tmpPos = useMemo(() => new THREE.Vector3(), []);
  const tmpLook = useMemo(() => new THREE.Vector3(), []);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    reducedMotionRef.current = mq.matches;

    if (mq.matches) {
      camera.position.copy(WAYPOINTS[0]);
      camera.lookAt(LOOK_TARGETS[0]);
      return;
    }

    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        trigger: triggerSelector,
        start: "top top",
        end: "bottom bottom",
        scrub: 0.6,
        onUpdate: (self) => {
          progressRef.current = THREE.MathUtils.clamp(self.progress, 0, 1);
        },
      });
    });

    return () => {
      ctx.revert();
    };
  }, [camera, triggerSelector]);

  useFrame((_, rawDelta) => {
    if (reducedMotionRef.current) return;
    const delta = Math.min(rawDelta, 0.05);
    const alpha = 1 - Math.exp(-7 * delta);
    smoothedProgress.current = THREE.MathUtils.lerp(
      smoothedProgress.current,
      progressRef.current,
      alpha
    );

    const t = THREE.MathUtils.clamp(smoothedProgress.current, 0, 1);
    posCurve.getPointAt(t, tmpPos);
    lookCurve.getPointAt(t, tmpLook);
    camera.position.lerp(tmpPos, alpha);
    camera.lookAt(tmpLook);
  });

  return null;
}
```

## Calibration Guidelines

- Keep `CatmullRomCurve3` tension at `0.5` (`"catmullrom"`) to avoid sharp velocity spikes between waypoints.
- Always clamp `rawDelta` (`Math.min(rawDelta, 0.05)`) so switching browser tabs never causes camera teleportation.
- Pair fixed canvas wrappers (`position: fixed; inset: 0; pointer-events: none;`) with scrollable HTML sections of explicit height (`min-h-[300vh]`) so Playwright scroll sweeps (`0% -> 50% -> 100%`) drive predictable progress.
