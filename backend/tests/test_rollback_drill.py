"""Regression checks for the rollback drill's fail-closed image identity."""
import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest

SPEC = importlib.util.spec_from_file_location(
    "rollback_drill", Path(__file__).resolve().parents[2] / "scripts" / "rollback_drill.py"
)
assert SPEC is not None and SPEC.loader is not None
DRILL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DRILL)


def test_running_image_identity():
    run = Mock(return_value="sha256:expected\n")
    compose = Mock(return_value="container\n")
    assert DRILL.assert_service_image(run, compose, "api", "sha256:expected") == "container"
    run.assert_called_once_with("docker", "inspect", "--format", "{{.Image}}", "container")


def test_reject_stale_image_even_if_container_exists():
    with pytest.raises(AssertionError, match="image mismatch"):
        DRILL.assert_service_image(Mock(return_value="sha256:stale"), Mock(return_value="container"),
                                   "api", "sha256:expected")


def test_missing_service_fails_before_inspect():
    run = Mock()
    with pytest.raises(AssertionError, match="no running container"):
        DRILL.assert_service_image(run, Mock(return_value=""), "api", "sha256:expected")
    run.assert_not_called()


@pytest.mark.parametrize("revision", ["main", "--help", "a" * 39, "g" * 40])
def test_reject_unpinned_revision(revision):
    run = Mock()
    with pytest.raises(ValueError, match="full lowercase Git SHA"):
        DRILL.build_previous_image(run, revision, "test:local")
    run.assert_not_called()
