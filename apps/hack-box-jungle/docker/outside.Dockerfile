# The tools that look at a running app. These passed our test: see docs/tools-tried.md for the rest.
FROM python:3.12-slim
RUN pip install --no-cache-dir wapiti3==3.3.7
COPY get_feroxbuster.py /tmp/get.py
RUN python /tmp/get.py && chmod 755 /usr/local/bin/feroxbuster && rm /tmp/get.py
COPY words.txt /opt/words.txt
ENV HOME=/tmp
USER 65534:65534
