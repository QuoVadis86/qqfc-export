"""Forward legacy flat imports and python -m commands to their new locations."""

import importlib
import runpy
import sys


def redirect(name, target):
    if name == "__main__":
        runpy.run_module(target, run_name="__main__", alter_sys=True)
    else:
        # Old and new callers must share classes, caches and patched attributes.
        sys.modules[name] = importlib.import_module(target)
