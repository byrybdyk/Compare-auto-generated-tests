FROM node:24-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS frontend
WORKDIR /src
COPY ui/package*.json ./
RUN npm ci
COPY ui/ .
RUN npm run build

FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 AS python
RUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.3
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /src

FROM docker:29.0.3-cli@sha256:200642d6d6e6dbdc0f240d34f0636db56bbb1cc28a39195570f13eaf1c80134c AS docker

FROM python AS runner
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY runner/ ./runner/
COPY app/fixture.py app/check_artifact.py app/protocol_v2.py app/argument_wire.py ./app/
COPY app/admission_fixtures.py ./app/
COPY app/observation_integrity.py ./app/
COPY app/technical_execution.py ./app/
CMD ["uvicorn", "runner.service:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python AS web
COPY --from=frontend /src/dist /ui
COPY app/ ./app/
COPY runner/evaluator_v2.py /src/runner/evaluator_v2.py
COPY Dockerfile compose.yaml docs/experiment-decisions.md runner/service.py /reproducibility/
COPY runner/evaluator_v2.py runner/check_trace.py app/argument_wire.py /reproducibility/
COPY runner/deadline.py runner/observation_journal.py /reproducibility/
COPY pilots/youtube-dl-1/Dockerfile /reproducibility/pilot-Dockerfile
COPY checks/ollama-container/serve.sh /reproducibility/serve.sh
COPY pilots/youtube-dl-1/buggy-context.txt pilots/youtube-dl-1/full.txt pilots/youtube-dl-1/short.txt /pilot/
COPY checks/typed-admission/measurements.py /synthetic/measurements.py
COPY checks/generation-4-admission/ /admission/
CMD ["uvicorn", "app.web:app", "--host", "0.0.0.0", "--port", "8000"]
