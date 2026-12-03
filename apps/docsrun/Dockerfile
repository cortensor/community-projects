FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir openminion==0.1.25
# The docs under test: OpenMinion tag v0.1.25 (commit 19ec40cd). tests/ is left out to keep the image small;
# no runnable docs example refers to it.
ADD https://github.com/openminion/openminion/archive/19ec40cdaf11871d01e99fa677cbf27225f16a37.tar.gz /tmp/om.tar.gz
RUN mkdir -p /app/corpus && tar -xzf /tmp/om.tar.gz -C /app/corpus --strip-components=1 && rm -rf /app/corpus/tests /tmp/om.tar.gz
WORKDIR /app
COPY docsrun /app/docsrun
COPY web /app/web
ENV DOCSRUN_CORPUS=/app/corpus DOCSRUN_VENV_BIN=/opt/venv/bin DOCSRUN_WEB=/app/web \
    DOCSRUN_MODEL_BASE_URL=https://hk-llm-relay.fly.dev/v1 DOCSRUN_MODEL=gpt-6-luna \
    DOCSRUN_MODEL_LABEL="hk-llm-relay gpt-6-luna" PORT=8080
EXPOSE 8080
CMD ["/opt/venv/bin/python", "-m", "docsrun.web"]
