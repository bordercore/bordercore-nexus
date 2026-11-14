# Ubuntu userspace rehearsal, not a production application image.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    emacs-nox bubblewrap util-linux python3-venv ca-certificates nginx \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/probe-venv \
    && /opt/probe-venv/bin/pip install --no-cache-dir \
       Django==5.2.17 nh3==0.3.3 Markdown==3.8.1 beautifulsoup4==4.14.3
WORKDIR /opt/bordercore-probe
COPY document_rendering.py org-export.el runtime_probe.py ./
RUN mkdir renderers && mv org-export.el renderers/
USER www-data
ENTRYPOINT ["/opt/probe-venv/bin/python", "/opt/bordercore-probe/runtime_probe.py"]
