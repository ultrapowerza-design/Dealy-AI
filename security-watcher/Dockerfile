FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SECURITY_LOG_PATH=/var/log/ai-chat/chats.jsonl
WORKDIR /app
COPY watcher/security_watcher.py /app/security_watcher.py
RUN useradd --system --uid 10001 watcher
USER 10001
CMD ["python", "/app/security_watcher.py"]
