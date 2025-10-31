#!/usr/bin/env python3
"""
DocAudit: catch documentation & config drift in Python projects.

Checks:
- Missing docstrings on public functions/classes
- README references to functions/classes that no longer exist
- Env var usage vs declaration in .env files
- Top-level JSON/YAML config keys not referenced in code

CLI:
  python -m docaudit [path] [--fail-on ...] [--tui]
  docaudit [path] [--fail-on ...] [--tui]
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple, Iterable

EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "dist",
    "build",
}


# ---------------------------
# File discovery / parsing
# ---------------------------
def walk_py_files(root: Path) -> List[Path]:
    files: List[Path] = []
    for p in root.rglob("*.py"):
        if any(part in EXCLUDE_DIRS for part in p.parts):
            continue
        files.append(p)
    return files


def get_defs_and_docstrings(py_path: Path) -> Tuple[Set[str], List[Tuple[str, int, str]]]:
    """Return (defined_symbol_names, missing_docstrings list[(kind, lineno, name)])"""
    try:
        src = py_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return set(), []
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set(), []

    missing: List[Tuple[str, int, str]] = []
    defined: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = node.name
            defined.add(name)
            if not name.startswith("_"):
                if ast.get_docstring(node) in (None, ""):
                    missing.append(("func", node.lineno, name))
        elif isinstance(node, ast.ClassDef):
            name = node.name
            defined.add(name)
            if not name.startswith("_"):
                if ast.get_docstring(node) in (None, ""):
                    missing.append(("class", node.lineno, name))
    return defined, missing


ENV_KEY_RE = re.compile(
    r"""(?:os\.getenv\s*\(\s*['"]([A-Z0-9_]+)['"]\s*\)|
         os\.environ\s*\[\s*['"]([A-Z0-9_]+)['"]\s*\])""",
    re.VERBOSE,
)


def find_env_uses(src: str) -> Set[str]:
    keys: Set[str] = set()
    for m in ENV_KEY_RE.finditer(src):
        k = m.group(1) or m.group(2)
        if k:
            keys.add(k)
    return keys


def parse_env_file(path: Path) -> Dict[str, str]:
    d: Dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return d
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        d[k.strip()] = v.strip().strip("'\"")
    return d


def collect_env_declared(root: Path) -> Dict[str, str]:
    declared: Dict[str, str] = {}
    candidates: List[Path] = []
    candidates += list(root.glob(".env"))
    candidates += list(root.glob("*.env"))
    if (root / "config").exists():
        candidates += list((root / "config").glob("*.env"))
    seen: Set[Path] = set()
    for p in candidates:
        if p.exists() and p not in seen:
            declared.update(parse_env_file(p))
            seen.add(p)
    return declared


def load_json_yaml_keys(root: Path) -> Set[str]:
    keys: Set[str] = set()

    # JSON (top-level keys)
    json_candidates: List[Path] = []
    json_candidates += list(root.glob("*.json"))
    if (root / "config").exists():
        json_candidates += list((root / "config").glob("*.json"))
    for p in json_candidates:
        try:
            obj = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(obj, dict):
                keys.update(map(str, obj.keys()))
        except Exception:
            pass

    # YAML (very light: top-level k:)
    yaml_candidates: List[Path] = []
    yaml_candidates += list(root.glob("*.yml"))
    yaml_candidates += list(root.glob("*.yaml"))
    if (root / "config").exists():
        yaml_candidates += list((root / "config").glob("*.yml"))
        yaml_candidates += list((root / "config").glob("*.yaml"))
    for p in yaml_candidates:
        try:
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not line or line.lstrip().startswith("#"):
                    continue
                if ":" in line and not line.startswith((" ", "\t")):
                    k = line.split(":", 1)[0].strip()
                    if k:
                        keys.add(k)
        except Exception:
            pass

    return keys


README_CALL_RE = re.compile(
    r"`([A-Za-z_][A-Za-z0-9_]*)\s*\(`|(^|\s)([A-Za-z_][A-Za-z0-9_]*)\s*\(",
    re.MULTILINE,
)


def readme_references(root: Path) -> Set[str]:
    names: Set[str] = set()
    for p in (root / "README.md", root / "readme.md"):
        if p.exists():
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for m in README_CALL_RE.finditer(txt):
                n = m.group(1) or m.group(3)
                if n:
                    names.add(n)
    return names


# ---------------------------
# Scanner / report
# ---------------------------
def scan_project(root: Path) -> Dict[str, object]:
    py_files = walk_py_files(root)
    defined_all: Set[str] = set()
    missing_docs: List[Tuple[str, Path, int, str]] = []
    used_env: Set[str] = set()

    for p in py_files:
        defined, miss = get_defs_and_docstrings(p)
        defined_all |= defined
        try:
            src = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            src = ""
        used_env |= find_env_uses(src)
        for kind, lineno, name in miss:
            missing_docs.append((kind, p, lineno, name))

    declared_env = collect_env_declared(root)
    config_keys = load_json_yaml_keys(root)
    readme_refs = readme_references(root)

    readme_missing = sorted([n for n in readme_refs if n not in defined_all])

    env_used_not_declared = sorted([k for k in used_env if k not in declared_env])
    env_declared_not_used = sorted([k for k in declared_env if k not in used_env])

    code_text_all = ""
    for p in py_files:
        try:
            code_text_all += p.read_text(encoding="utf-8", errors="ignore") + "\n"
        except Exception:
            pass
    config_unused = sorted([k for k in config_keys if (k not in code_text_all)])

    return {
        "py_files": len(py_files),
        "missing_docs": missing_docs,
        "readme_missing": readme_missing,
        "env_used_not_declared": env_used_not_declared,
        "env_declared_not_used": env_declared_not_used,
        "config_unused": config_unused,
        "declared_env_count": len(declared_env),
        "config_keys_count": len(config_keys),
    }


def print_report(result: Dict[str, object], fail_on: List[str]) -> int:
    issues = 0

    def header(title: str) -> None:
        print("\n" + title)
        print("-" * len(title))

    header("DocAudit Report")
    print(f"Scanned Python files: {result['py_files']}")

    missing_docs: List[Tuple[str, Path, int, str]] = result["missing_docs"]  # type: ignore
    if missing_docs:
        header(f"Missing docstrings ({len(missing_docs)})")
        for kind, path, line, name in sorted(
            missing_docs, key=lambda x: (str(x[1]), x[2])
        ):
            print(f"{path}:{line}  {kind} `{name}`")
        issues += 1
    else:
        print("No missing docstrings. ✅")

    readme_missing: List[str] = result["readme_missing"]  # type: ignore
    if readme_missing:
        header(f"README references missing symbols ({len(readme_missing)})")
        for name in readme_missing:
            print(f"- `{name}` (not found in code)")
        issues += 1
    else:
        print("\nREADME references match code. ✅")

    env_used_not_declared: List[str] = result["env_used_not_declared"]  # type: ignore
    env_declared_not_used: List[str] = result["env_declared_not_used"]  # type: ignore
    if env_used_not_declared or env_declared_not_used:
        header("Environment variable audit")
        if env_used_not_declared:
            print(
                f"- Used but not declared ({len(env_used_not_declared)}): "
                + ", ".join(env_used_not_declared)
            )
            issues += 1
        if env_declared_not_used:
            print(
                f"- Declared but not used ({len(env_declared_not_used)}): "
                + ", ".join(env_declared_not_used)
            )
    else:
        print("\nEnvironment variables look consistent. ✅")

    config_unused: List[str] = result["config_unused"]  # type: ignore
    if result["config_keys_count"] and config_unused:
        header(f"Config keys not referenced in code ({len(config_unused)})")
        for k in config_unused[:50]:
            print(f"- {k}")
        if len(config_unused) > 50:
            print(f"... and {len(config_unused)-50} more")
        issues += 1
    elif result["config_keys_count"]:
        print("\nConfig keys appear to be referenced. ✅")

    if not fail_on:
        return 0

    mapping = {
        "docs": bool(missing_docs),
        "readme": bool(readme_missing),
        "env": bool(env_used_not_declared),
        "config": bool(config_unused),
    }
    failed = 0
    for key in fail_on:
        if mapping.get(key, False):
            failed = 1
    if failed:
        header("CI status: FAIL")
    else:
        header("CI status: PASS")
    return failed


# ---------------------------
# TUI (optional; Textual)
# ---------------------------
def run_tui(result: Dict[str, object]) -> int:
    """Minimal, version-agnostic Textual UI. No TabbedContent used."""
    try:
        from textual.app import App, ComposeResult
        from textual.widgets import Header, Footer, Static
        from textual.containers import VerticalScroll
        from rich.markdown import Markdown
    except Exception:
        print("Textual is not installed. `pip install textual` or run without --tui.")
        return 2

    def md_summary(res: Dict[str, object]) -> str:
        lines: List[str] = [
            "# DocAudit Report",
            f"- Scanned Python files: **{res['py_files']}**",
            "",
        ]
        md_rows = res.get("missing_docs", [])
        rm = res.get("readme_missing", [])
        used_not = res.get("env_used_not_declared", [])
        decl_not = res.get("env_declared_not_used", [])
        cu = res.get("config_unused", [])
        if md_rows:
            lines.append(f"## Missing docstrings ({len(md_rows)})")
            for kind, path, line, name in sorted(
                md_rows, key=lambda x: (str(x[1]), x[2])
            ):
                lines.append(f"- `{path}:{line}` **{kind}** `{name}`")
            lines.append("")
        if rm:
            lines.append(f"## README references missing symbols ({len(rm)})")
            for n in rm:
                lines.append(f"- `{n}`")
            lines.append("")
        if used_not or decl_not:
            lines.append("## Environment variable audit")
            if used_not:
                lines.append(
                    f"- Used but not declared ({len(used_not)}): " + ", ".join(used_not)
                )
            if decl_not:
                lines.append(
                    f"- Declared but not used ({len(decl_not)}): "
                    + ", ".join(decl_not)
                )
            lines.append("")
        if res.get("config_keys_count") and cu:
            lines.append(f"## Config keys not referenced in code ({len(cu)})")
            for k in cu[:100]:
                lines.append(f"- `{k}`")
            if len(cu) > 100:
                lines.append(f"... and {len(cu)-100} more")
        if len(lines) <= 3:
            lines.append("\nEverything looks good. ✅")
        return "\n".join(lines)

    def md_section(title: str, items: Iterable[str]) -> str:
        items = list(items)
        out = [f"# {title}"]
        if not items:
            out.append("_None. ✅_")
            return "\n".join(out)
        out.extend(f"- {i}" for i in items)
        return "\n".join(out)

    class DocAuditTUI(App):
        CSS = "Screen { layers: overlay; } #body { padding: 1 2; }"
        BINDINGS = [
            ("q", "quit", "Quit"),
            ("1", "view('summary')", "Summary"),
            ("2", "view('docs')", "Docstrings"),
            ("3", "view('readme')", "README"),
            ("4", "view('env')", "Env"),
            ("5", "view('config')", "Config"),
            ("s", "save", "Save JSON"),
        ]

        def __init__(self, res: Dict[str, object]):
            super().__init__()
            self._res = res
            self._view = "summary"
            self.body = Static(id="body")

        def compose(self) -> ComposeResult:
            yield Header(show_clock=False)
            yield Footer()
            yield VerticalScroll(self.body)

        def on_mount(self) -> None:
            self._render()

        def action_view(self, which: str) -> None:
            self._view = which
            self._render()

        def _render(self) -> None:
            if self._view == "summary":
                md = md_summary(self._res)
            elif self._view == "docs":
                rows = self._res.get("missing_docs", [])
                items = [
                    f"`{p}:{ln}` **{k}** `{n}`"
                    for k, p, ln, n in sorted(rows, key=lambda x: (str(x[1]), x[2]))
                ]
                md = md_section("Missing docstrings", items)
            elif self._view == "readme":
                names = self._res.get("readme_missing", [])
                items = [f"`{n}` (not found in code)" for n in names]
                md = md_section("README references missing symbols", items)
            elif self._view == "env":
                used_not = self._res.get("env_used_not_declared", [])
                decl_not = self._res.get("env_declared_not_used", [])
                lines = ["# Environment variable audit"]
                if not used_not and not decl_not:
                    lines.append("_Environment variables look consistent. ✅_")
                if used_not:
                    lines.append(
                        f"- Used but not declared ({len(used_not)}): "
                        + ", ".join(used_not)
                    )
                if decl_not:
                    lines.append(
                        f"- Declared but not used ({len(decl_not)}): "
                        + ", ".join(decl_not)
                    )
                md = "\n".join(lines)
            else:  # config
                cu = self._res.get("config_unused", [])
                if self._res.get("config_keys_count") and cu:
                    lines = [f"# Config keys not referenced in code ({len(cu)})"]
                    lines.extend(f"- `{k}`" for k in cu[:100])
                    if len(cu) > 100:
                        lines.append(f"... and {len(cu)-100} more")
                    md = "\n".join(lines)
                elif self._res.get("config_keys_count"):
                    md = "_Config keys appear to be referenced. ✅_"
                else:
                    md = "_No JSON/YAML config keys detected._"
            from rich.markdown import Markdown  # local import for robustness
            self.body.update(Markdown(md))

        def action_save(self) -> None:
            import time
            p = Path(f"docaudit_report_{int(time.time())}.json")
            p.write_text(json.dumps(self._res, default=str, indent=2), encoding="utf-8")
            self.bell()

    return DocAuditTUI(result).run()


# ---------------------------
# CLI
# ---------------------------
def main() -> int:
    ap = argparse.ArgumentParser(
        description="DocAudit: audit docs & config drift in Python projects."
    )
    ap.add_argument(
        "--tui", action="store_true", help="Launch Textual TUI (requires textual)"
    )
    ap.add_argument(
        "path", nargs="?", default=".", help="project root (default: current dir)"
    )
    ap.add_argument(
        "--fail-on",
        nargs="*",
        default=[],
        choices=["docs", "readme", "env", "config"],
        help="exit non-zero if these issue groups are present",
    )
    args = ap.parse_args()

    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Path not found: {root}")
        return 2

    result = scan_project(root)
    code = print_report(result, args.fail_on)

    if args.tui:
        # run_tui returns an int; ensure CLI exit code reflects problems too
        tui_code = run_tui(result)
        return tui_code or code

    return code


if __name__ == "__main__":
    raise SystemExit(main())
