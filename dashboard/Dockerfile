FROM python:3.13-alpine
WORKDIR /srv
COPY dashboard/app app
COPY dashboard/static static
USER nobody
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s \
  CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
CMD ["python", "-u", "-m", "app.main"]
