FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DAYBREAK_DATA=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 daybreak && mkdir /data && chown daybreak /data
COPY --chown=daybreak:daybreak daybreak ./daybreak
USER daybreak
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health')"
CMD ["uvicorn", "daybreak.app:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log"]
