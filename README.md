# OfferShield

[![Backend checks](https://github.com/Mahad-afk/OfferShield/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Mahad-afk/OfferShield/actions/workflows/tests.yml?query=branch%3Amain)

OfferShield is a FastAPI service for people screening job and internship listings. It highlights wording worth checking and returns the matching text and an explanation. The current scanner uses deterministic rules for fee requests, messaging apps, free recruiter email domains, and differences between recruiter and company domains. A flag alone cannot establish fraud.

## Try it

From the repository root, build and start the API with Docker.

```sh
docker build -t offershield:local ./backend
docker run --rm -p 127.0.0.1:8000:8000 offershield:local
```

Open [interactive API docs](http://127.0.0.1:8000/docs) or run this request in another terminal.

```sh
curl -s http://127.0.0.1:8000/api/v1/analyze \
  -H 'Content-Type: application/json' \
  -d '{"listing_text":"A registration fee is required to apply."}'
```

```json
{
  "flags": [
    {
      "code": "upfront_payment",
      "severity": "high",
      "evidence": "registration fee",
      "explanation": "The listing appears to ask the applicant to pay money."
    }
  ],
  "flag_count": 1,
  "disclaimer": "These signals are not proof of fraud. Verify the employer and opportunity independently before sharing information or money."
}
```

Try changing the listing to **We never charge a registration fee.** The response contains an empty flag list. Add **A training fee is required.** as a second sentence and the scanner returns the training fee as evidence. The rules cover specific wording and can still miss context.

## Development

Use Python 3.11 or later in a virtual environment. From the repository root, run the backend tests and lint checks.

```sh
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check offershield tests ../scripts
```

GitHub Actions also builds the container and exercises its non-root runtime, health, analysis and metrics endpoints. See the [workflow](.github/workflows/tests.yml), [operations guide](docs/OPERATIONS.md), and [deployment notes](docs/DEPLOYMENT.md).
