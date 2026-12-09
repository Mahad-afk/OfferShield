"""Build a historical image and verify the running image, not just its tag."""
import re
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory


def build_previous_image(run, revision, image):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Rollback reference must be a full lowercase Git SHA")
    run("git", "merge-base", "--is-ancestor", revision, "HEAD")
    with TemporaryDirectory(prefix="offershield-rollback-") as directory:
        archive = Path(directory) / "source.tar"
        run("git", "archive", "--format=tar", f"--output={archive}", revision, "backend")
        with tarfile.open(archive) as source:
            source.extractall(directory, filter="data")
        run(
            "docker", "build", "--label", f"org.opencontainers.image.revision={revision}",
            "-t", image, str(Path(directory) / "backend"), timeout=480,
        )


def assert_service_image(run, compose, service, expected):
    container = compose("ps", "-q", service).strip()
    if not container:
        raise AssertionError(f"{service} has no running container")
    actual = run("docker", "inspect", "--format", "{{.Image}}", container).strip()
    if actual != expected:
        raise AssertionError(f"{service} image mismatch: expected {expected}, got {actual}")
    return container
