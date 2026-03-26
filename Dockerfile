FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# 升级 pip 避免旧版本问题
RUN pip install --no-cache-dir -U pip

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY kong_api_exporter /app/kong_api_exporter

EXPOSE 9800

CMD ["python", "-m", "kong_api_exporter.main"]
