FROM python:3.14.4-slim-trixie@sha256:2ca02f32b4d9d893863367ce07ec1972819f476dd38d8612f2a9cb6a41cbb727 AS base
ENV PYTHONDONTWRITEBYTECODE=1
RUN mkdir -p /in /out /opt/golf
COPY src/rules.py /opt/golf/

FROM base AS checker
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY src/check.py /opt/golf/

FROM base AS runner
COPY src/run_case.py /opt/golf/
