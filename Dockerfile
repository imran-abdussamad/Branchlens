FROM node:22-bookworm-slim
RUN node --permission -e "const [major, minor] = process.versions.node.split('.').map(Number); if (major !== 22 || minor < 13) process.exit(1)"
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv git openssh-client openssl ca-certificates && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/branchlens-venv
ENV PATH="/opt/branchlens-venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 IMPACT_DATA=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.cjs index.html ./
RUN test -z "$(find /app -maxdepth 1 -name 'test_*.py' -print -quit)"
COPY vendor/ ./vendor/
COPY trusted-snapshots/ ./trusted-snapshots/
RUN npm ci --prefix vendor --ignore-scripts --no-audit --no-fund
RUN mkdir /data && chown node:node /data && chmod 0700 /data
USER node
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/readyz',timeout=3).close()"
CMD ["python", "render_server.py"]
