.PHONY: dev migrate build up test

# 本地启动后端与 Vite；退出时回收两个开发进程。
dev:
	cd backend && uv sync
	cd frontend && npm install
	@trap 'kill "$$backend_pid" "$$frontend_pid" 2>/dev/null || true' INT TERM EXIT; \
	(cd backend && exec uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000) & \
	backend_pid=$$!; \
	(cd frontend && exec npm run dev -- --host 127.0.0.1) & \
	frontend_pid=$$!; \
	wait

migrate:
	cd backend && uv run alembic upgrade head

build:
	docker compose -f deploy/docker-compose.yml build

up:
	docker compose -f deploy/docker-compose.yml up -d --build

test:
	cd backend && uv run ruff check . && uv run pytest
	cd frontend && npm run build
