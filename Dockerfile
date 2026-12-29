FROM python:3.12-slim
WORKDIR /app
COPY monitor.py html_monitor.py /app/
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
ENTRYPOINT ["python", "/app/monitor.py", "--config", "/data/config.json", "--state", "/data/state.json"]
