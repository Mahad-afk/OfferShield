"""Exercise a built API image with Docker and Python's standard library."""

from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import sys
import time
import uuid


def docker(*args: str) -> str:
    result = subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=30
    )
    return result.stdout.strip()


def request(port: int, path: str, payload: dict | None = None) -> tuple[int, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        body = json.dumps(payload) if payload is not None else None
        connection.request(
            "POST" if payload is not None else "GET",
            path,
            body=body,
            headers={"Content-Type": "application/json"} if body else {},
        )
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def smoke(image: str) -> None:
    container_id = f"offershield-smoke-{uuid.uuid4().hex}"
    failed = True
    try:
        docker(
            "run", "--name", container_id,
            "--detach", "--pull=never", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
            "--publish", "127.0.0.1::8000", image,
        )
        address = docker("port", container_id, "8000/tcp")
        port = int(address.rsplit(":", 1)[1])

        deadline = time.monotonic() + 30
        while True:
            try:
                status, body = request(port, "/health")
            except (OSError, http.client.HTTPException):
                pass
            else:
                if status == 200:
                    if json.loads(body) != {"status": "ok"}:
                        raise RuntimeError("Unexpected /health response")
                    break
            if time.monotonic() >= deadline:
                raise RuntimeError("API did not become ready within 30 seconds")
            time.sleep(0.5)

        uid = int(docker("exec", container_id, "python", "-c", "import os; print(os.getuid())"))
        if uid == 0:
            raise RuntimeError("The container runs as root")

        status, body = request(port, "/")
        if status != 200 or b"OfferShield" not in body:
            raise RuntimeError("The frontend is missing from the runtime image")
        for asset in ("/static/app.js", "/static/app.css"):
            status, body = request(port, asset)
            if status != 200 or not body:
                raise RuntimeError(f"Frontend asset is unavailable: {asset}")

        status, body = request(port, "/api/v1/analyze", {
            "listing_text": "Send your CV and pay a registration fee before starting.",
            "recruiter_email": "recruiter@gmail.com",
        })
        if status != 200:
            raise RuntimeError(f"Analysis returned HTTP {status}")
        analysis = json.loads(body)
        flags = analysis["flags"]
        codes = {flag["code"] for flag in flags}
        if not {"upfront_payment", "free_email_domain"} <= codes:
            raise RuntimeError("Analysis did not return the expected rule flags")
        if analysis["flag_count"] != len(flags):
            raise RuntimeError("Analysis flag_count does not match the flags")

        status, body = request(port, "/metrics")
        if status != 200 or b"offershield_http_requests_total{" not in body:
            raise RuntimeError("Request metrics are missing")

        failed = False
    finally:
        if failed:
            try:
                subprocess.run(["docker", "logs", container_id], timeout=15, check=False)
            except (OSError, subprocess.SubprocessError):
                pass  # Preserve the original startup or check failure.
        try:
            docker("rm", "--force", container_id)
        except (OSError, subprocess.SubprocessError) as error:
            if not failed:
                raise
            print(f"Container cleanup could not finish: {error}", file=sys.stderr)

    print(f"Container smoke test passed: UID {uid}, health, analysis and metrics")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="An already built local Docker image")
    args = parser.parse_args()
    try:
        smoke(args.image)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Container smoke test failed: {error}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
