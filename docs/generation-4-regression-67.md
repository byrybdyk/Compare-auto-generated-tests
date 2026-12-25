# Техническая регрессия generation-4 по #67

Проверен чистый checkout `ff26b07507a0a9fcc5d0acb870cdcde28beeb18b`. Новый проект Docker Compose `benchmark-issue67` использовал сети `default` и `generation` с `internal: true`, отдельные тома и Runner с файловой системой только для чтения. В проекте запущены Web и Runner. Реальных модельных запросов было 0. [#67](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/67)

## Результаты

| Проверка | Результат |
|---|---|
| Сборки | Web и Runner собраны из контрольного дерева. UI прошёл `npm.cmd ci --offline` и `npm.cmd run build`. Vite выдал предупреждение о размере JS-модуля PDF. |
| Основной Python suite | 170 тестов, 168 прошли и 2 пропущены из-за отсутствия Hypothesis в Web. Оба пропуска закрыты в `compare-v01-evaluation:generation-4-route_weight-fixed` с Hypothesis 6.79.4. В этом образе прошли `test_accumulated_search.py` и все семь тестов `test_c_scheduling.py`. |
| Gateway | 14 Python-тестов Gateway и 4 Node-теста RPC, формата ответа и квоты. Синтетическая очередь прошла 360 ячеек в исходном порядке при 462 обращениях к заглушке и 360 уникальных turn. Сошлись суммы G, бюджеты T−G, ZIP и встроенный пересчёт. Проверены потеря ответа, восстановление Gateway и Worker, граница бюджета, остановка при неопределённом исходе и восстановление Mock-квоты. |
| Предыдущие расписания | Отдельный Mock A/C/v1, A/v1 и C/v2 с продолжением SSE, Recheck A на обеих ревизиях, C/v1 и C/v2 с лимитом Replay и независимым аудитом. Сохранённые Full-оракулы `intervals` дали A 1/0/0 и C 1/0/UNKNOWN по D/F/F_all. Сценарии исключений `reservations` и `route_weight` прошли. |
| Изоляция и запреты | Адресная отмена Runner остановила только целевую тестовую задачу. Шесть запросов к публичному API получили 403 или 422 без создания задач, включая Codex для демонстрации и ручной научный запуск без разрешения. |
| UI, история и отчёты | Edge запустил четыре ячейки из формы. В истории открылись смешанная сессия `8a273fc838054640a1206614485350d8` и копия архивной сессии `57728783aab5438ea8451ad19ee61618` с двумя C/v1. Данные диагностики совпали в Monitor, Reports и данных PDF. Научная сводка показала те же четыре ячейки. В техническом PDF из 18 страниц подтверждены Replay 5/5 и 16 проверок Exploration. Научный PDF из 6 страниц содержит отметку об исключении демонстрации из H1/H2. Архивные браузерные сценарии #66 для `intervals` и `reservations` прошли с проверкой Reports, автономного HTML и PDF. |
| ZIP и исторические свидетельства | Новый ZIP прошёл CRC, SHA-256 всех 71 членов манифеста, точный автономный пересчёт и сверку типизированных входов Replay с планом и порядком Exploration. 52 члена архива v0.1 совпали с опубликованным манифестом. Встроенный пересчёт прошли его ZIP generation-3, два ZIP #66, C/v1 из #61, `route_weight`, `journal`, а также ZIP protocol-v2, legacy Ollama и сохранённой технической Mock-сессии. |
| Перезапуск | После `docker compose restart runner web` в тестовом проекте совпали первичные события, метрики, диагностика, курсоры SSE, содержимое экспортов и результаты встроенного пересчёта смешанной и архивной сессий. `captured_at` в `primary.json` фиксирует время экспорта. При сравнении снимков это поле исключено после проверки исходной контрольной суммы каждого члена. |

Смешанная Mock-демонстрация использовала `scientific-generation-4-v1` для A и `scientific-generation-4-v2` для C. Для всех ячеек T=120 с, независимые остатки Buggy и Fixed равны T−G. В обоих C ранний строгий Recheck зафиксирован в Search. Типизированные входы пяти завершённых Replay совпали с первичным планом и предшествовали Exploration. Отдельный сценарий C/v2 проверил немедленный строгий Recheck первого сбоя Fixed Replay перед продолжением плана.

| Ячейка | G, с | Использовано Buggy / Fixed, с | D/F/F_all | Replay завершён / план / сверх лимита | Exploration |
|---|---:|---:|---|---|---:|
| A / Full | 0,000848 | 4,958 / 2,572 | 1/0/0 | — | — |
| A / Short | 0,000904 | 4,961 / 2,317 | 1/0/0 | — | — |
| C / Full | 0,000961 | 26,080 / 16,846 | 1/0/0 | 5 / 5 / 3 | 16 |
| C / Short | 0,000760 | 21,986 / 14,772 | 1/0/0 | 5 / 5 / 3 | 16 |

## Текущая граница научного фильтра

Синтетическая таблица из 360 уникальных ключей содержала 30 дефектов × четыре условия × три повтора. Строки с техническим профилем и Mock дали ноль допустимых запусков. При подставных метаданных экспериментального провайдера и синтетическом каталоге матрица v1 целиком дала 360 допустимых строк. После смены версий только в строках C фильтр исключил все 180 C/v2 по `execution_order`. Строгий режим отклонил неполную когорту, промежуточный показал 180 наблюдаемых и 180 отсутствующих строк.

Это ограничение текущего v1-фильтра для будущего научного анализа смешанной матрицы. Технический допуск #68 сам по себе не утверждает применение A/v1 + C/v2 к H1/H2. Версионная политика научного фильтра требует решения владельца в #69. [#68](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/68) · [#69](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/69)

Технических блокеров для офлайн-подготовки #68 по результатам этой регрессии не выявлено.

## Воспроизведение

Из чистого checkout используйте отдельный проект Compose. В override установите для `default` и `generation` `internal: true` и свободные подсети. Примонтируйте `tests` и `checks` в `/src` для Web, `tests` в Runner. Для прогона сохранённых артефактов примонтируйте `checks/generation-4-admission` в `/admission:ro`. На использованном Docker Desktop внутренняя сеть не публиковала Web на хосте. Браузерный сценарий обращался к тестовому Web через локальный прокси из `.scratch/issue67/proxy.mjs`, выполняющий запросы к `127.0.0.1:8000` внутри тестового контейнера. Выполнять запуск следует в изолированном проекте с выключенным допуском Codex.

```powershell
docker compose -p benchmark-issue67 -f compose.yaml -f <override.yml> build web runner
docker compose -p benchmark-issue67 -f compose.yaml -f <override.yml> up -d --no-deps --no-build web runner
npm.cmd --prefix ui ci --offline
npm.cmd --prefix ui run build
docker exec benchmark-issue67-web-1 python -m tests.integration_scientific mock diagnostics a c c-v2 archived exceptions
docker exec -e CHECK_ACTIVE_RUNNER=1 benchmark-issue67-runner-1 python -m tests.integration_runner_control
```

Для полного suite запустите `python -m unittest discover -s tests -v` в образе Web с `--network none`, монтированием `tests`, `runner`, `checks` и локального `jsonschema` и выставленным `PYTHONPATH=/src:/deps`. В той же конфигурации `python -m tests.integration_gateway_recovery` проверяет 360 синтетических ячеек. В образе `compare-v01-evaluation:generation-4-route_weight-fixed` с `--network none` и checkout только для чтения запустите `python -m unittest discover -s tests -p test_accumulated_search.py -v` и повторите с `-p test_c_scheduling.py`. При запуске из `checks/codex` используются `python -m unittest -v test_wsl_admission_gateway test_gateway_reliability` и `node --test quota.test.mjs gateway-preflight.test.mjs`.

Для браузерного запуска используется `node ui/generation-4-demonstration-test.mjs` с `BENCHMARK_URL` и `BENCHMARK_DEMO_ZIP`. Архивные браузерные проверки используют `node ui/experiment-summary-test.mjs <archive-root>` с копиями `metrics.json` в подпапках с ID сессий. Локальные `.scratch/issue67/browser-evidence.mjs`, `archives.py`, `load-history.py` и `profile.py` сохраняют дополнительные утверждения для диагностики, экспорта и проверки фильтра. `load-history.py` загружает только терминальные строки в новую тестовую базу из копии ZIP. Для проверки v0.1 подготовьте `git archive --format=zip --output=<новый.zip> integration/v0.1 checks/evidence`. Передайте этот ZIP первым аргументом `archives.py`, затем пути проверяемых экспортов. Для каждой сессии скрипт запускает вложенный `python -I recompute.py` и сравнивает JSON с `metrics.json`.

## SHA-256 экспортов

Дайджесты манифестов сборки Docker — Web `sha256:7308a4bff0c17965db01f292fc88f255b36cbde7797f38d9b0159e9d21ab2d80`, Runner `sha256:1f95ed5b5cf0a7e70488a151fbaabe972540ab851c0ce4f4fc391d25ac610f04`.

| Файл | SHA-256 |
|---|---|
| `mixed.zip` | `eb075ce4fee73733bf10a08a19825d1cfd15f736e61242737496d55929c912c2` |
| `mixed-technical.pdf` | `d3005ba1a5f38657a6e7eec1a6cf30452998bc9a2589f5b05871f8bef6367534` |
| `mixed-scientific.pdf` | `dd57a1ad068ac840aa9ff270ef81f6c5600deb305195420b73a05de21341829d` |
| `youtube-dl.zip`, C/v1 #61 | `9e09bcdcaeb8a1c8abef4917b6c7eb948961adf1fbf246b8d3d17f4cbbd09e2b` |
| `intervals`, #66 | `b1ac9e818f78cb0e6f23d0f78ffdc0caec1916e77ad475db571ecb34050798ee` |
| `reservations`, #66 | `d450822b34cfd8d49ea04317bf6c6ace51824de9c54715e3d7a5cc5c72a403c7` |
| `route_weight`, #44 | `dc3bc82c75ee676a6a941bae4ce936867a9f34c60970357353fc0b813c8f9e08` |
| `journal`, #44 | `abdbbc72aeca7f36519de3040f771d551df3694b71f873488273388b2b624faf` |
| `v0.1-pilots.zip` | `b2d9be8f332f8690c1ba7191d3dd8bce578fdd6ab79a34d3761b7616eae2d4d0` |
