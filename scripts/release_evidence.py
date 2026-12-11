"""Check consistency of saved GitHub Actions evidence for a published image."""

import argparse
import json
import re
from pathlib import Path

REPOSITORY = "Mahad-afk/OfferShield"
GATES = {"test-and-lint", "frontend-smoke", "container-smoke", "compose-smoke", "publish-image"}


def build_evidence(revision, run, jobs, publish_log):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("expected a full lowercase Git SHA")
    expected = {
        "head_sha": revision,
        "head_branch": "main",
        "event": "push",
        "path": ".github/workflows/tests.yml",
        "status": "completed",
        "conclusion": "success",
    }
    if any(run.get(key) != value for key, value in expected.items()):
        raise ValueError("run is not a successful main build of the expected revision")
    if run.get("repository", {}).get("full_name") != REPOSITORY:
        raise ValueError("unexpected repository")
    run_id, attempt = run.get("id"), run.get("run_attempt")
    if not all(type(value) is int and value > 0 for value in (run_id, attempt)):
        raise ValueError("missing run identity")
    if jobs.get("total_count") != len(jobs.get("jobs", [])):
        raise ValueError("incomplete job list")
    gates = {}
    for job in jobs["jobs"]:
        name = job.get("name")
        if name not in GATES:
            continue
        if name in gates:
            raise ValueError(f"duplicate gate: {name}")
        if (job.get("run_id"), job.get("run_attempt"), job.get("head_sha")) != (
            run_id, attempt, revision
        ):
            raise ValueError(f"gate identity mismatch: {name}")
        if job.get("status") != "completed" or job.get("conclusion") != "success":
            raise ValueError(f"gate did not pass: {name}")
        job_id = job.get("id")
        if type(job_id) is not int or job_id <= 0 or job_id in gates.values():
            raise ValueError(f"invalid job ID: {name}")
        gates[name] = job_id
    if gates.keys() != GATES:
        raise ValueError("missing required gates")
    digests = set(re.findall(
        rf"(?:^|\s){revision}: digest: (sha256:[0-9a-f]{{64}}) size: [0-9]+(?=\s|$)",
        publish_log,
    ))
    if len(digests) != 1:
        raise ValueError("missing or conflicting publication digest")
    digest = digests.pop()
    return {
        "source_sha": revision,
        "run_id": run_id,
        "run_attempt": attempt,
        "jobs": gates,
        "image_tag": f"ghcr.io/{REPOSITORY.lower()}:{revision}",
        "image_digest": f"ghcr.io/{REPOSITORY.lower()}@{digest}",
        "scope": "saved CI evidence only; not signature, pull, deployment or provider validation",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("run", type=Path)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("publish_log", type=Path)
    args = parser.parse_args()
    try:
        result = build_evidence(
            args.revision,
            json.loads(args.run.read_text(encoding="utf-8")),
            json.loads(args.jobs.read_text(encoding="utf-8")),
            args.publish_log.read_text(encoding="utf-8"),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
