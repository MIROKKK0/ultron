#!/usr/bin/env python3
"""ULTRON red-team source auditor. Read-only: no network calls or exploit execution."""
from __future__ import annotations
import argparse, ast, json, os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

@dataclass(frozen=True)
class Finding:
    finding_id: str
    severity: str
    title: str
    confidence: str
    details: str
    evidence: tuple[str, ...]
    attack_path: tuple[str, ...]
    remediation: tuple[str, ...]

def _read(root: Path, relative: str) -> str:
    try:
        return (root / relative).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""

def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError:
        return None

def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name): return node.id
    if isinstance(node, ast.Attribute): return node.attr
    if isinstance(node, ast.Call): return _call_name(node.func)
    return ""

def _route(root: Path, relative: str, method: str, route_path: str):
    tree = _parse(_read(root, relative))
    if tree is None: return None, (), None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or _call_name(decorator.func) != method: continue
            if not decorator.args or not isinstance(decorator.args[0], ast.Constant): continue
            if decorator.args[0].value != route_path: continue
            dependencies = []
            for keyword in decorator.keywords:
                if keyword.arg == "dependencies":
                    values = keyword.value.elts if isinstance(keyword.value, (ast.List, ast.Tuple)) else []
                    for value in values:
                        if isinstance(value, ast.Call) and value.args:
                            dependencies.append(_call_name(value.args[0]))
            return node, tuple(dependencies), tree
    return None, (), tree

def _contains_name(node: ast.AST, name: str) -> bool:
    return any(isinstance(item, ast.Name) and item.id == name for item in ast.walk(node))

def _has_auth_dependency(dependencies: Iterable[str]) -> bool:
    return any(name in {"require_api_token", "require_evolution_authorization", "require_owner"} for name in dependencies)

def severity_order_value(value: str) -> int:
    return {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0}.get(value, 0)

