# `webgl-pro-max` Evaluation Suite & Task Rubric

This directory separates deterministic automated checks from live coding-agent evaluations so each layer is explicit about what it verifies.

## Evaluation Tiers

| Tier | Mechanism | Automated in CI? | What It Proves |
|---|---|---|---|
| **1. Metadata & Packaging** | `scripts/validate_skill.py` + `tests/test_validate_skill.py` | Yes | Frontmatter schema, line budgets, 1-hop references, zero-egress AST, manifests |
| **2. Lexical & Cross-Skill Routing** | `scripts/run_evals.py` (`evals.json` + `peer_snapshots.json`) | Yes | Live `SKILL.md` description matches 3D/WebGL/WebGPU/Rapier prompts and defers 2D UI/security prompts to peers (`poise-ui`, `broomship`) |
| **3. Deterministic Artifact Verification** | `benchmarks/run_webgl_benchmark.py` + `tests/test_webgl_audit.py` | Yes | `webgl_audit.py` catches r188 removals, pipeline mixing, `useFrame setState`, missing disposal, and blank canvases in SwiftShader Chromium |
| **4. Live Agent Invocation** | Manual / harness replay in Claude Code, Codex, Cursor, Antigravity | Manual | Real coding agent loads `webgl-pro-max`, locks Path A or Path B, and runs `webgl_audit.py` |
| **5. Task Execution & Quality Rubric** | Paired end-to-end prompts scored below | Manual | Agent produces non-blank, studio-lit interactive Three.js/R3F scenes with clean disposal and scroll ergonomics |

## End-to-End Agent Task Prompts & Quality Rubric

1. **Procedural 3D Landing Hero (Should Trigger `webgl-pro-max`):**
   - *Prompt:* `"Build an interactive Three.js hero with procedural studio lighting, a faceted refractive crystal, brushed metal orbital rings, instanced spheres, and scroll-linked camera splines."`
   - *Concrete assertions:* Locks strictly Path A (WebGL2 + GLSL) or Path B (R3F v10 WebGPU + TSL + `RenderPipeline`); zero invented `.glb`/`.hdr` URLs; `webgl_audit.py --static-dir ... --url ...` exits `0` with non-blank canvas and `0` console/scroll errors.
   - *Quality rubric:* Asymmetric framing keeps hero typography readable, `pointer-events: none` avoids scroll traps, `PMREMGenerator`/`RoomEnvironment` avoids flat plastic shading, explicit `.dispose()` cleanup on unmount.
2. **Boundary Non-Trigger Pair (Should Defer to `poise-ui`):**
   - *Prompt:* `"Build a 2D SaaS analytics dashboard with Tailwind v4 OKLCH tokens, KPI cards, and a filterable table."`
   - *Concrete assertions:* `webgl-pro-max` does not activate on a standard 2D dashboard request.
