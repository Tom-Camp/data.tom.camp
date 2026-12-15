# .python-version must name this image's exact Python version, so CI tests on the same one.
# When a digest update changes the Python patch version, update .python-version in the same PR.
FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim@sha256:7e6ab7c586d3c3f04c87402afbd6ff91173fc7b127f4ee76e89c57e95a7cfca6

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
# Fail the build if .python-version doesn't match the base image, instead of downloading another Python
ENV UV_PYTHON_DOWNLOADS=0

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

COPY . .

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

RUN chmod +x entrypoint.sh

RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 5050

ENTRYPOINT ["./entrypoint.sh"]
CMD ["uv", "run", "--frozen", "--no-dev", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5050"]
