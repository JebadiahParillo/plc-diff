# CI image: ships the PyInstaller binary only, not the Python source (ADR 0001).
# Build on the same Debian release as the final stage, so glibc matches.
FROM python:3.12-slim-bookworm AS build
# PyInstaller needs objdump on Linux.
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install --no-cache-dir . pyinstaller==6.22.3 \
 && pyinstaller --onefile --name plc-diff --collect-submodules plcmodel \
      --collect-submodules plcdiff src/plcdiff/__main__.py

FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
COPY --from=build /src/dist/plc-diff /usr/local/bin/plc-diff
ENTRYPOINT ["plc-diff"]
