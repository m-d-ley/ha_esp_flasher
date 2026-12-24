ARG BUILD_FROM
FROM $BUILD_FROM

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY app /app
WORKDIR /app

CMD ["python3", "/app/server.py"]
