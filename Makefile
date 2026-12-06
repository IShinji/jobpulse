COMPOSE := docker compose -f deploy/compose/compose.yaml

.PHONY: up down ps logs config lint-contracts test-import

up: ## 启动依赖并等待全部健康
	$(COMPOSE) up -d --wait

down: ## 停止并删除容器（保留数据卷；加 V=1 一并删卷）
	$(COMPOSE) down $(if $(V),--volumes,)

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f

config:
	$(COMPOSE) config -q

lint-contracts:
	docker run --rm -v "$(CURDIR)/contracts:/w" -w /w bufbuild/buf lint

test-import:
	cd scripts/import-jobwatch && python3 -m pytest -q
