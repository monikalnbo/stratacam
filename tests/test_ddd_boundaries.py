"""DDD boundary check: domains talk only through public contracts.

Rule: a module inside stratacam/<domain>/ may import
- its own domain's modules,
- stratacam.shared (shared kernel),
- another domain's package root only (``from ..camera import ...``),
  never another domain's internal module
  (``from ..camera.moves import ...`` is forbidden).
The top-level stratacam/__init__.py facade and legacy_v6 are exempt.
"""
import ast
from pathlib import Path

DOMAINS = {"asset", "camera", "typography", "audio", "render",
           "geometry", "shared"}
PACKAGE = Path(__file__).parent.parent / "stratacam"


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level >= 1:
            yield node.level, node.module or ""
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("stratacam."):
                    yield 0, alias.name[len("stratacam."):]


def test_domain_boundaries():
    violations = []
    for domain in DOMAINS:
        for path in sorted((PACKAGE / domain).glob("*.py")):
            for level, module in _imports(path):
                parts = module.split(".") if module else []
                if level == 1:
                    continue  # same domain: from .moves import ...
                if level == 0:
                    target = parts[0] if parts else ""
                    if target != domain and len(parts) > 1:
                        violations.append(
                            f"{path.name}: absolute import of "
                            f"{module} crosses domain internals")
                    continue
                # level >= 2: from ..other import ... / from ..other.x
                if not parts:
                    continue
                target = parts[0]
                if target == domain:
                    continue
                if target not in DOMAINS:
                    violations.append(
                        f"{domain}/{path.name}: imports non-domain "
                        f"{module!r}")
                elif len(parts) > 1:
                    violations.append(
                        f"{domain}/{path.name}: imports {module!r} -- "
                        f"use the {target} public contract "
                        f"(from ..{target} import ...) instead")
    assert violations == [], "\n".join(violations)


def test_each_domain_has_contract():
    for domain in DOMAINS - {"shared"}:
        assert (PACKAGE / domain / "contracts.py").exists(), domain
        assert (PACKAGE / domain / "__init__.py").exists(), domain
