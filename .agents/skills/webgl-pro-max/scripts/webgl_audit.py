#!/usr/bin/env python3
"""
Static Three.js r188 / R3F physics auditor and headless Chromium WebGL verifier.
Usage:
  python webgl_audit.py [--url <loopback-or-file-url>] [--static-dir <dir>] [--out-dir <dir>] [--json]
Exit codes:
  0 = PASS (0 errors)
  1 = FAIL (violations found)
  2 = CLI error / non-loopback URL / missing Playwright in --url mode / unreachable target
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import urllib.parse
import zlib
from pathlib import Path
from typing import Any

SCAN_EXTENSIONS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".html"}
SKIP_DIRS = {"node_modules", ".next", "dist", "build", ".git", ".venv", "venv", "__pycache__", "out"}

R188_REMOVED_ADDONS = (
    "GTAOPass",
    "SSAOPass",
    "SAOPass",
    "SSRPass",
    "TAARenderPass",
    "Refractor",
    "Water2",
    "ProgressiveLightMap",
    "CubeUVReflectionMapping",
    "SSRShader",
    "ReflectorForSSRPass",
    "WaterRefractionShader",
)

EXTERNAL_3D_URL_RE = re.compile(
    r"""https?://[^\s"'`<>]+\.(?:glb|gltf|hdr|exr|fbx|obj)(?:\?[^\s"'`<>]*)?""",
    re.IGNORECASE,
)

IMPERATIVE_THREE_ALLOC_RE = re.compile(
    r"""new\s+THREE\.\w*(?:BufferGeometry|Geometry|Material|ShaderMaterial|Texture|DataTexture|WebGLRenderTarget)\b"""
    r"""|new\s+(?:BufferGeometry|ShaderMaterial|WebGLRenderTarget)\b"""
)

SHADER_ERROR_KEYWORDS = (
    "webgl",
    "shader",
    "glsl",
    "wgsl",
    "gl_invalid",
    "compile error",
    "link error",
    "context lost",
    "three.webglrenderer",
    "webgpu",
)


