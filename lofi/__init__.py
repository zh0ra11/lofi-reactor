"""Lofi Reactor - generative lo-fi music engine."""

from __future__ import annotations

import os

# The synth uses NumPy FFTs and elementwise arithmetic only - it never calls
# BLAS.  OpenBLAS still reserves a worker pool per logical core on import,
# which costs roughly 500 MB of commit space on a 24-thread machine.  Pin the
# pool to one thread *before* NumPy is imported anywhere in the package.
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

__version__ = "1.4.0"
