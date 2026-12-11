# The reviewer: trusted code that holds the secrets. It never runs the
# change's code itself; it starts sandbox containers through the Docker socket.
FROM docker:27-cli AS docker-cli

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
ENTRYPOINT ["python", "-u", "main.py"]
