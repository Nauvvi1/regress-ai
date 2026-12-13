FROM python:3.11-slim
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY regressai ./regressai
# Docker deployment requires explicitly publishing host loopback only.
ENV REGRESSAI_DB=/app/data/runs.sqlite3
EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn regressai.demo:app --host 127.0.0.1 --port 8001 & exec python -m uvicorn regressai.web:app --host 0.0.0.0 --port 8000"]
