FROM ubuntu:24.04
RUN apt-get update && apt-get install -y curl git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 runner
USER runner
WORKDIR /home/runner
RUN curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --default-toolchain none
ENV PATH="/home/runner/.elan/bin:${PATH}"
COPY --chown=runner lean-toolchain lakefile.* lake-manifest.json ./
RUN lake exe cache get || true