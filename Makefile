DEMO = docker compose --env-file demo/demo.env -f compose.yaml -f compose.demo.yaml

.PHONY: demo demo-down test lint

demo:
	$(DEMO) up -d --build --wait
	@echo "Dashboard: http://localhost:8080   Grafana: http://localhost:3000"

demo-down:
	$(DEMO) down -v

test:
	python3 -m unittest discover -s tests

lint:
	shellcheck agents/*/*.sh deploy/*.sh
