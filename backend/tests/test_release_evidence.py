"""Release evidence checks use synthetic metadata, not GitHub credentials."""

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "release_evidence", Path(__file__).resolve().parents[2] / "scripts" / "release_evidence.py"
)
assert SPEC is not None and SPEC.loader is not None
EVIDENCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EVIDENCE)
SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64


@pytest.fixture
def inputs():
    run = {"id": 12, "run_attempt": 2, "head_sha": SHA, "head_branch": "main", "event": "push",
           "path": ".github/workflows/tests.yml", "status": "completed", "conclusion": "success",
           "repository": {"full_name": "Mahad-afk/OfferShield"}}
    jobs = [{"id": index, "run_id": 12, "run_attempt": 2, "head_sha": SHA, "name": name,
             "status": "completed", "conclusion": "success"}
            for index, name in enumerate(sorted(EVIDENCE.GATES), 1)]
    return run, {"total_count": len(jobs), "jobs": jobs}, f"{SHA}: digest: {DIGEST} size: 856\n"


def test_valid_evidence(inputs):
    result = EVIDENCE.build_evidence(SHA, *inputs)
    assert result["image_digest"] == f"ghcr.io/mahad-afk/offershield@{DIGEST}"
    assert result["image_tag"].endswith(SHA)
    assert result["run_attempt"] == 2


@pytest.mark.parametrize("field,value", [
    ("head_sha", "c" * 40), ("head_branch", "feature"), ("event", "pull_request"),
    ("conclusion", "failure"), ("status", "in_progress"),
    ("path", ".github/workflows/other.yml"), ("repository", {"full_name": "other/repo"}),
])
def test_reject_wrong_run(inputs, field, value):
    run, jobs, log = inputs
    run[field] = value
    with pytest.raises(ValueError):
        EVIDENCE.build_evidence(SHA, run, jobs, log)


@pytest.mark.parametrize("field,value", [
    ("run_id", 99), ("run_attempt", 1), ("head_sha", "c" * 40),
    ("conclusion", "skipped"), ("status", "in_progress"),
])
def test_reject_wrong_job(inputs, field, value):
    run, jobs, log = inputs
    jobs["jobs"][0][field] = value
    with pytest.raises(ValueError):
        EVIDENCE.build_evidence(SHA, run, jobs, log)


@pytest.mark.parametrize("mode", ["missing", "duplicate", "truncated"])
def test_reject_incomplete_jobs(inputs, mode):
    run, jobs, log = inputs
    if mode == "duplicate":
        jobs["jobs"].append(jobs["jobs"][0])
    else:
        jobs["jobs"].pop()
    if mode != "truncated":
        jobs["total_count"] = len(jobs["jobs"])
    with pytest.raises(ValueError):
        EVIDENCE.build_evidence(SHA, run, jobs, log)


@pytest.mark.parametrize("mode", ["missing", "wrong_sha", "conflicting"])
def test_reject_digest(inputs, mode):
    run, jobs, log = inputs
    if mode == "missing":
        log = "successful push"
    elif mode == "wrong_sha":
        log = log.replace(SHA, "c" * 40)
    else:
        log += f"{SHA}: digest: sha256:{'c' * 64} size: 856\n"
    with pytest.raises(ValueError, match="publication digest"):
        EVIDENCE.build_evidence(SHA, run, jobs, log)
