FROM python:3.12-slim-bookworm
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bash ca-certificates git openssh-client ripgrep build-essential gfortran r-base-core poppler-utils \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir harbor==0.23.0 \
    numpy scipy pandas matplotlib sympy pytest
ENV HOME=/tmp/agent-home MPLBACKEND=Agg
WORKDIR /workspace
RUN apt-get update && apt-get install -y --no-install-recommends libnss-wrapper \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s "$(find /usr/lib -name libnss_wrapper.so -print -quit)" /usr/local/lib/libnss_wrapper.so
COPY entrypoint.sh /usr/local/bin/paper-task-entrypoint
RUN pip install --no-cache-dir --only-binary=:all: PyMuPDF
ENTRYPOINT ["/bin/sh", "/usr/local/bin/paper-task-entrypoint"]
