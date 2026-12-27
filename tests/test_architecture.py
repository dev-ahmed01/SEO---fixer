"""Enforce the layered dependency direction of the seo_fixer package.

A layer may import from itself and from the layers it is declared to depend on,
never from a layer above it. See docs/ARCHITECTURE.md. The flat-path shim modules at
the top level of the package are exempt (they exist only for backward compatibility).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parent.parent / "seo_fixer"

# layer -> layers it is allowed to import from (besides itself)
ALLOWED = {
    "foundation": set(),
    "crawl": {"foundation"},
    "analyze": {"foundation"},
    "detect": {"foundation", "analyze"},
    "reporting": {"foundation"},
    "research": {"foundation", "analyze", "crawl", "reporting"},
    "quality": {"foundation", "analyze", "detect"},
}

_IMPORT_RE = re.compile(r"from seo_fixer\.(\w+)[\s.]")


def _layer_modules():
    for layer in ALLOWED:
        for path in sorted((PKG / layer).glob("*.py")):
            if path.name != "__init__.py":
                yield layer, path


def test_every_declared_layer_exists():
    for layer in ALLOWED:
        assert (PKG / layer).is_dir(), f"missing layer package: {layer}"


@pytest.mark.parametrize("layer,path", list(_layer_modules()),
                         ids=lambda v: v.name if isinstance(v, Path) else v)
def test_module_respects_layer_boundaries(layer: str, path: Path):
    text = path.read_text(encoding="utf-8")
    for imported in set(_IMPORT_RE.findall(text)):
        if imported not in ALLOWED:
            continue  # not a layer (e.g. a top-level shim import); ignore
        allowed = imported == layer or imported in ALLOWED[layer]
        assert allowed, (
            f"{path.name} (layer '{layer}') imports from layer '{imported}', "
            f"which is not allowed. Permitted: {sorted({layer} | ALLOWED[layer])}"
        )
