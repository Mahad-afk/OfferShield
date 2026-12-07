"""Observe public providers once; run under `timeout 15s` in non-gating CI."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

DOMAIN = "example.com"


async def observe():
    # Resolve the checked-out service without requiring an editable install.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    import httpx

    from offershield.verification import DomainVerifier, MemoryCache

    async with asyncio.timeout(6):
        async with httpx.AsyncClient(
            timeout=4, follow_redirects=False, trust_env=False,
        ) as client:
            return await DomainVerifier(client=client, cache=MemoryCache()).verify(DOMAIN)


def unavailable_checks(reason: str) -> dict:
    return {
        "rdap": {"status": "unavailable", "reason": reason, "source": None},
        "mx": {"status": "unavailable", "reason": reason, "null_mx": None},
    }


def main() -> int:
    started = time.monotonic()
    observation = {
        "mode": "non-gating live provider observation",
        "domain": DOMAIN,
        "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    exit_code = 0
    try:
        result = asyncio.run(observe())
    except TimeoutError:
        observation.update(outcome="observation_timeout", **unavailable_checks("observation_timeout"))
    except Exception as error:  # noqa: BLE001 - CLI boundary reports JSON and exits nonzero.
        observation.update(
            outcome="unexpected_error", error_type=type(error).__name__,
            **unavailable_checks("observation_error"),
        )
        exit_code = 1
    else:
        observation.update(
            outcome="observed", checked_at=result.checked_at,
            rdap={
                "status": result.rdap.status, "reason": result.rdap.reason,
                "source": result.rdap.source,
            },
            mx={
                "status": result.mx.status, "reason": result.mx.reason,
                "null_mx": result.mx.null_mx,
            },
        )
    observation["elapsed_seconds"] = round(time.monotonic() - started, 3)
    rendered = json.dumps(observation, indent=2, sort_keys=True)
    print(rendered)

    # This environment value is a local output path, never a lookup destination.
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with Path(summary_path).open("a", encoding="utf-8") as summary:
                summary.write(
                    "\n### Public provider observation\n\n"
                    "One live lookup of example.com. This is separate from the deterministic test gate; "
                    "unavailable providers are reported independently.\n\n"
                    "```json\n" + rendered + "\n```\n"
                )
        except OSError:
            print("Could not append the provider observation to the CI summary.", file=sys.stderr)
            return 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