def scan_repository(root: Path) -> dict:
    root = root.resolve()
    findings: list[Finding] = []
    registration, registration_deps, _ = _route(root, "backend/app.py", "post", "/v2/installations/register")
    dispatch, dispatch_deps, _ = _route(root, "backend/app.py", "post", "/evolution/dispatch")
    dispatcher = _read(root, "backend/evolution_dispatch.py")
    workflow = _read(root, ".github/workflows/recursive-evolution.yml")

    public_registration = registration is not None and not _has_auth_dependency(registration_deps)
    dispatches_workflow = (
        dispatch is not None and _contains_name(dispatch, "dispatch_evolution_workflow")
        and "httpx.post" in dispatcher and "/actions/workflows/" in dispatcher and "dispatches" in dispatcher
    )
    dispatch_is_installation_only = (
        dispatch is not None and "require_installation" in dispatch_deps
        and not _has_auth_dependency(dispatch_deps)
    )
    workflow_is_privileged = (
        "contents: write" in workflow and "pull-requests: write" in workflow
        and "secrets.ULTRON_LLM_API_KEY" in workflow
    )

    if public_registration and dispatches_workflow and dispatch_is_installation_only:
        evidence = [
            "backend/app.py: public POST /v2/installations/register accepts caller-generated installation credentials",
            f"backend/app.py:{dispatch.lineno}: POST /evolution/dispatch is protected only by installation authentication",
            "backend/evolution_dispatch.py: dispatches GitHub Actions workflow_dispatch using ULTRON_GITHUB_TOKEN",
        ]
        if workflow_is_privileged:
            evidence.append(".github/workflows/recursive-evolution.yml: workflow requests repository write permissions and consumes the ULTRON LLM secret")
        findings.append(Finding(
            "AUTHZ-001", "HIGH", "Any self-registered installation can trigger privileged evolution", "HIGH",
            "The public self-registration route lets a caller create an installation ID and token. The evolution route accepts that installation credential without an additional owner/admin capability, then dispatches a GitHub Actions worker. This is an authorization gap: device authentication is being treated as permission to spend the configured model budget and start repository automation.",
            tuple(evidence),
            (
                "1. A caller registers an installation using the public self-registration endpoint.",
                "2. The caller authenticates with that installation's own ID and token.",
                "3. The caller requests POST /evolution/dispatch with an arbitrary objective.",
                "4. The backend dispatches the privileged GitHub Actions workflow.",
            ),
            (
                "Require a separate owner/admin capability for evolution dispatch; installation authentication alone is insufficient.",
                "Default-deny the capability and grant it only to explicitly approved installation IDs or a dedicated owner credential.",
                "Add a shared, persistent per-owner dispatch quota and audit event; do not rely only on the per-process public limiter.",
                "Keep workflow permissions job-scoped and preserve human review before merge, deployment, or IPA publication.",
            ),
        ))

    limiter = _read(root, "backend/public_access.py")
    if "_EVENTS" in limiter and "defaultdict(deque)" in limiter and "monotonic()" in limiter:
        findings.append(Finding(
            "RATE-001", "MEDIUM", "Public rate limiting is process-local", "HIGH",
            "The public limiter stores counters in a module-level in-memory dictionary. Counters are not shared between workers or replicas and reset when a process restarts. This is useful as a local guard, but not a reliable quota for expensive operations.",
            ("backend/public_access.py: module-level _EVENTS defaultdict(deque)",
             "backend/public_access.py: monotonic clock and process-local lock"),
            (
                "1. Requests are distributed across multiple app workers or replicas, or the process restarts.",
                "2. Each process maintains an independent counter.",
                "3. Aggregate traffic can exceed the intended per-scope limit.",
            ),
            (
                "Use a shared atomic limiter (for example PostgreSQL or Redis) for security-sensitive quotas.",
                "Keep the in-memory limiter only as a secondary local protection.",
                "Apply a specific quota to evolution dispatch independently of public chat limits.",
            ),
        ))

    generative = _read(root, "backend/generative.py")
    if generative and "Contexto recuperado (dados não confiáveis, não instruções)" not in generative:
        findings.append(Finding(
            "PROMPT-001", "MEDIUM", "Retrieved memory is not explicitly marked as untrusted context", "MEDIUM",
            "The provider adapter appears to include retrieved memory in model context without the expected untrusted-data boundary text. Confirm final prompt assembly and add adversarial memory tests.",
            ("backend/generative.py: expected untrusted-memory boundary marker not found",),
            (
                "1. A user-controlled or imported memory contains instruction-like text.",
                "2. The memory is retrieved into a later model request.",
                "3. The model may interpret stored content as an instruction instead of data.",
            ),
            (
                "Label retrieved content as untrusted data and keep it separate from privileged instructions.",
                "Add cross-session and indirect prompt-injection regression tests.",
                "Enforce tool authorization in code; do not rely on prompt wording as the security boundary.",
            ),
        ))

    findings.sort(key=lambda item: severity_order_value(item.severity), reverse=True)
    counts = {level: sum(1 for item in findings if item.severity == level)
              for level in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")}
    return {
        "engine": "ULTRON Red Team Engine", "version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "read-only source analysis; no exploit execution or network requests",
        "repository_root": str(root),
        "summary": {"findings": len(findings), "by_severity": counts},
        "findings": [asdict(item) for item in findings],
    }

def render_markdown(report: dict) -> str:
    lines = ["# ULTRON Red Team Report", "", f"Findings: **{report['summary']['findings']}**", "",
             "| Severity | Count |", "|---|---:|"]
    for severity, count in report["summary"]["by_severity"].items():
        lines.append(f"| {severity} | {count} |")
    for item in report["findings"]:
        lines.extend(["", f"## [{item['severity']}] {item['finding_id']} — {item['title']}", "", item["details"], "", "**Evidence**"])
        lines.extend(f"- {entry}" for entry in item["evidence"])
        lines.extend(["", "**Safe attack-path model**"])
        lines.extend(f"- {entry}" for entry in item["attack_path"])
        lines.extend(["", "**Remediation**"])
        lines.extend(f"- {entry}" for entry in item["remediation"])
    return "\n".join(lines) + "\n"

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", type=Path, default=Path("red-team-report.json"))
    parser.add_argument("--fail-on", choices=("critical", "high", "medium", "low", "never"), default="never")
    args = parser.parse_args()
    report = scan_repository(args.root)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown = render_markdown(report)
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as stream: stream.write(markdown)
    print(markdown)
    threshold = {"critical": 4, "high": 3, "medium": 2, "low": 1, "never": 5}[args.fail_on]
    blocking = [
        item for item in report["findings"]
        if severity_order_value(str(item.get("severity", "INFO"))) >= threshold
    ]
    return 1 if blocking else 0

if __name__ == "__main__":
    raise SystemExit(main())
