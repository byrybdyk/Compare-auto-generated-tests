## Перед продолжением v0.1

Начни с [HANDOFF.md](HANDOFF.md). Сверь состояние `integration/v0.1`, milestone и зависимости выбранной GitHub Issue. Для проверки первичных данных используй [архив и манифест](checks/evidence/README.md). При работе с Ollama прочитай [план контейнерного развёртывания](docs/ollama-container-plan.md). Изменения экспериментального протокола требуют отдельного согласования.

## Agent skills

### Generation-4

Для задач #37–#45 сверяй `generation-4` с [передачей](HANDOFF.md) и [спецификацией](docs/generation-4.md). Активные методы — A (LLM Only) и C (LLM + Hypothesis). Для технических проверок используй Mock, синтетику и сохранённые артефакты по [инструкции](docs/generation-4-checks.md). Живой допуск требует отдельного разрешения. #31 и #16 проверяются на стабильной ветке `integration/v0.1`.

Перед изменением Replay, расписания Hypothesis или метрик сверь [замеры и ограничения](docs/generation-4-followup.md). Для технического допуска используй [параметры и критерии](docs/generation-4-admission.md).

### Issue tracker

Use GitHub Issues for `byrybdyk/Compare-auto-generated-tests`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five default triage labels. See `docs/agents/triage-labels.md`.

### Domain docs

This repo uses a single-context layout. See `docs/agents/domain.md`.
