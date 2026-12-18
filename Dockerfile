# Ảnh chính thức của Playwright đã có sẵn Chromium + thư viện hệ thống (phiên bản phải khớp playwright trong requirements.txt)
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV TIMTRO_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
ENV PORT=8000
EXPOSE 8000
# Render đặt biến PORT; chạy local/Docker Compose thì mặc định 8000
CMD ["sh", "-c", "uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=*"]
