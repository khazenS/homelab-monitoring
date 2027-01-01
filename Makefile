VECTOR = timberio/vector:0.64.0-alpine@sha256:27d3b143120b514d456d5bb0efbce544971321cbefe158c57995506fe45608c7
DEMO = docker compose --env-file demo/demo.env -f compose.yaml -f compose.demo.yaml

.PHONY: demo demo-down test test-agent lint

demo:
	$(DEMO) up -d --build --wait
	@echo "Dashboard: http://localhost:8080   Logs: http://localhost:8080/logs (password: demo)   Grafana: http://localhost:3000"

demo-down:
	$(DEMO) down -v

test:
	python3 -m unittest discover -s tests

test-agent:
	docker run --rm -v "$(CURDIR)/agents/logs:/agent:ro" -v "$(CURDIR)/tests/vector.yaml:/tests.yaml:ro" \
	  -e VECTOR_DANGEROUSLY_ALLOW_ENV_VAR_INTERPOLATION=true -e LOG_DATA_DIR=/tmp -e LOG_SERVER=http://localhost:9428 \
	  -e LOG_PASSWORD=test -e LOG_GROUP=apps -e LOG_FILE=/tmp/test.log -e LOG_FILE_APP=nextcloud \
	  $(VECTOR) test /agent/vector.yaml /agent/docker.yaml /agent/journal.yaml /agent/file.yaml /tests.yaml

lint:
	shellcheck agents/*/*.sh deploy/*.sh
