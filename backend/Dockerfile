# Build dependencies in a separate stage so they are not shipped in runtime.
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --require-hashes --prefix=/install -r requirements.txt

# Minimal runtime image with an unprivileged application user.
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.source="https://github.com/Mahad-afk/OfferShield" \
    org.opencontainers.image.description="Job-offer verification signals with visible evidence and explicit limits"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/usr/local/bin:$PATH"

RUN groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
COPY --from=builder /install /usr/local
COPY offershield ./offershield

USER app:app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "offershield.main:app", "--host", "0.0.0.0", "--port", "8000"]
