FROM python:3.7.17-slim-bullseye@sha256:603879aeff06df23f0d392a19f7ce02aa85e14e6b4d25fd9647b116e0cb93467 AS runtime
RUN pip install --no-cache-dir hypothesis==6.79.4 attrs==23.2.0 sortedcontainers==2.4.0 exceptiongroup==1.2.2 typing-extensions==4.7.1
USER 65534:65534

FROM runtime AS buggy
COPY buggy.py /usr/local/lib/python3.7/site-packages/synthetic_fixture.py

FROM runtime AS fixed
COPY fixed.py /usr/local/lib/python3.7/site-packages/synthetic_fixture.py
