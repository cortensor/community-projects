# Where a stranger's project is installed and started. It holds nothing of ours but the probe.
FROM python:3.12-slim
COPY probe.py /opt/probe.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
