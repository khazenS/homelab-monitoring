FROM python:3.13-alpine
WORKDIR /srv
COPY demo/simulator.py config.example.toml ./
USER nobody
CMD ["python", "-u", "simulator.py"]