def is_allowed_local_url(raw_url: str) -> bool:
    """Allow only http(s)://127.0.0.1, http(s)://localhost, http(s)://[::1], or file:// URLs."""
    try:
        parsed = urllib.parse.urlparse(raw_url.strip())
    except Exception:
        return False
    if parsed.scheme == "file":
        return bool(parsed.path)
    if parsed.scheme in {"http", "https"}:
        host = (parsed.hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1"}
    return False


def _strip_js_comments(text: str) -> str:
    """Strip // and /* */ comments while preserving string literals and exact line numbers."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None
    escape = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _line_number_at(text: str, index: int) -> int:
    return text.count("\n", 0, max(0, index)) + 1


def _extract_useframe_bodies(text: str) -> list[tuple[int, str]]:
    """Extract callback bodies inside useFrame(...) calls from comment-stripped JS/TS."""
    cleaned = _strip_js_comments(text)
    results: list[tuple[int, str]] = []
    for match in re.finditer(r"\buseFrame\s*\(", cleaned):
        start = match.end()
        depth = 1
        i = start
        n = len(cleaned)
        in_str: str | None = None
        escape = False
        while i < n and depth > 0:
            ch = cleaned[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == in_str:
                    in_str = None
            else:
                if ch in ("'", '"', "`"):
                    in_str = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            i += 1
        body = cleaned[start : i - 1 if depth == 0 else i]
        results.append((_line_number_at(cleaned, match.start()), body))
    return results


def decode_png_pixels(png_bytes: bytes) -> tuple[int, int, list[tuple[int, ...]]]:
    """Decode an 8-bit/16-bit non-interlaced PNG into sampled pixel tuples using stdlib only."""
    if len(png_bytes) < 8 or png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")

    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    idat_chunks: list[bytes] = []
    palette: list[tuple[int, int, int]] = []

    while pos + 8 <= len(png_bytes):
        length, chunk_type = struct.unpack(">I4s", png_bytes[pos : pos + 8])
        data_start = pos + 8
        data_end = data_start + length
        if data_end + 4 > len(png_bytes):
            raise ValueError("Truncated PNG chunk")
        chunk_data = png_bytes[data_start:data_end]
        pos = data_end + 4

        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
        elif chunk_type == b"PLTE":
            for j in range(0, len(chunk_data) - 2, 3):
                palette.append((chunk_data[j], chunk_data[j + 1], chunk_data[j + 2]))
        elif chunk_type == b"IDAT":
            idat_chunks.append(chunk_data)
        elif chunk_type == b"IEND":
            break

    if width <= 0 or height <= 0 or not idat_chunks:
        raise ValueError("Missing PNG dimensions or IDAT data")
    if interlace != 0:
        raise ValueError("Interlaced PNG is not supported")

    channels_map = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if color_type not in channels_map:
        raise ValueError(f"Unsupported PNG color type: {color_type}")
    channels = channels_map[color_type]
    bytes_per_sample = max(1, bit_depth // 8)
    bpp = channels * bytes_per_sample
    stride = width * bpp

    raw = zlib.decompress(b"".join(idat_chunks))
    expected_min = height * (1 + stride)
    if len(raw) < expected_min:
        raise ValueError("Decompressed PNG payload is shorter than expected")

    def paeth(a: int, b: int, c: int) -> int:
        p = a + b - c
        pa = abs(p - a)
        pb = abs(p - b)
        pc = abs(p - c)
        if pa <= pb and pa <= pc:
            return a
        if pb <= pc:
            return b
        return c

    prev_row = bytearray(stride)
    pixels: list[tuple[int, ...]] = []
    row_step = max(1, height // 128)
    col_step = max(1, width // 128)

    idx = 0
    for y in range(height):
        filter_type = raw[idx]
        idx += 1
        scanline = bytearray(raw[idx : idx + stride])
        idx += stride

        if filter_type == 1:
            for i in range(bpp, stride):
                scanline[i] = (scanline[i] + scanline[i - bpp]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                scanline[i] = (scanline[i] + prev_row[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = scanline[i - bpp] if i >= bpp else 0
                scanline[i] = (scanline[i] + ((left + prev_row[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = scanline[i - bpp] if i >= bpp else 0
                up = prev_row[i]
                up_left = prev_row[i - bpp] if i >= bpp else 0
                scanline[i] = (scanline[i] + paeth(left, up, up_left)) & 0xFF
        elif filter_type != 0:
            raise ValueError(f"Unsupported PNG filter type: {filter_type}")

        if y % row_step == 0:
            for x in range(0, width, col_step):
                offset = x * bpp
                if color_type == 3 and palette:
                    p_idx = scanline[offset]
                    pixels.append(palette[p_idx] if p_idx < len(palette) else (p_idx,))
                else:
                    if bytes_per_sample == 1:
                        pixels.append(tuple(scanline[offset : offset + channels]))
                    else:
                        pixels.append(
                            tuple(scanline[offset + c * 2] for c in range(channels))
                        )

        prev_row = scanline

    return width, height, pixels


def check_png_non_blank(png_bytes: bytes) -> dict[str, Any]:
    """Verify decoded canvas PNG has non-zero pixel variance (> 1 unique color)."""
    width, height, pixels = decode_png_pixels(png_bytes)
    unique_colors = set(pixels)
    is_non_blank = len(unique_colors) > 1
    return {
        "width": width,
        "height": height,
        "sampled_pixels": len(pixels),
        "unique_colors": len(unique_colors),
        "non_blank": is_non_blank,
    }


def audit_static_dir(static_dir: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Run static Three.js r188, R3F physics, disposal, and asset URL checks."""
    violations: list[dict[str, str]] = []
    files = sorted(
        p
        for p in static_dir.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SCAN_EXTENSIONS
        and not any(part in SKIP_DIRS for part in p.parts)
    )

    file_contents: list[tuple[Path, str]] = []
    for fpath in files:
        try:
            raw_text = fpath.read_text(encoding="utf-8", errors="ignore")
            cleaned_text = _strip_js_comments(raw_text) if fpath.suffix.lower() != ".html" else raw_text
            file_contents.append((fpath, cleaned_text))
        except OSError:
            continue

    combined_text = "\n".join(text for _, text in file_contents)
    uses_three_or_r3f = bool(
        re.search(
            r"""(?:from\s+["']three|from\s+["']@react-three/fiber|THREE\.WebGLRenderer|THREE\.WebGPURenderer|<Canvas\b)""",
            combined_text,
        )
    )
    project_has_environment = bool(
        re.search(r"""(?:scene\.environment|<Environment\b|PMREMGenerator|RoomEnvironment)""", combined_text)
    )
    project_has_light = bool(
        re.search(
            r"""\b(?:DirectionalLight|directionalLight|PointLight|pointLight|SpotLight|spotLight|RectAreaLight|rectAreaLight|AmbientLight|ambientLight|HemisphereLight|hemisphereLight|Lightformer)\b""",
            combined_text,
        )
    )
    project_has_metallic_pbr = bool(
        re.search(r"""\b(?:MeshStandardMaterial|meshStandardMaterial|MeshPhysicalMaterial|meshPhysicalMaterial)\b""", combined_text)
        and re.search(r"""\bmetalness\b""", combined_text)
    )
    project_has_suspense = bool(re.search(r"""<Suspense\b""", combined_text))
    project_has_webgl2_post = bool(
        re.search(r"""(?:@react-three/postprocessing|\bEffectComposer\b)""", combined_text)
    )
    project_has_webgpu_tsl = bool(
        re.search(r"""(?:\bWebGPURenderer\b|\bRenderPipeline\b|THREE\.PostProcessing\b|three/tsl|three/addons/tsl)""", combined_text)
    )

    for fpath, text in file_contents:
        rel = fpath.relative_to(static_dir).as_posix()

        for addon in R188_REMOVED_ADDONS:
            for m in re.finditer(rf"\b{re.escape(addon)}\b", text):
                line_no = _line_number_at(text, m.start())
                violations.append(
                    {
                        "rule": "r188-removed-addon",
                        "severity": "error",
                        "detail": f"Removed Three.js r188 addon/symbol '{addon}' detected.",
                        "location": f"{rel}:{line_no}",
                    }
                )

        for m in re.finditer(r"\bLightProbe(?:Helper|Generator)?\b", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r188-deprecated-lightprobe",
                    "severity": "error",
                    "detail": "Deprecated non-lighting 'LightProbe'/'LightProbeGenerator' in Three.js r188; use PMREM <Environment> + directional lights.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\bTHREE\.PostProcessing\b", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r183-deprecated-postprocessing",
                    "severity": "warning",
                    "detail": "THREE.PostProcessing was renamed to RenderPipeline in Three.js r183+; migrate to RenderPipeline.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\btrackTimestamp\b", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r188-deprecated-track-timestamp",
                    "severity": "error",
                    "detail": "Deprecated 'trackTimestamp' detected; migrate GPU timing to 'GPUTimer'.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\bnew\s+(?:THREE\.)?Clock\s*\(", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r183-deprecated-clock",
                    "severity": "error",
                    "detail": "THREE.Clock was deprecated in Three.js r183; migrate to THREE.Timer.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\bPCFSoftShadowMap\b", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r186-removed-pcfsoftshadowmap",
                    "severity": "error",
                    "detail": "PCFSoftShadowMap was deprecated/removed in Three.js r186; use THREE.PCFShadowMap.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\.(?:renderAsync|computeAsync)(?:\?\.)?\s*\(", text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "r181-deprecated-render-async",
                    "severity": "error",
                    "detail": f"Deprecated WebGPU async call '{m.group(0).strip()}' (deprecated in r181); await renderer.init() once then use synchronous render()/compute().",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"\b(rangeFog|viewportResolution)\b", text):
            line_no = _line_number_at(text, m.start())
            repl = "densityFogFactor" if m.group(1) == "rangeFog" else "screenSize"
            violations.append(
                {
                    "rule": "r186-removed-tsl-symbol",
                    "severity": "error",
                    "detail": f"Removed TSL symbol '{m.group(1)}' (removed in r186); migrate to '{repl}'.",
                    "location": f"{rel}:{line_no}",
                }
            )

        for m in re.finditer(r"""<Environment\b[^>]*\bpreset\s*=\s*['"][^'"]+['"]""", text, re.DOTALL):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "external-hdr-environment-preset",
                    "severity": "error",
                    "detail": "<Environment preset=\"...\"> fetches remote CDN .hdr files; use procedural <Environment resolution={256}><Lightformer ... /></Environment> or RoomEnvironment.",
                    "location": f"{rel}:{line_no}",
                }
            )

        light_matches = list(
            re.finditer(r"\b(?:AmbientLight|HemisphereLight|ambientLight|hemisphereLight)\b", text)
        )
        if light_matches:
            has_pbr = bool(
                re.search(
                    r"\b(?:metalness|PhysicalMaterial|MeshPhysicalMaterial|meshPhysicalMaterial|MeshStandardMaterial|meshStandardMaterial)\b",
                    combined_text,
                )
            )
            severity = "error" if (has_pbr and not project_has_environment) else "warning"
            line_no = _line_number_at(text, light_matches[0].start())
            detail = (
                "AmbientLight/HemisphereLight on PBR materials without <Environment>/scene.environment risks specular blowout."
                if severity == "error"
                else "AmbientLight/HemisphereLight detected; keep intensity low so PBR specular contrast is preserved."
            )
            violations.append(
                {
                    "rule": "pbr-specular-blowout",
                    "severity": severity,
                    "detail": detail,
                    "location": f"{rel}:{line_no}",
                }
            )

        file_webgl2_post = bool(re.search(r"""(?:@react-three/postprocessing|\bEffectComposer\b)""", text))
        file_webgpu = bool(
            re.search(r"""(?:\bWebGPURenderer\b|\bRenderPipeline\b|THREE\.PostProcessing\b|three/tsl|three/addons/tsl)""", text)
        )
        if file_webgl2_post and file_webgpu:
            violations.append(
                {
                    "rule": "mixed-render-pipeline",
                    "severity": "error",
                    "detail": "Mixed WebGL2 (@react-three/postprocessing / EffectComposer) and WebGPU (WebGPURenderer / TSL / RenderPipeline) in one file.",
                    "location": f"{rel}:1",
                }
            )

        for m in EXTERNAL_3D_URL_RE.finditer(text):
            line_no = _line_number_at(text, m.start())
            violations.append(
                {
                    "rule": "external-3d-asset-url",
                    "severity": "error",
                    "detail": f"External 3D asset URL banned by zero-hallucinated-asset rule: {m.group(0)}",
                    "location": f"{rel}:{line_no}",
                }
            )

        for line_no, body in _extract_useframe_bodies(text):
            if (
                re.search(r"(?<!\?\.)(?<![.\w])set[A-Z]\w*\s*\(", body)
                or re.search(r"(?<!\?\.)(?<![.\w])dispatch\s*\(", body)
            ):
                violations.append(
                    {
                        "rule": "useframe-setstate",
                        "severity": "error",
                        "detail": "React state setter called inside useFrame(); mutate refs or Rapier bodies directly for 0-rerender loops.",
                        "location": f"{rel}:{line_no}",
                    }
                )

        physics_match = re.search(r"<Physics\b", text)
        if physics_match and not project_has_suspense:
            violations.append(
                {
                    "rule": "rapier-missing-suspense",
                    "severity": "error",
                    "detail": "@react-three/rapier <Physics> must be wrapped in <Suspense> for safe WASM initialization.",
                    "location": f"{rel}:{_line_number_at(text, physics_match.start())}",
                }
            )

        if re.search(r"(?:\.map\s*\(|Array\.from\s*\(|for\s*\()[\s\S]{0,400}<RigidBody\b", text) and "<InstancedRigidBodies" not in text:
            violations.append(
                {
                    "rule": "rapier-non-instanced-loop",
                    "severity": "warning",
                    "detail": "Multiple <RigidBody> elements spawned in a loop; prefer <InstancedRigidBodies> to stay under 60 draw calls.",
                    "location": f"{rel}:1",
                }
            )

        alloc_match = IMPERATIVE_THREE_ALLOC_RE.search(text)
        if alloc_match and ".dispose(" not in text:
            violations.append(
                {
                    "rule": "missing-three-dispose",
                    "severity": "error",
                    "detail": f"Imperative Three.js allocation ({alloc_match.group(0)}) lacks .dispose() cleanup.",
                    "location": f"{rel}:{_line_number_at(text, alloc_match.start())}",
                }
            )

        canvas_match = re.search(r"<Canvas\b([^>]*)>", text, re.DOTALL)
        if canvas_match and "dpr" not in canvas_match.group(1):
            violations.append(
                {
                    "rule": "missing-dpr-clamp",
                    "severity": "warning",
                    "detail": "<Canvas> is missing explicit dpr={[1, 2]} pixel-ratio clamp.",
                    "location": f"{rel}:{_line_number_at(text, canvas_match.start())}",
                }
            )

    if project_has_webgl2_post and project_has_webgpu_tsl and not any(
        v["rule"] == "mixed-render-pipeline" for v in violations
    ):
        violations.append(
            {
                "rule": "mixed-render-pipeline",
                "severity": "error",
                "detail": "Project mixes WebGL2 (@react-three/postprocessing / EffectComposer) with WebGPU/TSL (WebGPURenderer / THREE.PostProcessing).",
                "location": ".",
            }
        )

    if uses_three_or_r3f:
        if project_has_metallic_pbr and not project_has_environment and not project_has_light:
            violations.append(
                {
                    "rule": "unlit-pbr-metallic",
                    "severity": "error",
                    "detail": "Metallic MeshStandardMaterial/MeshPhysicalMaterial renders pitch black with zero lights and zero <Environment>/PMREM IBL.",
                    "location": ".",
                }
            )
        if "webglcontextlost" not in combined_text:
            violations.append(
                {
                    "rule": "missing-webglcontextlost",
                    "severity": "error",
                    "detail": "Three.js/R3F scene lacks a 'webglcontextlost' recovery handler.",
                    "location": ".",
                }
            )
        if "prefers-reduced-motion" not in combined_text and "useReducedMotion" not in combined_text:
            violations.append(
                {
                    "rule": "missing-reduced-motion",
                    "severity": "warning",
                    "detail": "Three.js/R3F scene lacks a prefers-reduced-motion / static poster fallback.",
                    "location": ".",
                }
            )

    checks = {
        "files_scanned": len(file_contents),
        "uses_three_or_r3f": uses_three_or_r3f,
        "has_webglcontextlost": "webglcontextlost" in combined_text if uses_three_or_r3f else None,
        "has_reduced_motion": (
            ("prefers-reduced-motion" in combined_text or "useReducedMotion" in combined_text)
            if uses_three_or_r3f
            else None
        ),
    }
    return violations, checks


