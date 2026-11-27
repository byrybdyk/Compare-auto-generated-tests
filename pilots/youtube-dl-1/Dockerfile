# syntax=docker/dockerfile:1
FROM python:3.7.17-slim-bullseye@sha256:603879aeff06df23f0d392a19f7ce02aa85e14e6b4d25fd9647b116e0cb93467 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/source
USER 65534:65534

FROM runtime AS regression-fixed
ADD --unpack=true --checksum=sha256:eb9a360a7924b969a3a73cc113a2664555957fc0f097dd6c2feceba078b5fc36 https://codeload.github.com/ytdl-org/youtube-dl/tar.gz/1cc47c667419e0eadc0a6989256ab7b276852adf /opt/source/
WORKDIR /opt/source/youtube-dl-1cc47c667419e0eadc0a6989256ab7b276852adf
CMD ["python", "-m", "unittest", "-q", "test.test_utils.TestUtil.test_match_str"]

FROM runtime AS regression-buggy
ADD --unpack=true --checksum=sha256:26790fd4f0ee95bb4b8cb266e296dbae35dbede4d7c224ea829623b0dddcff66 https://codeload.github.com/ytdl-org/youtube-dl/tar.gz/99036a1298089068dcf80c0985bfcc3f8c24f281 /opt/source/
WORKDIR /opt/source/youtube-dl-99036a1298089068dcf80c0985bfcc3f8c24f281
COPY --from=regression-fixed /opt/source/youtube-dl-1cc47c667419e0eadc0a6989256ab7b276852adf/test/test_utils.py /opt/source/youtube-dl-99036a1298089068dcf80c0985bfcc3f8c24f281/test/test_utils.py
CMD ["python", "-m", "unittest", "-q", "test.test_utils.TestUtil.test_match_str"]

FROM runtime AS hypothesis
USER root
RUN pip install --no-cache-dir hypothesis==6.79.4 attrs==23.2.0 sortedcontainers==2.4.0 exceptiongroup==1.2.2 typing-extensions==4.7.1
USER 65534:65534

FROM hypothesis AS evaluation-buggy
COPY --from=regression-buggy /opt/source/youtube-dl-99036a1298089068dcf80c0985bfcc3f8c24f281/youtube_dl /usr/local/lib/python3.7/site-packages/youtube_dl

FROM hypothesis AS evaluation-fixed
COPY --from=regression-fixed /opt/source/youtube-dl-1cc47c667419e0eadc0a6989256ab7b276852adf/youtube_dl /usr/local/lib/python3.7/site-packages/youtube_dl
