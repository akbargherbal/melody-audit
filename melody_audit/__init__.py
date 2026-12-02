"""melody_audit: measure structural shortcomings in ABC melodies.

The public entry points are :func:`melody_audit.analyze.analyze_file`,
:func:`melody_audit.compare.compare_files`, and the ``python -m melody_audit``
command line.
"""
from __future__ import annotations

__version__ = "2.0.0"

from .analyze import Analysis, analyze_file, analyze_melody  # noqa: E402
from .compare import Comparison, compare_files  # noqa: E402

__all__ = ["Analysis", "Comparison", "analyze_file", "analyze_melody",
           "compare_files", "__version__"]
