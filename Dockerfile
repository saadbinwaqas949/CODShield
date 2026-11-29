# CODShield: web server + event worker in one process (run.py).
# Settings come from the environment (see .env.example); no secrets in the image.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

# Listens on $PORT (Render sets 10000), 8000 when unset.
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.getenv('PORT', '8000'), timeout=4).status == 200 else 1)"
CMD ["sh", "-c", "python migrate.py && python run.py --host 0.0.0.0 --port ${PORT:-8000}"]
