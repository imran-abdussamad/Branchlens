# Both stages use Debian Bookworm to keep the Node binary ABI compatible.
FROM node:22-bookworm-slim AS node
FROM python:3.11-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY . .
RUN groupadd --system branchlens && useradd --system --gid branchlens --home-dir /app branchlens
USER branchlens
EXPOSE 10000
CMD ["python", "render_server.py"]
