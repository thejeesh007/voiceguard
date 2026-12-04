FROM python:3.11-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY voiceguard ./voiceguard
COPY policies ./policies
COPY frontend ./frontend

RUN pip install --no-cache-dir -e . && \
    apt-get update && apt-get install -y --no-install-recommends nodejs npm && \
    cd frontend && npm install && npm run build && cd .. && \
    apt-get purge -y nodejs npm && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* /root/.cache

EXPOSE 8000
CMD ["python", "-m", "voiceguard.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
