FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN groupadd -g 10001 app && useradd -m -u 10001 -g 10001 app
COPY . .
RUN python -m pip install --upgrade pip && python -m pip install ".[service,ml]"
USER 10001:10001
EXPOSE 8010
CMD ["uvicorn","seo_fixer_service.ml_service:app","--host","0.0.0.0","--port","8010"]
