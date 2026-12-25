from pathlib import Path

import pytest

from bidlens import scans
from bidlens.portals import MockPortals
from bidlens.synth.truth import GroundTruth
from bidlens.synth.world import build_world


@pytest.fixture(scope="session", autouse=True)
def remember_scans(tmp_path_factory):
    """Many tests read the same synthetic scans, and each page takes seconds."""
    scans.CACHE = tmp_path_factory.mktemp("ocr")
    yield
    scans.CACHE = None


@pytest.fixture(scope="session")
def world(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("bidlens") / "world"
    build_world(out)
    return out


@pytest.fixture(scope="session")
def truth(world) -> GroundTruth:
    return GroundTruth.load(world)


@pytest.fixture(scope="session")
def portals(world) -> MockPortals:
    return MockPortals.from_file(world / "portals.json")
