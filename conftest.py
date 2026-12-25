"""Test configuration for the Cyberspace client repository.

The client runtime modules live in ``src/`` and the tests live in ``tests/``.
This file puts both directories on ``sys.path`` so the flat module names
(``import sprawl_light_client_runtime``) keep working when pytest runs from
the repository root.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for directory in (ROOT / "src", ROOT / "tests"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
