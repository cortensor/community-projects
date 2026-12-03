FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt ./
COPY agent ./agent
COPY ui ./ui
COPY runs ./runs
COPY tests ./tests
COPY README.md BUILDING_BLOCKS_TESTED.md WHAT_WE_LEARNED.md ./

ENV PYTHONUNBUFFERED=1
ENV PORT=3199
ENV VERIFIER_MODE=auto

EXPOSE 3199

CMD ["python3", "-m", "ui.server", "--host", "0.0.0.0", "--port", "3199"]
