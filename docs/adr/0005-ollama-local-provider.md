# Ollama для локальных экспериментов v0.1

Маршрут Windows ниже заменён [ADR0006 — Docker Compose](0006-containerized-ollama.md),
#20. Выбор модели, протокол и исторические результаты сохраняются.

Статус — решение принято, локальный технический допуск #17–#19 подтверждён.
Ollama — рекомендуемый локальный провайдер: 0.40.18, qwen2.5-coder:3b Q4_K_M,
закреплённый digest и параметры сохранены в [отчёте пилота](../../checks/ollama/report.md).
Переносимость на втором компьютере остаётся непроверенной в #16.
Mock предназначен для разработки и автоматических
проверок. Существующий дополнительный путь Codex сохраняет [ADR 0003](0003-codex-app-server.md).

Плановый первый маршрут — нативная Ollama на Windows с NVIDIA, доступ
только от доверенного Docker Worker по проверенному приватному интерфейсу.
Проверенный маршрут — Worker → host.docker.internal:11434 при Windows
loopback listener; веса хранятся через OLLAMA_MODELS на E:.
Адаптер использует нативный API со структурированным ответом и потоком.
Сессия сохраняет происхождение и точную конфигурацию. Определения
метрик, бюджеты, перенос артефактов и [ADR Test Runner](0004-isolated-test-runner.md)
действуют в прежнем виде. Ошибки локальных ресурсов и транспорта
отделяются от подтверждённой восстанавливаемой квоты.

[#17](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/17) →
[#18](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/18) →
[#19](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/19).
[Подробный план и критерии](../ollama-v0.1-plan.md).
