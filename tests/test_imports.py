"""Every module can be the first one imported. An import cycle only shows in a fresh interpreter."""

from __future__ import annotations

import pkgutil
import subprocess
import sys

import aethens

# Importing one module per interpreter would take minutes; forgetting every aethens module between
# imports gives each of them the same start.
_FIRST_IMPORTS = """
import importlib, sys
failed = []
for name in sys.argv[1:]:
    for loaded in [m for m in sys.modules if m == "aethens" or m.startswith("aethens.")]:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as exc:
        failed.append(f"{name}: {type(exc).__name__}: {exc}")
print("\\n".join(failed))
raise SystemExit(bool(failed))
"""


def test_every_module_can_be_imported_first() -> None:
    names = [
        m.name
        for m in pkgutil.walk_packages(aethens.__path__, "aethens.")
        if not m.name.endswith("__main__")
    ]
    assert "aethens.audit" in names and "aethens.harbor.loader" in names
    ran = subprocess.run(
        [sys.executable, "-c", _FIRST_IMPORTS, *names], capture_output=True, text=True, timeout=120
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
