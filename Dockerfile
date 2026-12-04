# Reproducible environment for labreport-vlm-bench.
#
#   docker build -t labbench .
#   docker run --rm labbench                                    # tests + a small validated set
#   docker run --rm --env-file .env -v "$PWD/data:/app/data" labbench \
#       uv run python -m labbench.eval.run --tasks data/tasks/demo/public --run-id demo
#
# Fonts matter: the report renders in DejaVu Sans, and handwritten corrections fall back
# to Liberation Serif (the template's "Comic Neue" is deliberately not installed, to match
# the machine the published sets were rendered on). Other fonts change the page layout.
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng fonts-dejavu-core fonts-liberation libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# Dependencies first (cached layer), then the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project
RUN uv run playwright install --with-deps chromium

COPY . .
RUN uv sync --frozen

CMD ["bash", "scripts/reproduce.sh"]