def audit_live_url(
    url: str, out_dir: Path | None
) -> tuple[list[dict[str, str]], dict[str, Any], list[str], int]:
    """Run headless Chromium SwiftShader WebGL audit on a loopback or file:// URL."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return (
            [
                {
                    "rule": "missing-playwright",
                    "severity": "error",
                    "detail": "Playwright Python package is required for --url mode.",
                    "location": url,
                }
            ],
            {},
            [],
            2,
        )

    violations: list[dict[str, str]] = []
    artifacts: list[str] = []
    checks: dict[str, Any] = {
        "canvas_found": False,
        "canvas_box": None,
        "pixel_variance": None,
        "console_errors": [],
        "page_errors": [],
        "scroll_sweep": [0.0, 0.5, 1.0],
    }

    console_errors: list[str] = []
    page_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                ],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})

            def on_console(msg: Any) -> None:
                text = msg.text or ""
                low = text.lower()
                if msg.type == "error" or (
                    msg.type == "warning" and any(kw in low for kw in SHADER_ERROR_KEYWORDS)
                ):
                    console_errors.append(f"[{msg.type}] {text}")

            page.on("console", on_console)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: console_errors.append(
                    f"[http {resp.status}] {resp.url}"
                )
                if resp.status >= 400
                else None,
            )

            try:
                page.goto(url, wait_until="load", timeout=15000)
            except Exception as exc:
                browser.close()
                return (
                    [
                        {
                            "rule": "unreachable-url",
                            "severity": "error",
                            "detail": f"Failed to load target URL {url}: {exc}",
                            "location": url,
                        }
                    ],
                    checks,
                    artifacts,
                    2,
                )

            page.evaluate(
                "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
            )

            canvas = page.locator("canvas").first
            canvas_count = page.locator("canvas").count()
            box = canvas.bounding_box() if canvas_count > 0 else None
            if canvas_count == 0 or not box or box["width"] <= 0 or box["height"] <= 0:
                violations.append(
                    {
                        "rule": "missing-or-zero-canvas",
                        "severity": "error",
                        "detail": "No visible non-zero <canvas> element rendered.",
                        "location": url,
                    }
                )
            else:
                checks["canvas_found"] = True
                checks["canvas_box"] = box
                clip_x = max(0.0, float(box["x"]))
                clip_y = max(0.0, float(box["y"]))
                clip_w = min(1440.0 - clip_x, float(box["width"]))
                clip_h = min(900.0 - clip_y, float(box["height"]))
                if clip_w > 0 and clip_h > 0:
                    png_bytes = page.screenshot(
                        clip={"x": clip_x, "y": clip_y, "width": clip_w, "height": clip_h},
                        animations="disabled",
                    )
                else:
                    png_bytes = canvas.screenshot(animations="disabled")
                if out_dir is not None:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    shot_path = out_dir / "canvas.png"
                    shot_path.write_bytes(png_bytes)
                    artifacts.append(str(shot_path))

                variance_info = check_png_non_blank(png_bytes)
                checks["pixel_variance"] = variance_info
                if not variance_info["non_blank"]:
                    violations.append(
                        {
                            "rule": "blank-canvas",
                            "severity": "error",
                            "detail": f"<canvas> rendered a uniform/blank frame (unique_colors={variance_info['unique_colors']}).",
                            "location": url,
                        }
                    )

            for ratio in (0.0, 0.5, 1.0):
                page.evaluate(
                    """(r) => {
                        const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
                        window.scrollTo(0, maxY * r);
                        window.dispatchEvent(new Event('scroll'));
                    }""",
                    ratio,
                )
                page.evaluate(
                    "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
                )
                page.wait_for_timeout(80)

            browser.close()
    except Exception as exc:
        return (
            [
                {
                    "rule": "playwright-runtime-error",
                    "severity": "error",
                    "detail": f"Playwright Chromium audit error: {exc}",
                    "location": url,
                }
            ],
            checks,
            artifacts,
            2,
        )

    checks["console_errors"] = console_errors
    checks["page_errors"] = page_errors

    for msg in console_errors:
        violations.append(
            {
                "rule": "webgl-console-error",
                "severity": "error",
                "detail": msg,
                "location": url,
            }
        )
    for err in page_errors:
        violations.append(
            {
                "rule": "uncaught-pageerror",
                "severity": "error",
                "detail": err,
                "location": url,
            }
        )

    return violations, checks, artifacts, 0


def build_report(
    modes: list[str],
    violations: list[dict[str, str]],
    checks: dict[str, Any],
    artifacts: list[str],
) -> dict[str, Any]:
    errors = sum(1 for v in violations if v.get("severity") == "error")
    warnings = sum(1 for v in violations if v.get("severity") == "warning")
    status = "PASS" if errors == 0 else "FAIL"
    return {
        "status": status,
        "mode": modes,
        "summary": {"errors": errors, "warnings": warnings},
        "checks": checks,
        "violations": violations,
        "artifacts": artifacts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit 3D Three.js/R3F projects statically and via headless Chromium WebGL."
    )
    parser.add_argument("--url", help="Local loopback (127.0.0.1/localhost) or file:// URL")
    parser.add_argument("--static-dir", help="Directory of JS/TS/TSX/HTML source files to audit")
    parser.add_argument("--out-dir", help="Directory to store captured <canvas> PNG artifacts")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args()

    def _fail_cli(msg: str) -> int:
        if args.json:
            print(json.dumps({"status": "ERROR", "error": msg, "violations": []}, indent=2))
        print(f"Error: {msg}", file=sys.stderr)
        return 2

    if not args.url and not args.static_dir:
        parser.print_usage(sys.stderr)
        return _fail_cli("specify --url and/or --static-dir")

    modes: list[str] = []
    all_violations: list[dict[str, str]] = []
    combined_checks: dict[str, Any] = {}
    artifacts: list[str] = []

    if args.static_dir:
        sdir = Path(args.static_dir)
        if not sdir.exists() or not sdir.is_dir():
            return _fail_cli(f"--static-dir does not exist: {sdir}")
        modes.append("static")
        sv, sc = audit_static_dir(sdir)
        all_violations.extend(sv)
        combined_checks["static"] = sc

    if args.url:
        if not is_allowed_local_url(args.url):
            return _fail_cli(
                f"--url only permits http(s)://127.0.0.1, http(s)://localhost, or file:// (got {args.url})"
            )
        modes.append("url")
        out_dir = Path(args.out_dir) if args.out_dir else None
        uv, uc, u_art, exit_override = audit_live_url(args.url, out_dir)
        all_violations.extend(uv)
        combined_checks["url"] = uc
        artifacts.extend(u_art)
        if exit_override != 0:
            report = build_report(modes, all_violations, combined_checks, artifacts)
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(f"FAIL (exit {exit_override}): {uv[0]['detail']}")
            return exit_override

    report = build_report(modes, all_violations, combined_checks, artifacts)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"webgl_audit: {report['status']} "
            f"(errors={report['summary']['errors']}, warnings={report['summary']['warnings']})"
        )
        for v in all_violations:
            print(f"  [{v['severity'].upper()}] {v['rule']} ({v['location']}): {v['detail']}")

    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
