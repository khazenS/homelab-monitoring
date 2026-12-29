FROM python:3.13-alpine
WORKDIR /srv
COPY collector/collector.py .
USER nobody
CMD ["python", "-u", "collector.py"]
