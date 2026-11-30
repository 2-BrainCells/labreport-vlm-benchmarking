"""Acceptance tests for HUMAN-OWNED modules.

Each test is skipped while the function under test still raises NotImplementedError,
so `pytest` stays green until you start implementing. Add your own cases freely.
"""

from __future__ import annotations

import pytest


def call(fn, *args, **kwargs):
    """Call fn; skip the test if it isn't implemented yet."""
    try:
        return fn(*args, **kwargs)
    except NotImplementedError:
        pytest.skip(f"{fn.__module__}.{fn.__name__} not implemented yet")
