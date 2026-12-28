#!/usr/bin/env python3
"""
Description-driven eval runner for webgl-pro-max.
Reads the live SKILL.md frontmatter (name, description, Do NOT use for:, metadata.tags)
and scores positive/negative prompts directly against SKILL.md without hardcoded keyword tables.
Usage: python run_evals.py <path-to-evals.json> [--skill-md <path>] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

MIN_POSITIVE_EVALS = 5
MIN_NEGATIVE_EVALS = 5
PROMPT_PREVIEW_CHARS = 110
TRIGGER_THRESHOLD = 2.0

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "for", "from", "in",
    "into", "is", "it", "not", "of", "on", "or", "our", "that", "the", "their",
    "this", "to", "use", "using", "via", "when", "with", "build", "create",
    "design", "make", "write", "run", "based", "only", "new", "mode", "all",
    "any", "check", "system", "web", "app", "site", "code", "file",
}


def _stem(tok: str) -> str:
    t = tok.lower().strip("._-")
    if len(t) <= 3:
        return t
    if t.endswith("ing") and len(t) > 5:
        return t[:-3]
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("es") and len(t) > 4 and not t.endswith(("ses", "xes", "zes")):
        return t[:-1]
    if t.endswith("s") and not t.endswith("ss") and len(t) > 3:
        return t[:-1]
    return t


def _strip_prompt_negations(prompt: str) -> str:
    cleaned = re.sub(r"\bwithout\b(?:(?![;!?]|\.\s|\.$).)+", " ", prompt, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bno\s+[a-z0-9/+-]+(?:\s+(?:or|and)\s+[a-z0-9/+-]+)*", " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def _tokenize(text: str) -> tuple[set[str], set[str]]:
    raw = re.findall(r"/?[a-z0-9][a-z0-9_.-]*", text.lower())
    stems: list[str] = []
    for tok in raw:
        parts = re.split(r"[/\-]", tok)
        if len(parts) > 1:
            whole = _stem(tok)
            if whole and len(whole) >= 2 and whole not in STOPWORDS:
                stems.append(whole)
        for part in parts:
            s = _stem(part)
            if s and len(s) >= 2 and s not in STOPWORDS:
                stems.append(s)
    unigrams = set(stems)
    bigrams = {f"{stems[i]} {stems[i + 1]}" for i in range(len(stems) - 1)}
    return unigrams, bigrams


def _parse_skill_md(skill_md: Path) -> dict[str, Any]:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n([\s\S]*)$", text, re.DOTALL)
    if not fm_match:
        return {"name": skill_md.parent.name, "description": "", "tags": [], "body": text}

    fm_text, body = fm_match.group(1), fm_match.group(2)
    name = ""
    desc = ""
    tags: list[str] = []

    lines = fm_text.splitlines()
    i = 0
    in_tags = False
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if in_tags and stripped.startswith("- "):
            tags.append(stripped[2:].strip().strip('"').strip("'"))
            i += 1
            continue
        if ":" in raw:
            key, val = raw.split(":", 1)
            k = key.strip()
            v = val.strip()
            in_tags = (k == "tags" and not v)
            if k == "name":
                name = v.strip('"').strip("'")
            elif k == "description":
                if v in {">", ">-", "|", "|-"}:
                    blk: list[str] = []
                    i += 1
                    while i < len(lines) and (lines[i].startswith("  ") or not lines[i].strip()):
                        blk.append(lines[i].strip())
                        i += 1
                    desc = " ".join(p for p in blk if p).strip()
                    continue
                desc = v.strip('"').strip("'")
            elif k == "tags" and v.startswith("[") and v.endswith("]"):
                tags = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
        i += 1

    body_no_code = re.sub(r"```[\s\S]*?```", "", body)
    return {"name": name or skill_md.parent.name, "description": desc, "tags": tags, "body": body_no_code}


def build_profile(skill_md: Path) -> dict[str, Any]:
    parsed = _parse_skill_md(skill_md)
    desc = parsed["description"]
    parts = re.split(r"Do\s+NOT\s+use\s+for\s*:", desc, maxsplit=1, flags=re.IGNORECASE)
    pos_desc = parts[0]
    neg_desc = parts[1] if len(parts) > 1 else ""

    fm_text = f"{parsed['name']} {pos_desc} {' '.join(parsed['tags'])}"
    fm_uni, fm_bi = _tokenize(fm_text)
    neg_uni, neg_bi = _tokenize(neg_desc)
    body_uni, _ = _tokenize(parsed["body"])

    explicit_cmds = {m.lower() for m in re.findall(r"/[a-z][a-z0-9_-]+", pos_desc)}
    explicit_cmds.add(parsed["name"].lower())
    excluded_skills = {m.lower() for m in re.findall(r"\(([a-z0-9][a-z0-9-]+)\)", neg_desc)}
    neg_only_uni = neg_uni - fm_uni

    return {
        "name": parsed["name"],
        "description": desc,
        "fm_uni": fm_uni,
        "fm_bi": fm_bi,
        "body_uni": body_uni - fm_uni - neg_only_uni,
        "neg_uni": neg_only_uni,
        "neg_bi": neg_bi - fm_bi,
        "explicit_cmds": explicit_cmds,
        "excluded_skills": excluded_skills,
    }


def score_prompt(prompt: str, profile: dict[str, Any]) -> dict[str, Any]:
    low = prompt.lower()
    for excl in profile["excluded_skills"]:
        if excl in low:
            return {
                "score": -5.0,
                "frontmatter_hits": 0,
                "body_hits": 0,
                "negative_hits": 2,
                "triggered": False,
            }

    if any(cmd in low for cmd in profile["explicit_cmds"] if cmd):
        return {
            "score": 10.0,
            "frontmatter_hits": 3,
            "body_hits": 0,
            "negative_hits": 0,
            "triggered": True,
        }

    cleaned = _strip_prompt_negations(prompt)
    p_uni, p_bi = _tokenize(cleaned)

    fm_hits = sorted(p_uni & profile["fm_uni"])
    fm_bi_hits = sorted(p_bi & profile["fm_bi"])
    body_hits = sorted(p_uni & profile["body_uni"])
    neg_hits = sorted(p_uni & profile["neg_uni"])
    neg_bi_hits = sorted(p_bi & profile["neg_bi"])

    fm_score = (2.0 * len(fm_hits)) + (1.5 * len(fm_bi_hits))
    body_bonus = min(1.5, 0.4 * len(body_hits)) if fm_hits else 0.0
    neg_penalty = (2.5 * len(neg_hits)) + (2.0 * len(neg_bi_hits))
    total = round(fm_score + body_bonus - neg_penalty, 2)

    triggered = (len(fm_hits) >= 1) and (total >= TRIGGER_THRESHOLD)
    return {
        "score": total,
        "frontmatter_hits": len(fm_hits),
        "body_hits": len(body_hits),
        "negative_hits": len(neg_hits),
        "triggered": triggered,
    }


def load_evals(filepath: str) -> dict[str, Any]:
    path = Path(filepath)
    if not path.exists():
        print(f"Error: {filepath} not found", file=sys.stderr)
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _profile_from_fields(name: str, description: str, tags: list[str], body: str = "") -> dict[str, Any]:
    parts = re.split(r"Do\s+NOT\s+use\s+for\s*:", description, maxsplit=1, flags=re.IGNORECASE)
    pos_desc = parts[0]
    neg_desc = parts[1] if len(parts) > 1 else ""

    fm_text = f"{name} {pos_desc} {' '.join(tags)}"
    fm_uni, fm_bi = _tokenize(fm_text)
    neg_uni, neg_bi = _tokenize(neg_desc)
    body_uni, _ = _tokenize(body)

    explicit_cmds = {m.lower() for m in re.findall(r"/[a-z][a-z0-9_-]+", pos_desc)}
    explicit_cmds.add(name.lower())
    excluded_skills = {m.lower() for m in re.findall(r"\(([a-z0-9][a-z0-9-]+)\)", neg_desc)}
    neg_only_uni = neg_uni - fm_uni

    return {
        "name": name,
        "description": description,
        "fm_uni": fm_uni,
        "fm_bi": fm_bi,
        "body_uni": body_uni - fm_uni - neg_only_uni,
        "neg_uni": neg_only_uni,
        "neg_bi": neg_bi - fm_bi,
        "explicit_cmds": explicit_cmds,
        "excluded_skills": excluded_skills,
    }


def _discover_peer_profiles(skill_md: Path) -> list[dict[str, Any]]:
    peers: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        repo_root = skill_md.resolve().parents[3]
        suite_parent = repo_root.parent
    except IndexError:
        suite_parent = None
    if suite_parent and suite_parent.is_dir():
        for candidate in sorted(suite_parent.glob("*/.agents/skills/*/SKILL.md")):
            if candidate.resolve() == skill_md.resolve():
                continue
            prof = build_profile(candidate)
            peers.append(prof)
            seen.add(prof["name"])
    snap = skill_md.resolve().parent / "evals" / "peer_snapshots.json"
    if snap.is_file():
        try:
            sdata = json.loads(snap.read_text(encoding="utf-8"))
            for item in sdata.get("peers", []):
                pname = str(item.get("name", "")).strip()
                pdesc = str(item.get("description", "")).strip()
                ptags = [str(t) for t in item.get("tags", [])]
                if pname and pdesc and pname not in seen:
                    peers.append(_profile_from_fields(pname, pdesc, ptags))
                    seen.add(pname)
        except (OSError, json.JSONDecodeError):
            pass
    return peers


def validate_evals_data(
    data: dict[str, Any],
    skill_md: Path | None = None,
) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]]:
    errors: list[str] = []
    results: list[dict[str, Any]] = []
    skill_name = str(data.get("skill_name", "")).strip()
    if not skill_name:
        errors.append("Missing 'skill_name'")
    evals = data.get("evals")
    if not isinstance(evals, list):
        return errors + ["'evals' must be a list"], results, {}

    if skill_md is None or not skill_md.is_file():
        return errors + [f"SKILL.md not found for description-driven routing: {skill_md}"], results, {}

    profile = build_profile(skill_md)
    peers = _discover_peer_profiles(skill_md)
    if not profile["description"]:
        errors.append("SKILL.md has empty frontmatter description")

    pos_count = 0
    neg_count = 0
    pos_passed = 0
    neg_passed = 0

    for ev in evals:
        eid = ev.get("id", "?")
        ev_type = ev.get("type")
        prompt = str(ev.get("prompt", "")).strip()
        exp_skill = ev.get("expected_skill")

        self_eval = score_prompt(prompt, profile)
        triggered = self_eval["triggered"]

        best_peer = None
        best_peer_score = TRIGGER_THRESHOLD - 0.01
        for peer in peers:
            ps = score_prompt(prompt, peer)
            if ps["triggered"] and ps["score"] > best_peer_score:
                best_peer_score = ps["score"]
                best_peer = peer["name"]

        if triggered and best_peer is not None and best_peer_score > self_eval["score"]:
            triggered = False

        routed = skill_name if triggered else (best_peer or "none")

        if ev_type == "positive":
            pos_count += 1
            if ev.get("expected_trigger") is not True:
                errors.append(f"Eval {eid}: positive eval must have expected_trigger=true")
            if triggered:
                pos_passed += 1
            else:
                errors.append(
                    f"Eval {eid}: positive prompt failed to trigger '{skill_name}' "
                    f"(score={self_eval['score']}, fm_hits={self_eval['frontmatter_hits']}, routed={routed})"
                )
        elif ev_type == "negative":
            neg_count += 1
            if ev.get("expected_trigger") is not False:
                errors.append(f"Eval {eid}: negative eval must have expected_trigger=false")
            if not triggered:
                neg_passed += 1
            else:
                errors.append(
                    f"Eval {eid}: negative prompt falsely triggered '{skill_name}' "
                    f"(score={self_eval['score']}, expected={exp_skill})"
                )
        else:
            errors.append(f"Eval {eid}: invalid or missing 'type' (expected positive|negative)")

        if not prompt:
            errors.append(f"Eval {eid}: empty prompt")
        exps = ev.get("expectations", [])
        if not isinstance(exps, list) or len(exps) == 0:
            errors.append(f"Eval {eid}: expectations must be a non-empty list")

        results.append(
            {
                "id": eid,
                "type": ev_type,
                "expected_trigger": ev.get("expected_trigger"),
                "triggered": triggered,
                "expected_skill": exp_skill,
                "routed": routed,
                "score": self_eval["score"],
                "frontmatter_hits": self_eval["frontmatter_hits"],
                "negative_hits": self_eval["negative_hits"],
            }
        )

    if pos_count < MIN_POSITIVE_EVALS:
        errors.append(f"Need >= {MIN_POSITIVE_EVALS} positive evals (found {pos_count})")
    if neg_count < MIN_NEGATIVE_EVALS:
        errors.append(f"Need >= {MIN_NEGATIVE_EVALS} negative evals (found {neg_count})")

    metrics = {
        "positive_recall": round((pos_passed / pos_count) * 100, 1) if pos_count else 0.0,
        "negative_specificity": round((neg_passed / neg_count) * 100, 1) if neg_count else 0.0,
        "missed_positives": pos_count - pos_passed,
        "false_triggers": neg_count - neg_passed,
        "peers_loaded": [p["name"] for p in peers],
        "source_skill_md": str(skill_md),
    }
    return errors, results, metrics


def print_eval_summary(data: dict[str, Any], results: list[dict[str, Any]], metrics: dict[str, Any]) -> None:
    skill_name = data.get("skill_name", "unknown")
    evals = data.get("evals", [])
    positives = sum(1 for e in evals if e.get("type") == "positive")
    negatives = sum(1 for e in evals if e.get("type") == "negative")
    total_expectations = sum(len(e.get("expectations", [])) for e in evals)
    by_id = {r["id"]: r for r in results}

    print(f"Skill: {skill_name} (v{data.get('version', 'unknown')})")
    print(
        f"Description-driven routing: recall={metrics.get('positive_recall', 0)}% "
        f"| specificity={metrics.get('negative_specificity', 0)}% "
        f"| positive={positives}, negative={negatives}"
    )
    print("=" * 60)

    for ev in evals:
        eid = ev.get("id", "?")
        r = by_id.get(eid, {})
        prompt = ev.get("prompt", "")
        expectations = ev.get("expectations", [])
        print(
            f"\n--- Eval #{eid} [{ev.get('type')}] triggered={r.get('triggered')} "
            f"score={r.get('score')} routed={r.get('routed')} ---"
        )
        suffix = "..." if len(prompt) > PROMPT_PREVIEW_CHARS else ""
        print(f"Prompt: {prompt[:PROMPT_PREVIEW_CHARS]}{suffix}")
        print(f"Assertions: {len(expectations)}")

    print("\n" + "=" * 60)
    print(f"Total: {len(evals)} evals, {total_expectations} assertions")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate evals.json against live SKILL.md description routing.")
    parser.add_argument("filepath", help="Path to evals.json")
    parser.add_argument("--skill-md", default=None, help="Optional explicit path to SKILL.md")
    parser.add_argument("--json", action="store_true", help="Output JSON summary")
    args = parser.parse_args()

    evals_path = Path(args.filepath).resolve()
    skill_md = Path(args.skill_md).resolve() if args.skill_md else (evals_path.parent.parent / "SKILL.md")
    data = load_evals(str(evals_path))
    errors, results, metrics = validate_evals_data(data, skill_md=skill_md)

    if args.json:
        evals = data.get("evals", [])
        print(
            json.dumps(
                {
                    "status": "PASS" if not errors else "FAIL",
                    "skill_name": data.get("skill_name"),
                    "total": len(evals),
                    "positive": sum(1 for e in evals if e.get("type") == "positive"),
                    "negative": sum(1 for e in evals if e.get("type") == "negative"),
                    "metrics": metrics,
                    "results": results,
                    "errors": errors,
                },
                indent=2,
            )
        )
    else:
        print_eval_summary(data, results, metrics)
        if errors:
            print("\nValidation Errors:")
            for err in errors:
                print(f"  - {err}")

    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
