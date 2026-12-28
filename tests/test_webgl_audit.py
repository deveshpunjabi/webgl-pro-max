"""Tests for webgl_audit.py (static Three.js r188/Rapier checks and live Chromium WebGL)."""

import functools
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WEBGL_AUDIT_SCRIPT = REPO_ROOT / "scripts" / "webgl_audit.py"


def _run_audit(*args: str) -> tuple[int, dict | None, str]:
    proc = subprocess.run(
        [sys.executable, str(WEBGL_AUDIT_SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    parsed = None
    if "--json" in args and proc.stdout.strip():
        parsed = json.loads(proc.stdout)
    return proc.returncode, parsed, proc.stderr


class TestStaticWebGLAudit:
    """Test static Three.js r188, R3F, Rapier, and disposal auditor."""

    def test_clean_declarative_r3f_and_rapier_passes(self, tmp_path: Path):
        (tmp_path / "Scene.tsx").write_text(
            """
import { Suspense, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Environment, Lightformer } from "@react-three/drei";
import { EffectComposer, Bloom } from "@react-three/postprocessing";
import { Physics, InstancedRigidBodies } from "@react-three/rapier";
import * as THREE from "three";

export function Scene() {
  const meshRef = useRef<THREE.Mesh>(null);
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useFrame((_, delta) => {
    if (reduced || !meshRef.current) return;
    meshRef.current.rotation.y += delta * 0.5;
  });

  return (
    <Canvas
      dpr={[1, 2]}
      onCreated={(state: any) => {
        const dom = (state.renderer ?? state.gl)?.domElement;
        dom?.addEventListener("webglcontextlost", (e: Event) => e.preventDefault());
      }}
    >
      <Environment resolution={256}>
        <Lightformer form="rect" intensity={2} position={[4, 6, 4]} scale={[6, 4, 1]} />
      </Environment>
      <directionalLight position={[4, 6, 4]} intensity={2.0} />
      <Suspense fallback={null}>
        <Physics>
          <InstancedRigidBodies instances={[]}>
            <instancedMesh args={[undefined, undefined, 16]}>
              <icosahedronGeometry args={[0.3, 1]} />
              <meshStandardMaterial metalness={0.8} roughness={0.2} />
            </instancedMesh>
          </InstancedRigidBodies>
        </Physics>
      </Suspense>
      <mesh ref={meshRef}>
        <boxGeometry />
        <meshStandardMaterial />
      </mesh>
      <EffectComposer>
        <Bloom intensity={0.6} />
      </EffectComposer>
    </Canvas>
  );
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 0, report
        assert report["status"] == "PASS"
        assert report["summary"]["errors"] == 0

    @pytest.mark.parametrize(
        "bad_symbol",
        ["GTAOPass", "SSAOPass", "SAOPass", "SSRPass", "TAARenderPass", "Refractor", "Water2", "ProgressiveLightMap", "CubeUVReflectionMapping"],
    )
    def test_flags_removed_r188_addons(self, tmp_path: Path, bad_symbol: str):
        (tmp_path / "BadPass.ts").write_text(
            f'import {{ {bad_symbol} }} from "three/addons/postprocessing/{bad_symbol}.js";\n'
            'window.addEventListener("webglcontextlost", (e) => e.preventDefault());\n',
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "r188-removed-addon" for v in report["violations"])

    def test_flags_lightprobe_and_track_timestamp(self, tmp_path: Path):
        (tmp_path / "Legacy.ts").write_text(
            """
import * as THREE from "three";
const probe = new THREE.LightProbe();
const renderer = new THREE.WebGLRenderer();
const timer = { trackTimestamp: true };
renderer.domElement.addEventListener("webglcontextlost", () => {});
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        rules = {v["rule"] for v in report["violations"]}
        assert "r188-deprecated-lightprobe" in rules
        assert "r188-deprecated-track-timestamp" in rules

    def test_flags_pbr_specular_blowout(self, tmp_path: Path):
        (tmp_path / "Blowout.tsx").write_text(
            """
import { Canvas } from "@react-three/fiber";
export function Blowout() {
  return (
    <Canvas dpr={[1, 2]} onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", () => {})}>
      <ambientLight intensity={1.5} />
      <mesh>
        <sphereGeometry />
        <meshPhysicalMaterial metalness={0.9} roughness={0.1} />
      </mesh>
    </Canvas>
  );
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "pbr-specular-blowout" and v["severity"] == "error" for v in report["violations"])

    def test_flags_mixed_webgl2_and_webgpu_pipelines(self, tmp_path: Path):
        (tmp_path / "Mixed.tsx").write_text(
            """
import * as THREE from "three/webgpu";
import { pass } from "three/tsl";
import { EffectComposer } from "@react-three/postprocessing";
export function Mixed() {
  const r = new THREE.WebGPURenderer();
  return <EffectComposer />;
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "mixed-render-pipeline" for v in report["violations"])

    def test_flags_invented_external_3d_asset_url(self, tmp_path: Path):
        (tmp_path / "Model.tsx").write_text(
            'const url = "https://cdn.example.com/assets/hero-robot.glb";\n',
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "external-3d-asset-url" for v in report["violations"])

    def test_allows_rapier_and_three_set_methods_inside_useframe(self, tmp_path: Path):
        (tmp_path / "PhysicsHero.tsx").write_text(
            """
import { Suspense, useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Environment, Lightformer } from "@react-three/drei";
import { Physics, RigidBody, InstancedRigidBodies, type RapierRigidBody } from "@react-three/rapier";
import * as THREE from "three";

export function PhysicsHero() {
  const bodyRef = useRef<RapierRigidBody>(null);
  const instRef = useRef<THREE.InstancedMesh>(null);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useFrame((state, delta) => {
    if (reduced) return;
    bodyRef.current?.setNextKinematicTranslation({
      x: state.pointer.x * 2,
      y: state.pointer.y * 2,
      z: 0,
    });
    if (instRef.current) {
      dummy.position.set(0, Math.sin(state.clock.elapsedTime + delta), 0);
      dummy.updateMatrix();
      instRef.current.setMatrixAt(0, dummy.matrix);
      instRef.current.instanceMatrix.needsUpdate = true;
    }
  });

  return (
    <Canvas
      dpr={[1, 2]}
      onCreated={(state: any) => {
        const dom = (state.renderer ?? state.gl)?.domElement;
        dom?.addEventListener("webglcontextlost", (e: Event) => e.preventDefault());
      }}
    >
      <Environment resolution={256}>
        <Lightformer form="rect" intensity={2} position={[3, 5, 4]} scale={[6, 4, 1]} />
      </Environment>
      <directionalLight position={[3, 5, 4]} intensity={2.0} />
      <Suspense fallback={null}>
        <Physics>
          <RigidBody ref={bodyRef} type="kinematicPosition">
            <mesh>
              <icosahedronGeometry args={[0.6, 1]} />
              <meshStandardMaterial metalness={0.8} roughness={0.2} />
            </mesh>
          </RigidBody>
          <InstancedRigidBodies instances={[]}>
            <instancedMesh ref={instRef} args={[undefined, undefined, 8]}>
              <boxGeometry args={[0.2, 0.2, 0.2]} />
              <meshStandardMaterial />
            </instancedMesh>
          </InstancedRigidBodies>
        </Physics>
      </Suspense>
    </Canvas>
  );
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 0, report
        assert report["status"] == "PASS"
        assert not any(v["rule"] == "useframe-setstate" for v in report["violations"])

    def test_flags_bare_setcount_inside_useframe(self, tmp_path: Path):
        (tmp_path / "CounterStall.tsx").write_text(
            """
import { useState } from "react";
import { useFrame } from "@react-three/fiber";
export function CounterStall() {
  const [count, setCount] = useState(0);
  useFrame(() => {
    setCount((c) => c + 1);
  });
  return null;
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "useframe-setstate" for v in report["violations"])

    def test_flags_setstate_inside_useframe(self, tmp_path: Path):
        (tmp_path / "Stall.tsx").write_text(
            """
import { useState } from "react";
import { useFrame } from "@react-three/fiber";
export function Stall() {
  const [angle, setAngle] = useState(0);
  useFrame((_, delta) => {
    setAngle((a) => a + delta);
  });
  return null;
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        assert any(v["rule"] == "useframe-setstate" for v in report["violations"])

    def test_flags_rapier_missing_suspense_and_non_instanced_loop(self, tmp_path: Path):
        (tmp_path / "Phys.tsx").write_text(
            """
import { Canvas } from "@react-three/fiber";
import { Physics, RigidBody } from "@react-three/rapier";
export function Phys() {
  return (
    <Canvas dpr={[1, 2]} onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", () => {})}>
      <Physics>
        {[1, 2, 3].map((i) => (
          <RigidBody key={i}><mesh /></RigidBody>
        ))}
      </Physics>
    </Canvas>
  );
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        rules = {v["rule"] for v in report["violations"]}
        assert "rapier-missing-suspense" in rules
        assert "rapier-non-instanced-loop" in rules

    def test_flags_imperative_three_missing_dispose_and_contextlost(self, tmp_path: Path):
        (tmp_path / "Leak.ts").write_text(
            """
import * as THREE from "three";
export function makeMat() {
  return new THREE.ShaderMaterial({ vertexShader: "", fragmentShader: "" });
}
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
        assert code == 1
        rules = {v["rule"] for v in report["violations"]}
        assert "missing-three-dispose" in rules
        assert "missing-webglcontextlost" in rules


class TestCLIAndURLGate:
    """Test exit code 2 gates for bad CLI args and non-loopback URLs."""

    def test_rejects_external_url_with_exit_2(self):
        code, _, stderr = _run_audit("--url", "https://example.com")
        assert code == 2
        assert "127.0.0.1" in stderr or "localhost" in stderr

    def test_requires_url_or_static_dir_exit_2(self):
        code, _, _ = _run_audit("--json")
        assert code == 2


@pytest.mark.playwright
@pytest.mark.usefixtures("require_playwright")
class TestLivePlaywrightWebGLAudit:
    """Run live Chromium SwiftShader WebGL tests against local HTML fixtures."""

    def test_live_passing_webgl_canvas_and_scroll_sweep(self, tmp_path: Path):
        html_file = tmp_path / "pass.html"
        html_file.write_text(
            """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body { margin: 0; height: 300vh; background: #090b10; color: #fff; }
    canvas { position: fixed; top: 0; left: 0; width: 640px; height: 360px; display: block; }
  </style>
</head>
<body>
  <canvas id="glcanvas" width="640" height="360"></canvas>
  <script>
    const canvas = document.getElementById("glcanvas");
    canvas.addEventListener("webglcontextlost", (e) => e.preventDefault());
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    const vsSrc = `
      attribute vec2 aPos;
      attribute vec3 aColor;
      varying vec3 vColor;
      void main() {
        vColor = aColor;
        gl_Position = vec4(aPos, 0.0, 1.0);
      }
    `;
    const fsSrc = `
      precision mediump float;
      varying vec3 vColor;
      void main() {
        gl_FragColor = vec4(vColor, 1.0);
      }
    `;
    function compile(type, src) {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
        throw new Error(gl.getShaderInfoLog(s));
      }
      return s;
    }
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(prog);
    gl.useProgram(prog);

    const data = new Float32Array([
       0.0,  0.75, 0.2, 0.8, 1.0,
      -0.75, -0.75, 0.7, 0.3, 1.0,
       0.75, -0.75, 0.1, 0.9, 0.6,
    ]);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    const aPos = gl.getAttribLocation(prog, "aPos");
    const aColor = gl.getAttribLocation(prog, "aColor");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(aColor);
    gl.vertexAttribPointer(aColor, 3, gl.FLOAT, false, 20, 8);

    function draw(bgShift) {
      gl.clearColor(0.04 + bgShift * 0.05, 0.06, 0.12, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    draw(0);
    window.addEventListener("scroll", () => {
      const maxY = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      draw(window.scrollY / maxY);
    });
  </script>
</body>
</html>
""",
            encoding="utf-8",
        )

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        out_dir = tmp_path / "artifacts"
        try:
            code, report, stderr = _run_audit(
                "--url",
                f"http://127.0.0.1:{port}/pass.html",
                "--out-dir",
                str(out_dir),
                "--json",
            )
        finally:
            server.shutdown()
            server.server_close()

        assert code == 0, f"stderr={stderr} report={report}"
        assert report["status"] == "PASS"
        assert report["checks"]["url"]["canvas_found"] is True
        assert report["checks"]["url"]["pixel_variance"]["non_blank"] is True
        assert report["checks"]["url"]["pixel_variance"]["unique_colors"] > 1
        assert (out_dir / "canvas.png").exists()

    def test_live_blank_canvas_fails(self, tmp_path: Path):
        html_file = tmp_path / "blank.html"
        html_file.write_text(
            """<!doctype html>
<html>
<body style="margin:0;">
  <canvas id="glcanvas" width="320" height="240"></canvas>
  <script>
    const gl = document.getElementById("glcanvas").getContext("webgl");
    gl.clearColor(0.0, 0.0, 0.0, 1.0);
    gl.clear(gl.COLOR_BUFFER_BIT);
  </script>
</body>
</html>
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--url", html_file.as_uri(), "--json")
        assert code == 1
        assert report["status"] == "FAIL"
        assert any(v["rule"] == "blank-canvas" for v in report["violations"])

    def test_live_shader_error_and_scroll_exception_fail(self, tmp_path: Path):
        html_file = tmp_path / "broken.html"
        html_file.write_text(
            """<!doctype html>
<html>
<body style="margin:0; height: 250vh;">
  <canvas id="glcanvas" width="320" height="240"></canvas>
  <script>
    console.error("WebGL shader compile error: syntax error");
    window.addEventListener("scroll", () => {
      throw new Error("Scroll spline blew up");
    });
  </script>
</body>
</html>
""",
            encoding="utf-8",
        )
        code, report, _ = _run_audit("--url", html_file.as_uri(), "--json")
        assert code == 1
        assert report["status"] == "FAIL"
        rules = {v["rule"] for v in report["violations"]}
        assert "webgl-console-error" in rules
        assert "uncaught-pageerror" in rules


def test_comment_stripping_useframe_smiley_lightprobe_generator_and_json_exit2(tmp_path: Path):
    clean = tmp_path / "clean_comments"
    clean.mkdir()
    (clean / "scene.tsx").write_text(
        "// Migrated from SSAOPass and LightProbe to RenderPipeline\n"
        "import { Canvas, useFrame } from '@react-three/fiber';\n"
        "export function Ok() {\n"
        "  useFrame((_, d) => {\n"
        "    // smooth :)\n"
        "    return d;\n"
        "  });\n"
        "  return <Canvas dpr={[1, 2]} />;\n"
        "}\n",
        encoding="utf-8",
    )
    code_clean, rep_clean, _ = _run_audit("--static-dir", str(clean), "--json")
    clean_rules = [v["rule"] for v in rep_clean["violations"]]
    assert "r188-removed-addon" not in clean_rules
    assert "r188-deprecated-lightprobe" not in clean_rules

    tricky = tmp_path / "tricky_useframe"
    tricky.mkdir()
    (tricky / "bad.tsx").write_text(
        "import { LightProbeGenerator } from 'three/addons/lights/LightProbeGenerator.js';\n"
        "import { useFrame } from '@react-three/fiber';\n"
        "export function Bad({ setTick }: any) {\n"
        "  useFrame(() => {\n"
        "    // smooth :)\n"
        "    setTick(1);\n"
        "  });\n"
        "  return LightProbeGenerator;\n"
        "}\n",
        encoding="utf-8",
    )
    code_bad, rep_bad, _ = _run_audit("--static-dir", str(tricky), "--json")
    assert code_bad == 1
    bad_rules = {v["rule"] for v in rep_bad["violations"]}
    assert "useframe-setstate" in bad_rules
    assert "r188-deprecated-lightprobe" in bad_rules

    code_err, rep_err, _ = _run_audit("--url", "https://example.com", "--json")
    assert code_err == 2
    assert rep_err["status"] == "ERROR"


def test_flags_r181_to_r186_deprecations_cdn_environment_preset_and_unlit_metallic(tmp_path: Path):
    (tmp_path / "Broken2026Scene.tsx").write_text(
        """
import * as THREE from "three";
import { Canvas } from "@react-three/fiber";
import { Environment } from "@react-three/drei";
import { rangeFog, viewportResolution } from "three/tsl";

export function Broken2026Scene() {
  const clock = new THREE.Clock();
  const shadowType = THREE.PCFSoftShadowMap;
  return (
    <Canvas
      dpr={[1, 2]}
      onCreated={(state: any) => {
        const dom = (state.renderer ?? state.gl)?.domElement;
        dom?.addEventListener("webglcontextlost", (e: Event) => e.preventDefault());
        state.gl?.renderAsync?.(state.scene, state.camera);
        state.gl?.computeAsync?.();
      }}
    >
      <Environment preset="studio" />
      <mesh userData={{ clock, shadowType, rangeFog, viewportResolution }}>
        <icosahedronGeometry args={[1, 1]} />
        <meshStandardMaterial metalness={0.9} roughness={0.2} />
      </mesh>
    </Canvas>
  );
}
""",
        encoding="utf-8",
    )
    code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
    assert code == 1, report
    rules = {v["rule"] for v in report["violations"]}
    assert "r183-deprecated-clock" in rules
    assert "r186-removed-pcfsoftshadowmap" in rules
    assert "r181-deprecated-render-async" in rules
    assert "r186-removed-tsl-symbol" in rules
    assert "external-hdr-environment-preset" in rules


def test_flags_unlit_metallic_pbr_scene_with_zero_lights_and_no_environment(tmp_path: Path):
    (tmp_path / "PitchBlack.tsx").write_text(
        """
import { Canvas } from "@react-three/fiber";

export function PitchBlack() {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  return (
    <Canvas
      dpr={[1, 2]}
      onCreated={(state: any) => {
        const dom = (state.renderer ?? state.gl)?.domElement;
        dom?.addEventListener("webglcontextlost", (e: Event) => e.preventDefault());
      }}
    >
      <mesh userData={{ reduced }}>
        <icosahedronGeometry args={[1, 1]} />
        <meshStandardMaterial metalness={0.85} roughness={0.2} />
      </mesh>
    </Canvas>
  );
}
""",
        encoding="utf-8",
    )
    code, report, _ = _run_audit("--static-dir", str(tmp_path), "--json")
    assert code == 1, report
    rules = {v["rule"] for v in report["violations"]}
    assert "unlit-pbr-metallic" in rules
