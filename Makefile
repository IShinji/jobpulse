COMPOSE := docker compose -f deploy/compose/compose.yaml

.PHONY: up down ps logs config lint-contracts test-import collector-test collector-test-integration collector-gen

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

COLLECTOR := services/collector-go

collector-test: ## collector-go：vet + gofmt + 单元测试（-race）
	cd $(COLLECTOR) && go vet ./... && test -z "$$(gofmt -l .)" && go test -race ./...

collector-test-integration: ## collector-go 集成测试（需先 make up）
	cd $(COLLECTOR) && go test -tags integration -count=1 ./integration/...

collector-gen: ## 由 contracts/ 重新生成 Go 代码（需要 buf 与 protoc-gen-go）
	cd $(COLLECTOR) && buf generate
