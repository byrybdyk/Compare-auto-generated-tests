FROM python:3.7.17-slim-bullseye@sha256:603879aeff06df23f0d392a19f7ce02aa85e14e6b4d25fd9647b116e0cb93467 AS runtime
WORKDIR /opt/source
COPY regression.py .
USER 65534:65534

FROM runtime AS regression-buggy
COPY buggy/scale.py .

FROM runtime AS regression-fixed
COPY fixed/scale.py .
