# Передача проекта после паузы

## Продолжение generation-4

- [#55](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/55) — добавлен профиль исполнения `scientific-generation-4-v1` для A/C. В обычном API он включается через `execution_order` при `provider: Mock`, `defect: synthetic-typed`, `generation_profile: technical` и `budget: 120`. Через сохранённые события доступны план Replay, пропущенные находки, охват, причины UNKNOWN и D/F/F_all. ZIP сессии содержит исходные свидетельства и скрипт `recompute.py`. Технические запуски архива создают новые записи и используют исходные артефакт, G и seed. [Сквозная проверка](tests/integration_scientific.py)
- Необработанное исключение сохраняется как `UNEXPECTED_EXCEPTION_UNVERIFIED`: действующий `checks-4` не передаёт независимые первичные свидетельства валидности входа и явного ожидания нормального результата для выхода из оракула по исключению. Явно обработанное ожидаемое исключение оценивается по результату оракула. Реальные провайдеры в научном профиле заблокированы до заморозки корпуса [#34](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/34) и независимого допуска [#44](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/44).
- Проверки #55: 148 unit-тестов в Linux (147 прошли, один пропущен), 12 проверок манифестов #49, сборка TypeScript/Vite, сквозной Mock A/C и отдельные проверки расписания. Из архива `intervals` повторно исполнены Full-артефакты A и C. Получены D/F/F_all = 1/0/0 для A и 1/0/UNKNOWN для C. Независимый пересчёт из новых ZIP совпал с Reports. Проверка корпуса подтвердила пустую научную группу.
- [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32) — научная методология формализована. Зафиксированы дизайн 360 прогонов, расписание Recheck, Replay до пяти входов на свойство, критерий исключений, D/F/F_all, правила отбора корпуса и статистические решения H1/H2. [Утверждённый протокол](docs/experiment-decisions.md)

- [#54](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/54) — техническое сравнение полного Replay и лимитов 1, 3, 5 и 10 завершено. При лимите 5 получены 110 PASS в Replay и 78 268 проверок Exploration. Во всех вариантах D=1 и F=UNKNOWN по техническому консервативному критерию. `limited-replay-per-property-v1` доступен в техническом маршруте. [Сравнение и ограничения](docs/generation-4-limited-replay.md)

- [#53](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/53) — технический подбор Ollama завершён с отрицательным результатом для испытанных конфигураций и бюджета 120 с на RTX 2060. Ни один набор не дошёл до исполнения оракулов. Сохранены `ollama-technical-4`, оба промпта, модели, CUDA-кэш и семь архивов свидетельств. Основной кандидат для научного эксперимента — Codex. [Итоговый отчёт и данные](checks/ollama-generation-4/report.md)

- [#52](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/52), дочерняя задача [#34](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/34) — проведена предварительная инвентаризация 17 дефектов из 17 проектов BugsInPy. Для всех записей подтверждены файл и объявление регрессии в Fixed. Для двух записей доступность файла в Buggy не подтверждена. Изолированная регрессия и публичная сигнатура подтверждены ранее только для пилота #49. Научная группа пуста, формирование корпуса зависит от [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32). [Каталог и ограничения](docs/bugsinpy-inventory.md)

- [#51](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/51) — итоговая техническая регрессия #42, #43 и #45–#50 на `bf5361aac0732f7f6aad04395c38aedbfc0842ac` пройдена. Подтверждены сборки, Mock A/C, независимость провайдеров, сохранение событий, Reports и ZIP, исторические архивы, корпус и предварительная статистика. Штатный API отклоняет B и технический порядок раннего Recheck и приоритетного Replay во всех профилях. Прогонов с реальной модельной генерацией было 0. Научные блокеры остаются в [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32), [#34](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/34) и [#44](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/44). [Результаты и ограничения](DEVELOPMENT_PROGRESS.md#итоговая-техническая-регрессия-51)

- [#50](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/50) — предварительные статистические инструменты A/C проверены на синтетике. Доступны агрегаты внутри дефекта и с равным весом дефектов, границы D/F для UNKNOWN и охват, парные C−A и Full−Short, воспроизводимый бутстрэп, исключение прогонов с квотой и экспорт CSV/JSON. Научный фильтр сверяет провайдера, профиль и членство в научной группе корпуса. Прошли 9 целевых тестов анализа и 12 тестов корпуса. Научный анализ [#36](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/36) зависит от [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32) и [#35](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/35). [Команды и ограничения](docs/ac-analysis.md)

- [#49](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/49) — подготовлена инфраструктура корпуса BugsInPy. Версионированы реестр решений, техническая пара `neutral-scale` и существующий пилот `youtube-dl-1`. Прошли 12 целевых тестов, изолированное воспроизведение Buggy FAIL / Fixed PASS и сверка публичных сигнатур для обеих пар на Python 3.7.17. Исходная проверка пилота также подтвердила извлечение текста Buggy и JSON-вызов. Научная группа пуста, формирование корпуса в [#34](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/34) зависит от [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32). [Команды и ограничения](docs/bugsinpy-candidate-manifest.md)

- [#48](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/48) — Live Monitor и Reports показывают отдельные бюджеты, статистику Hypothesis, статусы фаз и полноту свидетельств. Постраничный журнал открывается по запросу. На архиве #43 браузер получает компактный Reports размером около 22 КБ вместо 53,3 МБ. Полный Reports и ZIP сверены с #47. [Проверки и ограничения](docs/generation-4-load.md#диагностика-и-постраничный-журнал-48)

- [#47](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/47) — оптимизированы Reports и ZIP. На архиве #43 пиковый RSS ZIP снизился с 1 374 до 323 МиБ, время с 13,37 до 4,47 с. Проверены исторические записи, 100 000 синтетических событий, SHA-256 и независимый пересчёт D/F/UNKNOWN. Web формирует полный ответ во временном файле и закрывает снимок SQLite до передачи клиенту. [Замеры, ограничения и воспроизведение](docs/generation-4-load.md#снижение-памяти-reports-и-zip-47)

- [#46](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/46) — техническая приёмка завершена. Первичные результаты восьми архивных и двух синтетических прогонов сохранены отдельно от исходной серии, D/F/UNKNOWN пересчитаны независимо. Решение о научном применении остаётся в [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32). [Сверка и расположение данных](docs/generation-4-early-recheck.md#итоговая-техническая-приёмка)

- #43, расширенная нагрузка пройдена. В SQLite Worker включён WAL после воспроизведения обрыва длинного SSE. Подтверждены полный импорт двух архивных ячеек `reservations C`, восстановление префиксов при SIGKILL, поздняя отмена и сверка Reports/SSE/ZIP. Пик Web для большого экспорта — 1,38 ГиБ. В архивных ячейках C Search исчерпал бюджет Buggy, на Fixed завершились 92 и 94 Replay. Исторический T−G для Recheck сверён по сохранённым архивам A. [Замеры #43](docs/generation-4-load.md)

- #42, доставка Search и Exploration через постоянный журнал Runner. На опубликованном коде проверены жёсткая остановка Runner, восстановление Worker, полный импорт обеих архивных ячеек intervals C и автономный пересчёт ZIP. Живой допуск #44 требует отдельного разрешения. [Результаты #42](docs/generation-4-observation-delivery.md)

- [#45](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/45) — техническая матрица пройдена. Web и Runner запускаются отдельно от Ollama и WSL Gateway. Проверены Mock без внешних провайдеров, отдельная и совместная готовность, пустое хранилище Ollama, остановка Gateway, ошибка авторизации Codex и несовпадение имени TLS. Ошибка выбранного провайдера возвращает HTTP 503 без записи сессии. На снимке изменений пройдены браузерная проверка, 127 тестов Python (1 пропуск), 12 тестов Gateway и проверка обновления сертификата в WSL. Codex проверялся через контролируемый HTTPS, Ollama — по readiness закреплённой модели. Реальные генерации требуют отдельного разрешения. [Команды запуска и проверок](checks/ollama-container/README.md#launch-from-repository-root)

- Дальнейшее исследование включает A (LLM Only) и C (LLM + Hypothesis). Метод B исключён. [Правила H1 и H2](docs/experiment-decisions.md#гипотезы-и-статистический-анализ)

- Реальная техническая серия выявила неполную доставку при насыщении Search. Признак неполноты, первичные данные и UNKNOWN сохранены в Reports и ZIP. Технический допуск не пройден. Независимый контроль и следующий BugsInPy-пилот не запускались. Не повторяй полученные модельные ответы ради улучшения показателей. [Реальная серия и первичные материалы](docs/generation-4-live-admission.md)

- [Замеры продолжения](docs/generation-4-continuation.md) описывают выбор порций по 32, прототип раннего Recheck, полный журнал Search/Exploration, ускорение Live Monitor и ограничения запроса. Для технической матрицы сохранены четыре независимые пары, хеши контракта и пороги [#44](docs/generation-4-admission.md). Перед первым модельным запросом требуется отдельное разрешение.

- [Повторные проверки](docs/generation-4-followup.md) содержат замеры Replay 10–1000, проверку namespace и общего `/dev/shm`, разнообразие Hypothesis, транспорт до 64 КиБ и нагрузку до 100 000 событий. Рабочий режим Replay/Recheck — отдельный контейнер на проверку. Execution-4 пересчитывает метрики по первичным событиям, включая частичные результаты.

- Рабочая ветка `generation-4`, родительская [#37](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/37). Стабильная `integration/v0.1@82d7ccd143550ebea526d838274be4211b3ed332` остаётся кандидатом #31 и #16.
- Сверь GitHub и прочитай [спецификацию](docs/generation-4.md), [ADR0011](docs/adr/0011-accumulated-execution.md) и [фактические проверки](docs/generation-4-checks.md). Код доступен через технический Mock API на подготовленных синтетических образах. Путь Codex generation-3 остаётся рабочим.
- #38–#41 закрыты. Маршрут четырёх пар проверен в 16 ячейках с контролируемыми ответами. Новый модельный допуск по #44 требует отдельного разрешения.

### Что открыть в новом чате

1. Останься на `generation-4`. Сверь локальный и удалённый HEAD. Раздел ниже про `integration/v0.1` относится к отдельной приёмке #31/#16.
2. Открой [отчёт](docs/generation-4-live-admission.md) и [каталог ZIP с SHA-256](checks/generation-4-admission/evidence/technical/). В двух архивах сохранены запросы, ответы, артефакты и все полученные первичные события восьми ячеек. Сверь SHA-256, распакуй каждый ZIP отдельно, запусти `python -X utf8 -I recompute.py` и сравни результат с `metrics.json`. Для этого достаточно клона, Python и ZIP.
3. Сверь [агрегаты #43 и SHA-256](checks/generation-4-admission/issue-43/). Для неполных фаз сохраняй доказанные единицы и UNKNOWN при недостатке свидетельств. Исторический профиль допуска сохраняет свой порядок Recheck.
4. При необходимости повторного исполнения используй исходные seed, G и T−G. В `reservations` обнаружен предел по времени строгих фаз при полной доставке, поэтому эти повторы остались UNKNOWN/UNKNOWN.
5. После устранения блокеров вернись к #44. Восемь прежних ответов сохраняют отрицательный результат и пригодны для проверок без LLM. Допуск будущего научного режима должен проверять его замороженную реализацию. [Научный протокол](docs/experiment-decisions.md)

Стенд НИР сравнивает автоматическую генерацию функциональных тестов Python по обнаружению исторических дефектов при сопоставимых условиях. v0.1 демонстрирует A (LLM Only) и C (LLM + Hypothesis) на `youtube-dl/1`. Корпус около 30 дефектов и проверка H1/H2 относятся к следующим этапам. [Протокол и вопросы руководителю](docs/experiment-decisions.md) · [Спецификация #1](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/1)

## Как продолжить после /clear

1. Откройте `integration/v0.1`. Сверьте `git status --short --branch`, `git log -5 --oneline` и `git ls-remote --heads origin integration/v0.1`. Точный коммит передачи зафиксирован в [#31](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/31). Основные этапы реализации — `8e2d09c`, `7679a50`, `1e2a536`, `128126d`.
2. Восстановите нужные первичные данные по [манифесту](checks/evidence/README.md). Для изучения итогов достаточно [отчёта generation-3](docs/codex-typed-admission.md). Уточните состояние [milestone v0.1](https://github.com/byrybdyk/Compare-auto-generated-tests/milestone/1).
3. #30 пройдена на `ef072f672bd44ebd7f55bce024f77e1e0ce38e4b`: 15/15 шагов, 90/90 unit, 52 файла SHA-256 и четыре офлайн-пересчёта. Исправленные проверки входят в ветку. Следующий этап — [#31](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/31) по [инструкции второго ПК](docs/second-machine-acceptance.md). [Отчёт #30](checks/acceptance/final-local-30.md)
4. Любое изменение экспериментального протокола, новый модельный запуск вне согласованной приёмки, включение пилота в научную выборку, merge в main и публикация требуют отдельного согласования.

## Действующая архитектура

- React/TypeScript/Vite, FastAPI, SQLite и последовательный Worker в web. SQLite в постоянном Docker volume хранит очередь, события, артефакты и данные отчёта. REST/SSE обслуживают монитор и историю. [ADR0001](docs/adr/0001-separate-generation-and-evaluation.md) · [ADR0002](docs/adr/0002-durable-sequential-queue.md)
- Codex CLI 0.172.0, `gpt-6.2-sol`, строгий App Server в Ubuntu WSL2 со stdio и свежим ephemeral thread на запрос. Worker использует узкий HTTPS с проверкой сертификата. Официальный свежий вход через UI проверен лично пользователем. Авторизацию после истечения сессии выполняет владелец аккаунта. [ADR0003](docs/adr/0003-codex-app-server.md) · [Запуск Codex](checks/codex/README.md)
- Ollama 0.40.18 в приватной сети Docker Compose с NVIDIA GPU, `qwen2.5-coder:3b` Q4_K_M и закреплёнными image/model digest. Пути моделей и CUDA-кэша настраиваются локально через Compose. Транспорт и миграция подтверждены локально, поздний поиск конфигурации дал 0/5. Mock доступен для воспроизводимых сценариев без LLM. [Ollama и параметры](checks/ollama-container/README.md) · [Результаты подбора](checks/ollama-config/report.md)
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

- Завершены #2–#15, #17–#30. Отрицательный #27 закрыт как завершённое исследование с результатом 0/5. Список критериев и источников находится в [инвентаризации](DEVELOPMENT_PROGRESS.md).
- Milestone v0.1 открыт. [#1](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/1) объединяет спецификацию. Порядок приёмки — #30 → #31 → [#16](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/16). Остаются чистый второй физический ПК, физическая перезагрузка, решение о переносимости Codex для релиза и отдельное разрешение на выпуск.
- [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32) фиксирует методологию. До #35 нужны корпус #34, реализация научного режима и допуск #44. После #35 проводится анализ H1/H2 в #36.
- Известные ограничения и долг — один реальный дефект, незакрытая переносимость, зависимость Codex от разрешений/квот и сертификата WSL2, дорогое первичное заполнение CUDA-кэша, научная статистика и проверка гипотез отсутствуют. Исчерпание реальной квоты не имитируется как фактический инцидент. [Критерии и границы](docs/v0.1-readiness.md)

## Промпт для новой сессии

> Используйте [точный промпт для Codex на втором ПК](docs/second-machine-acceptance.md#промпт-для-codex-на-втором-пк).
