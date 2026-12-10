import os
import tempfile

import onnxruntime  # noqa: F401 (before pandas/pyarrow: the other order crashes on Windows)
import pytest

# Isolate the database, keys and evidence from the real runtime folder, and keep tests
# fast: no model loading.
os.environ.setdefault("COUNTERSIGN_RUNTIME", tempfile.mkdtemp(prefix="cs-test-"))
os.environ.setdefault("COUNTERSIGN_S1", "dummy")
os.environ.setdefault("COUNTERSIGN_S2", "0")
os.environ.setdefault("COUNTERSIGN_STAFF_PIN", "4321")
os.environ.setdefault("COUNTERSIGN_EVAL", "1")
os.environ.setdefault("COUNTERSIGN_ASR", "off")
os.environ.setdefault("COUNTERSIGN_JUDGE", "off")  # no judge worker calls; tests give the listen session a fake judge


@pytest.fixture(autouse=True)
def _hand_set_fusion(monkeypatch):
    """Tests check the hand-set fusion, not whatever ml/eval/fit_fusion.py last wrote to models/fusion.json."""
    from engine import fusion

    monkeypatch.setattr(fusion, "weights", fusion.FusionWeights())


@pytest.fixture(autouse=True)
def _no_pin_lockout():
    """Wrong-PIN tests must not lock the PIN for the tests after them."""
    from engine import auth

    auth.reset_pin_lockout()
    yield
    auth.reset_pin_lockout()
