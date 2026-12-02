# SwiftDrop AI Delivery Assistant (SRS 11), image swiftdrop/ai-assistant:1.0.0
# Build: docker build -t swiftdrop/ai-assistant:1.0.0 backend/ai-assistant
# No API key is ever baked into the image: ANTHROPIC_API_KEY comes from the
# environment at run time (compose reads it from .env).

# ── Stage 1: install the runtime dependencies into a virtualenv ─────────────
FROM python:3.12-slim AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt /tmp/requirements.txt
RUN pip install --require-virtualenv -r /tmp/requirements.txt

# ── Stage 2: slim runtime, non-root ─────────────────────────────────────────
FROM python:3.12-slim

ENV TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system --gid 10001 assistant \
 && useradd --system --uid 10001 --gid assistant --home-dir /app --shell /usr/sbin/nologin assistant

WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --chown=assistant:assistant app ./app

USER assistant
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=6 \
  CMD ["python", "-c", "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
