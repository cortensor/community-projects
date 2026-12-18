# Andal gateway in a container. The gateway refuses non-loopback listening without a key,
# so a key is required here:  docker run -p 8787:8787 -e ANDAL_GATEWAY_KEY=... -e CORTENSOR_API_KEY=... andal
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home andal
USER andal
EXPOSE 8787
ENTRYPOINT ["andal"]
CMD ["gateway", "--listen", "0.0.0.0:8787"]
