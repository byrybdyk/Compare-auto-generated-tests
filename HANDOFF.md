# Передача проекта после паузы

Стенд НИР сравнивает автоматическую генерацию функциональных тестов Python по обнаружению исторических дефектов при сопоставимых условиях. v0.1 демонстрирует A (LLM Only) и C (LLM + Hypothesis) на `youtube-dl/1`. B (Hypothesis Only), корпус около 30 дефектов и проверка H1/H2 относятся к следующим этапам. [Протокол и вопросы руководителю](docs/experiment-decisions.md) · [Спецификация #1](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/1)

## Как продолжить после /clear

1. Откройте `integration/v0.1`. Сверьте `git status --short --branch`, `git log -5 --oneline` и `git ls-remote --heads origin integration/v0.1`. Точка передачи — верхний коммит с этим документом и архивом. Основные этапы реализации — `8e2d09c`, `7679a50`, `1e2a536`, `128126d`.
2. Восстановите нужные первичные данные по [манифесту](checks/evidence/README.md). Для изучения итогов достаточно [отчёта generation-3](docs/codex-typed-admission.md). Уточните состояние [milestone v0.1](https://github.com/byrybdyk/Compare-auto-generated-tests/milestone/1).
3. Следующая доступная инженерная задача — [#30, финальная локальная регрессия](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/30). Перед работой прочтите её критерии и [порядок запуска](README.md). Используйте Mock, архивы и синтетические фикстуры. Финальную приёмку на другом ПК передайте второму разработчику по [#31](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/31) и [инструкции](docs/second-machine-acceptance.md).
4. Любое изменение экспериментального протокола, новый модельный запуск вне согласованной приёмки, включение пилота в научную выборку, merge в main и публикация требуют отдельного согласования.

## Действующая архитектура

- React/TypeScript/Vite, FastAPI, SQLite и последовательный Worker в web. SQLite в постоянном Docker volume хранит очередь, события, артефакты и данные отчёта. REST/SSE обслуживают монитор и историю. [ADR0001](docs/adr/0001-separate-generation-and-evaluation.md) · [ADR0002](docs/adr/0002-durable-sequential-queue.md)
- Codex CLI 0.172.0, `gpt-6.2-sol`, строгий App Server в Ubuntu WSL2 со stdio и свежим ephemeral thread на запрос. Worker использует узкий HTTPS с проверкой сертификата. Официальный свежий вход через UI проверен лично пользователем. Авторизацию после истечения сессии выполняет владелец аккаунта. [ADR0003](docs/adr/0003-codex-app-server.md) · [Запуск Codex](checks/codex/README.md)
- Ollama 0.40.18 в приватной сети Docker Compose с NVIDIA GPU, `qwen2.5-coder:3b` Q4_K_M и закреплёнными image/model digest. Модели и CUDA-кэш на E:. Транспорт и миграция подтверждены локально, поздний поиск конфигурации дал 0/5. Mock доступен для воспроизводимых сценариев без LLM. [Ollama и параметры](checks/ollama-container/README.md) · [Результаты подбора](checks/ollama-config/report.md)
- Test Runner — единственный сервис с Docker socket. Он создаёт отдельные одноразовые контейнеры Buggy и Fixed. Код исполняется без сети, секретов и файлов противоположной версии. [ADR0004](docs/adr/0004-isolated-test-runner.md) · [Runner](runner/service.py)
- Новые прогоны Codex используют `generation-3 / universal-3 / checks-3 / execution-3`, Ollama сохраняет профиль generation-2. LLM получает Buggy, один Full либо Short, публичный интерфейс и универсальный промпт. A создаёт набор за запрос. C сохраняет типизированный снимок до мутации и минимизации, выполняет Search → точный Replay → Exploration. T=120 с, независимые Buggy и Fixed получают T−G, Replay и Exploration делят бюджет Fixed. [ADR0010](docs/adr/0010-typed-arguments.md) · [Промпты и артефакты](app/protocol_v2.py) · [Кодек](app/argument_wire.py) · [Замороженные параметры](checks/typed-admission/frozen-configuration.json)

## Подтверждённые результаты

| Данные | Результат |
|---|---|
| Ollama, дополнительный подбор | 20 запросов, 0 из 5 конфигураций допущены |
| Codex generation-2 | 2 из 4 артефактов, обе стратегии C отклонены на прежнем контракте |
| Codex generation-3 | 4 из 4 технический набор, 6 из 8 независимый контроль |
| BugsInPy generation-3 | A/Full D=1 F=1, A/Short D=UNKNOWN F=1, C/Full D=1 F=0, C/Short D=0 F=1 |

Сессия BugsInPy `df7388a18f5b4a6ab09f334ed32f13a5`, четыре запроса по одному на ячейку, профиль pilot, seed 74113. В обоих наборах A зарегистрирован неперехваченный ValueError на проверке пустой строки в кавычках. C/Short дал падения на Fixed. Это отдельный пилот, научная группа пуста. [Таблица экспериментов, журналы и ZIP](checks/evidence/README.md) · [Разбор](docs/codex-typed-admission.md)

## Готовность и следующие зависимости

- Завершены #2–#15, #17–#29. Отрицательный #27 закрыт как завершённое исследование с результатом 0/5. Список критериев и источников находится в [инвентаризации](DEVELOPMENT_PROGRESS.md).
- Milestone v0.1 открыт. [#1](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/1) объединяет спецификацию. Порядок приёмки — #30 → #31 → [#16](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/16). Остаются финальная матрица на зафиксированном коммите, чистый второй физический ПК, физическая перезагрузка, решение о переносимости Codex для релиза и отдельное разрешение на выпуск.
- [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32) требует решений пользователя и научного руководителя. Затем #33 (B, также после #16) и #34 (корпус) открывают #35 (основной эксперимент), за ним #36 (анализ H1/H2).
- Известные ограничения и долг — один реальный дефект, незакрытая переносимость, зависимость Codex от разрешений/квот и сертификата WSL2, дорогое первичное заполнение CUDA-кэша, B отсутствует, научная статистика и проверка гипотез отсутствуют. Исчерпание реальной квоты не имитируется как фактический инцидент. [Критерии и границы](docs/v0.1-readiness.md)

## Промпт для новой сессии

> Возобнови работу с ветки integration/v0.1. Прочитай AGENTS.md, HANDOFF.md, DEVELOPMENT_PROGRESS.md и критерии GitHub #30. Сверь локальный и удалённый HEAD, milestone и зависимости. Выполни только финальную локальную регрессионную приёмку #30 без новых модельных генераций или изменения закреплённого протокола. Подготовь передачу #31 второму разработчику. Сохрани исторические данные и отделение пилотов. Merge в main и публикацию не выполняй.
