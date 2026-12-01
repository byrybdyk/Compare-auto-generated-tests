FROM python:3.7.17-slim-bullseye@sha256:603879aeff06df23f0d392a19f7ce02aa85e14e6b4d25fd9647b116e0cb93467 AS runtime
RUN pip install --no-cache-dir hypothesis==6.79.4 attrs==23.2.0 sortedcontainers==2.4.0 exceptiongroup==1.2.2 typing-extensions==4.7.1
COPY pricing.py timeline.py routing.py inventory.py /usr/local/lib/python3.7/site-packages/

FROM runtime AS buggy
USER 65534:65534

FROM runtime AS fixed
COPY prepare_fixed.py /tmp/prepare_fixed.py
RUN python /tmp/prepare_fixed.py
USER 65534:65534
