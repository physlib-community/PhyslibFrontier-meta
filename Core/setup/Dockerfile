FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY configure.py experimental-banner.js ./
ENTRYPOINT ["python", "-u", "configure.py"]
