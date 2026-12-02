FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN pip install --no-cache-dir waitress==3.0.2 \
    && mkdir -p /var/lib/friendflix \
    && chown 10001:10001 /var/lib/friendflix \
    && chmod 700 /var/lib/friendflix
COPY server.py hosting.py index.html app.js style.css ./
USER 10001:10001
CMD ["python", "hosting.py"]
