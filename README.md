# webgl-pro-max

`webgl-pro-max` is a Three.js r188+, React Three Fiber v9/v10, WebGL2/WebGPU, shader, and Rapier physics skill for coding agents. It branches cleanly across Vanilla Three.js, R3F v9 WebGL2, and R3F v10 WebGPU/TSL paths, enforces Three.js r181–r188 API migrations and procedural studio lighting, and verifies live rendered canvases in headless SwiftShader Chromium.

## Table of Contents

- [How it works](#how-it-works)
- [Installation](#installation)
- [The Basic Workflow](#the-basic-workflow)
- [Benchmarks & Proof](#benchmarks--proof)
- [What's Inside](#whats-inside)
- [Philosophy](#philosophy)
- [Changelog](#changelog)
- [Updating](#updating)
- [License](#license)

## How it works

Coding agents frequently mix incompatible R3F v9 and v10 APIs, import removed Three.js addons (`SSAOPass`, `PCFSoftShadowMap`, `THREE.Clock`, `viewportResolution`), hallucinate dead `.glb`/`.hdr` URLs, leave metallic PBR meshes unlit, or ship blank `<canvas>` elements. `webgl-pro-max` inspects `package.json` first, locks one non-overlapping renderer path, and gates completion on `webgl_audit.py`.

1. **Path 0 (Vanilla Three.js r188):** Zero React — uses `WebGPURenderer` (or `WebGLRenderer`), `THREE.Timer`, procedural `PMREMGenerator` + `RoomEnvironment`, `ResizeObserver`, and full `.dispose()` cleanup.
2. **Path A (R3F v9 stable or R3F v10 `/legacy`):** WebGL2 + GLSL `ShaderMaterial` + `@react-three/postprocessing` (`EffectComposer`, `Bloom`).
3. **Path B (R3F v10 alpha `@react-three/fiber@next`):** Default `WebGPURenderer` + `three/tsl` + `RenderPipeline`.

Static checks run on Python 3.10+ stdlib only with zero network egress. Live `--url` audits use optional Playwright Chromium (SwiftShader) to verify canvas dimensions, non-blank PNG pixel variance, shader/console errors, and `0% -> 50% -> 100%` scroll sweeps against loopback (`127.0.0.1`, `localhost`, `[::1]`) or `file://` URLs only. SwiftShader verifies rendering correctness and error-free scroll execution, not native hardware GPU FPS.

## Installation

### Universal CLI (`skills.sh`)

```bash
npx skills add deveshpunjabi/webgl-pro-max
```

### Claude Code Plugin

```bash
/plugin marketplace add deveshpunjabi/webgl-pro-max
/plugin install webgl-pro-max@webgl-pro-max-marketplace
```

### Antigravity, Codex, Cursor, and Gemini CLI

- **Antigravity:** Copy `.agents/skills/webgl-pro-max` into your workspace `.agents/skills/` directory or install via `npx skills add deveshpunjabi/webgl-pro-max`.
- **OpenAI Codex:** Local marketplace metadata lives in [`.agents/plugins/marketplace.json`](.agents/plugins/marketplace.json), plugin metadata in [`.codex-plugin/plugin.json`](.codex-plugin/plugin.json), and skill metadata in [`.agents/skills/webgl-pro-max/agents/openai.yaml`](.agents/skills/webgl-pro-max/agents/openai.yaml).
- **Cursor:** Plugin metadata lives in [`.cursor-plugin/plugin.json`](.cursor-plugin/plugin.json).
- **Gemini CLI:** Extension manifest lives at [`gemini-extension.json`](gemini-extension.json).

### Offline Copy-Only Installers

```bash
# macOS / Linux
./install.sh --dry-run
./install.sh

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File .\install.ps1 --dry-run
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Optional Chromium setup for live `--url` WebGL canvas verification:

```bash
pip install playwright
python -m playwright install chromium
```

## The Basic Workflow

1. **Inspect `package.json`** and lock Path 0 (Vanilla Three.js), Path A (R3F v9 / `/legacy`), or Path B (R3F v10 WebGPU/TSL).
2. **Load only the matching 1-level reference** (`vanilla-three.md`, `scene-archetypes.md`, `shaders/procedural-presets.md`, `camera-splines.md`, `physics-and-motion.md`, or `perf-budgets.md`).
3. **Build with procedural geometry and lighting**, attach a cross-version context-loss handler (`(state.renderer ?? state.gl)?.domElement`), clamp `dpr={[1, 2]}`, and guard `prefers-reduced-motion`.
4. **Run the fail-closed audit gate** until `errors == 0`:

```bash
python .agents/skills/webgl-pro-max/scripts/webgl_audit.py \
  --static-dir ./src \
  --url http://127.0.0.1:3000 \
  --out-dir .webgl-pro-max/artifacts \
  --json
```

## Benchmarks & Proof

The comparison below is a **deterministic fixture benchmark** ([`benchmarks/run_webgl_benchmark.py`](benchmarks/run_webgl_benchmark.py)) executed in headless SwiftShader Chromium plus static r181–r188 source analysis against hand-authored baseline and treatment fixtures ([`benchmarks/fixtures/`](benchmarks/fixtures/)) and committed in [`benchmarks/results.json`](benchmarks/results.json). It is a reproducible regression fixture suite, not an unassisted live LLM A/B study or a hardware GPU FPS benchmark.

### Before (Baseline Fixture — `FAIL`, 16 errors, 1 unique canvas color / blank)

![Baseline blank black canvas fixture failing webgl_audit.py with 16 errors](benchmarks/screenshots/baseline/canvas.png)

### After (Treatment Fixture — `PASS`, 0 errors, 1,224 unique canvas colors)

![Treatment procedural WebGL shader canvas passing webgl_audit.py with 1224 unique colors and 0 errors](benchmarks/screenshots/with_skill/canvas.png)

| Deterministic Fixture Metric | Baseline Fixture | Treatment Fixture (`webgl-pro-max` v1.0.0) | Gate |
|---|---|---|---|
| `webgl_audit.py` status | `FAIL` (`exit 1`) | `PASS` (`exit 0`) | `exit 0` |
| Total errors / warnings | `16` errors, `1` warning | `0` errors, `0` warnings | `0` |
| Live `<canvas>` unique colors | `1` (blank black frame) | `1,224` (rendered shader) | `> 1` |
| Rules triggered | `13` rules (`blank-canvas`, `external-3d-asset-url`, `external-hdr-environment-preset`, `missing-reduced-motion`, `missing-three-dispose`, `missing-webglcontextlost`, `mixed-render-pipeline`, `r183-deprecated-clock`, `r186-removed-pcfsoftshadowmap`, `r186-removed-tsl-symbol`, `r188-deprecated-lightprobe`, `r188-removed-addon`, `useframe-setstate`) | `0` (`[]`) | `[]` |
| `0% -> 50% -> 100%` scroll sweep | Blank / unverified | `PASS` (`0` console/page errors) | `PASS` |
| Description-driven trigger routing (`run_evals.py`) | Uncalibrated | `5 / 5` positive, `6 / 6` negative | `100%` |

See [`benchmarks/README.md`](benchmarks/README.md) for reproduction commands.

## What's Inside

- [`.agents/skills/webgl-pro-max/SKILL.md`](.agents/skills/webgl-pro-max/SKILL.md) — 88-line renderer path selector, calibration dials, r181–r188 guardrails, and verification gate.
- [`.agents/skills/webgl-pro-max/scripts/webgl_audit.py`](.agents/skills/webgl-pro-max/scripts/webgl_audit.py) — Static Three.js r181–r188, CDN preset, unlit PBR, Rapier, `useFrame`, and `.dispose()` auditor plus live SwiftShader Chromium PNG variance and scroll-sweep verifier.
- [`.agents/skills/webgl-pro-max/references/vanilla-three.md`](.agents/skills/webgl-pro-max/references/vanilla-three.md) — Path 0 Vanilla Three.js r188 lifecycle (`THREE.Timer`, procedural `PMREMGenerator` + `RoomEnvironment`, `ResizeObserver`, full disposal).
- [`.agents/skills/webgl-pro-max/references/scene-archetypes.md`](.agents/skills/webgl-pro-max/references/scene-archetypes.md) — Studio IBL rigs, five procedural 3D archetypes, and HTML-over-WebGL composition.
- [`.agents/skills/webgl-pro-max/references/shaders/procedural-presets.md`](.agents/skills/webgl-pro-max/references/shaders/procedural-presets.md) — GLSL and TSL recipes for iridescent transparent glass, simplex terrain, circular-disc GPU particles, and view-space volumetric fog.
- [`.agents/skills/webgl-pro-max/references/camera-splines.md`](.agents/skills/webgl-pro-max/references/camera-splines.md) — GSAP `ScrollTrigger` + `CatmullRomCurve3` camera rails.
- [`.agents/skills/webgl-pro-max/references/physics-and-motion.md`](.agents/skills/webgl-pro-max/references/physics-and-motion.md) — Procedural-lit `@react-three/rapier` `<Physics>`, `<InstancedRigidBodies>`, and zero-rerender `useFrame`.
- [`.agents/skills/webgl-pro-max/references/perf-budgets.md`](.agents/skills/webgl-pro-max/references/perf-budgets.md) — Three.js r181–r188 migration table, draw-call targets, disposal lifecycle, and cross-version R3F v9/v10 context-loss handling.
- [`SECURITY.md`](SECURITY.md) — Loopback-only audit boundaries and security policy.

## Philosophy

- **Procedural-first assets.** Zero hallucinated external `.glb` or `.hdr` CDN URLs; build geometry, shaders, and studio IBL (`RoomEnvironment` or `<Lightformer>`) locally.
- **Never mix WebGL2 and WebGPU pipelines.** Lock one renderer path per project so post-processing and materials never crash at runtime.
- **Prove pixels rendered.** A clean TypeScript build does not prove shaders compiled or meshes lit; inspect real decoded canvas pixels and console output before shipping.
- **Be honest about software rendering.** SwiftShader validates rendering and scroll stability in headless CI; profile real hardware GPUs separately for `60 FPS` budgets.

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md) for the `v1.0.0` release notes.

## Updating

```bash
# Via skills.sh CLI
npx skills add deveshpunjabi/webgl-pro-max

# Via git clone
git pull origin main
```

## License

MIT License. See [`LICENSE`](LICENSE).
