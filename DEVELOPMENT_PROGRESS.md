# Разработка v0.1

## Generation-4

### Очередь автономной разработки

Сверены локальный HEAD, локальная ссылка `origin/generation-4` и SHA ветки на GitHub на исходном коммите `717c63ecf47d7b876bf62594600924a160c9364e`. Проверены открытые и закрытые Issues. Созданы #64–#69, актуализированы #58 и #34–#36. Нативные зависимости, метки, критерии приёмки и обязательные проверки записаны в Issues. Очередь опубликована в [milestone generation-4](https://github.com/byrybdyk/Compare-auto-generated-tests/milestone/2).

[AUTONOMOUS_QUEUE.md](AUTONOMOUS_QUEUE.md) фиксирует порядок, точки участия владельца и передачу между агентами. Реализация и модельные запросы на этом этапе не запускались. Существующие локальные правки в коде и пилоте сохранены.

### Версионированное расписание C #63

`scientific-generation-4-v2` включает ранние строгие Recheck до первого воспроизведения на свойство в Buggy Search и Fixed Replay. Сохраняются приоритет подтверждённых находок, лимит пять входов на свойство, T=120 с, независимые T−G и критерии D/F/F_all. Exploration использует остаток после Replay и его обязательных перепроверок. В UI `youtube-dl/1` C получает v2, A сохраняет v1. Основной научный эксперимент требует повторного допуска v2.

Прошли 164 Python-теста, сборка UI, сквозной сценарий C/v1 и C/v2 с отдельным пересчётом первичных событий и автономным анализом ZIP, браузерный Mock на четырёх ячейках A/C × Full/Short и аудит пяти исторических C-ячеек v1. Разрешённый маршрут Codex проверен через заглушку допуска провайдера и очереди. Реальных модельных запросов было 0. [#63](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/63) · [Версия и условия допуска](docs/experiment-decisions.md#экспериментальный-профиль-c-scientific-generation-4-v2)

Отдельный прогон C/v2 на сохранённом артефакте `youtube-dl/1 C/Full` использовал исторические seed и G. Независимый аудит 26 484 событий подтвердил D/F/F_all=1/1/1, пять ранних подтверждений Buggy и два строгих подтверждения Fixed. Replay завершён для 23 из 25 входов. Exploration пропущен при исчерпании бюджета. Первичные SQLite и браузерный ZIP сохранены локально в `.scratch/issue63`.

### Приёмка совместного расписания метода C #62

Три парных сравнения C/Full на сохранённых артефактах `youtube-dl/1`, `intervals` и `reservations` использовали исходные G и seed. Ранний строгий Recheck по свойствам Buggy и ранний строгий Recheck первого FAIL каждого свойства в Fixed Replay дали на `youtube-dl/1` 1/1/1 против UNKNOWN/1/1 у контроля, при 22/25 против 25/25 завершённых Replay. Exploration в этой паре пропущен. Обе технические пары сохранили 1/0/UNKNOWN, полный Replay и Exploration.

Аудит 300 287 первичных событий подтвердил T−G на каждую ревизию, приоритетный план из пяти входов на свойство, сохранность всех наблюдавшихся уникальных находок и D/F/F_all. Прошли 162 из 162 Python-тестов. Модельных запросов было 0. Научный профиль сохранён, резервирование Replay доступно как техническая опция. [#62](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/62) · [Результаты и воспроизведение](docs/generation-4-c-scheduling-admission.md)

### Техническое расписание Recheck и Replay метода C #61

Ранний Buggy Recheck теперь доступен в отдельном техническом режиме для каждой уникальной находки до первого подтверждения её свойства. После строгой проверки Search продолжается, находки сохраняются до перепроверок. Технический режим Fixed Recheck перепроверяет первый FAIL каждого свойства прямо во время выполнения неизменного Replay-плана. Исследуются измеряемые резервы Exploration с допуском Recheck и с возможностью остановить исполнение плана, сохранив пропущенные входы для оценки полноты. [#61](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/61) · [Протокол измерения и результаты](docs/generation-4-c-scheduling.md)

На `youtube-dl/1 C/Full` контрольный повтор дал UNKNOWN/UNKNOWN/UNKNOWN, ранний Buggy Recheck по свойствам — 1/UNKNOWN/UNKNOWN, ранний Fixed Recheck — UNKNOWN/1/1. Совместный вариант с резервом на этапе Recheck дал 1/1/1, выполнил 13 из 25 Replay, Exploration пропущен. Независимый пересчёт подтвердил строгую Buggy находку с Fixed PASS по `bare_boolean` и отдельно воспроизведённые падения Fixed. Все варианты расходуют независимые T−G и используют исходные seed и артефакты. Научные правила и настройки профиля сохраняются.

Совместный вариант с резервом во время Replay сохранил 1/1/1 и выполнил 15 из 25 Replay, 97 проверок Exploration и 86 уникальных входов этой фазы. Во всех вариантах `intervals` и `reservations` сохранили 1/0/UNKNOWN и полный Replay. Полная регрессия прошла 162 из 162 тестов. Независимый аудит 481 552 событий 15 повторов и пяти архивных C-ячеек подтвердил классификацию, охват и порядок Replay. Модельных запросов было 0. [Агрегат](checks/generation-4-admission/issue-61/comparison.json)

### Выбор протокола демонстрации из UI #60

В ZIP сессии `600a8efb916b4757937b89e9257e71fd` сохранены `generation-3`, `universal-3`, `checks-3`, `execution-3` и отсутствует `execution_order`. Форма отправляла `youtube-dl-1` через обычный пилотный API, где Web/Worker выбирал типизированный маршрут generation-3. Профиль `experiment` маркировал данные и не выбирал протокол. Ветвь accumulated раньше принимала только технические пары допуска и синтетику. У проверенного прежнего Web хеши исходников отличаются от хешей в ZIP сессии, поэтому идентичность исторического образа не установлена. Выбор старого маршрута подтверждён конфигурацией самих прогонов и текущим на момент диагностики кодом.

Форма теперь передаёт явный порядок исполнения и показывает версии с сервера до запуска. Web принимает этот маршрут для `youtube-dl/1` с техническим профилем, T=120 и заголовком намерения. Для Codex нужен отдельный opt-in через Compose. Runner допускает эту пару в накопительный режим при согласованном порядке исполнения. Пара и профиль исключаются из основного исследования по действующим правилам. [Инструкция](docs/codex-ui-quickstart.md)

Edge и пересобранные Web/Runner проверены на Mock-сессии `3e99cf88222f4837b01c75b7dbea6fd4`. Во всех четырёх ячейках D/F/F_all = 1/0/0. В каждой ячейке C записаны восемь находок одного свойства, ранняя перепроверка, пять отобранных Replay, три пропуска и Exploration. Exploration выполнила в том числе оставшиеся входы. Семь тестов Codex Provider прошли, включая сборку запросов A и C с точными промптами `universal-4` и артефактами `checks-4` на заглушке. Исходный ZIP generation-3 сверили собственным `recompute.py` и текущим Reports. Реальные генерации не выполнялись.

### Надёжность Gateway и восстановление очереди #58

Контрольная точка — `c9b7310780845af94e8d601c58147e39fd3a07f4`. По свидетельствам `route_weight` Gateway задерживает выдачу терминального события до освобождения слота, сохраняет ID и состояние задания в SQLite. Ошибки предварительных RPC фиксируют имя RPC, причину и доступный код. Worker различает HTTP 409 `BUSY`, HTTP 503 `SERVICE_UNAVAILABLE`, `PREFLIGHT_RPC_FAILED` и подтверждённую квоту. [Свидетельства route_weight](docs/generation-4-route-weight-control.md) · [#58](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/58)

После доказанного сбоя до отправки Worker атомарно сохраняет G, остаток бюджета и время следующей попытки. Автоматический предел — три повтора через 1, 2 и 4 с. При неопределённости Worker сверяет состояние задания по прежнему ID. Если свидетельства отправки недостаточны, очередь приостанавливается с `DISPATCH_UNCERTAIN`. При перезапуске для расчёта расхода используется сохранённый результат попытки или время Gateway. Если оба измерения отсутствуют, применяется ограниченная остатком бюджета оценка по настенным часам. Попытки, HTTP-статусы, расходы и решения видны в Reports, ZIP и автономном пересчёте. Подтверждённая квота сохраняет утверждённые в #32 правила возобновления и учёта G.

Синтетическая очередь завершила 360 из 360 ячеек в исходном порядке при 462 обращениях к Gateway. Заглушка зарегистрировала ровно один модельный turn на каждую ячейку, суммарный G совпал с расходами попыток, доступный бюджет совпал с T−G. Отдельно проверены потеря ответа после возможной отправки, тайм-аут `model/list`, перезапуск Worker и Gateway, исчерпание остатка бюджета и лимита повторов, а также Mock-квота. [Сценарий Worker и ZIP](tests/integration_gateway_recovery.py) · [Gateway-тесты](checks/codex/test_gateway_reliability.py) · [Заглушка App Server](checks/codex/gateway-preflight.test.mjs)

Проверка гонки воспроизводит дефект на контрольном SHA. В Linux прошли 157 Python-тестов, 14 тестов Gateway и три Node-теста предварительных RPC и квоты. Сборка UI прошла.

Контрольные ZIP #44 сверены с опубликованными SHA-256. Повторный технический допуск остаётся отдельной задачей после согласования. [Исторический контроль](docs/generation-4-control-decision.md)

### Итог независимого контроля #44

Контроль `scientific-generation-4-v1` пройден по замороженным критериям. Исполнимы 7 из 8 артефактов, покрыты все четыре комбинации A/C × Full/Short. В `journal` требования сортировки из A/Short и C/Short исключены из зачёта. У C/Short первый строго подтверждённый Buggy контрпример падает и на Fixed, а потенциально полезные находки остались без строгого Buggy Recheck. Архивные D/F/F_all сохранены.

Два ZIP и полные Reports совпали с автономным пересчётом, 178 897 первичных событий сверены с SQLite, 75 Fixed Replay сверены с планами. Подтверждены восемь фактических запросов модели, бюджет и изоляция. Четыре сбоя до вызова модели и ручное восстановление выделены в [#58](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/58). После исправлений нужен повторный технический допуск. BugsInPy-пилот и расширение #34 остаются на паузе. [Итоговая рецензия и проверки](docs/generation-4-control-decision.md)

### Офлайн-аудит ручных серий #44

Архивный `recompute.py` независимо пересчитал обе сессии из `primary.json`. Результаты полностью совпали с архивными `metrics.json`, а D/F/F_all совпали также с `runs.csv`, терминальными событиями и текущими полным и компактным Reports.

| Пара | A/Full | A/Short | C/Full | C/Short |
|---|---|---|---|---|
| intervals | 1/0/0 | 1/0/0 | 1/0/UNKNOWN | 1/0/UNKNOWN |
| reservations | 1/1/1 | 1/0/0 | 1/0/UNKNOWN | 1/0/UNKNOWN |

- В копии исходной SQLite вручную запущенного стенда сверены метаданные восьми прогонов и порядок всех 280 560 событий с `primary.json`, `metrics.json` и отдельными `runs/*/events.json`. Подтверждены CRC, внешние SHA-256, все 128 хешей членов двух ZIP и совпадение восьми файлов артефактов с кодом из событий.
- Во всех четырёх ячейках C для первого выбранного входа исходная находка имеет `NOT_RECHECKED`, а связанный Buggy Recheck и план Replay — `REPRODUCED`. Остальные выбранные входы имеют `NOT_RECHECKED` на момент выбора. Актуальные полная и компактная сводки Recheck совпали с подсчётом по событиям. Архивный полный Reports содержит оба снимка в `reproduction`.
- Для всех восьми ячеек сверены T−G и суммы длительностей фаз. Fixed уложился в T−G во всех ячейках, Buggy A — в обеих парах. Измеренное превышение Buggy C на 0,104–0,160 с целиком покрывается очисткой Runner. Архивный код Runner передаёт вложенному Recheck тот же абсолютный дедлайн и ограничивает Evaluator через watchdog. Первичные события подтверждают повторное использование результата в родительской фазе без отдельного запуска или дополнительного бюджета оракула.
- Единственное подтверждённое падение на Fixed в reservations A/Full — `47-case-sensitive-key`. При запасе `{"A": 3, "a": 1}` и списаниях `[("a", 1), ("A", 2)]` результат по исходному Fixed — `{"A": 1, "a": 0}`. Оракул `o47` ожидает `A=2`. Архивное 1/1/1 сохранено.
- При перенаправленном выводе в cp1252 архивный скрипт reservations падал с `UnicodeEncodeError`. Новые экспорты используют JSON с ASCII-экранированием Unicode. Регрессионный тест воспроизвёл прежнее падение и прошёл после исправления. Прошёл 41 целевой модульный тест для анализа, Reports, ZIP и Runner.

Первичные материалы сохранены. Аудит выполнен по существующим данным, без новых экспериментальных запусков. Формальный допуск [#44](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/44) остаётся открытым. [Идентификаторы сессий, замеры и SHA-256 ZIP](docs/generation-4-manual-scientific.md#результаты-ручных-прогонов-44)

### Итоговая техническая регрессия scientific-generation-4-v1 #57

Контрольный коммит `3e98e630f868c32b2c97dcaab20c068f3827eaa8` проверен из отдельного checkout в Compose-проекте `benchmark-scientific-57`. Собраны frontend (TypeScript/Vite), Web и Runner. Прошли 155 unit-тестов и 12 проверок корпуса в контейнере без сети. Синтетическая матрица анализатора #56 охватила 360 плановых наблюдений, пропуски и дубликаты, UNKNOWN, нулевую F, расходящиеся решения H1/H2, воспроизводимость CSV/JSON и исключение Mock, пилотных, технических и несовместимых строк.

- **Web, Worker, Runner и очередь.** Через публичный API завершились восемь независимых Mock-прогонов A/C × Full/Short × 2 с отдельными сессиями генерации и корректными требованиями. В очереди научного профиля Full отдельно сверены индексы и seed повторов. Для технических Mock A/C в научном профиле проверены T=120 и независимые остатки T−G. В API научная конфигурация с Short для синтетической пары отклоняется. Полная матрица этого профиля проверена в анализаторе на синтетической таблице.
- **Recheck, Replay и классификация.** `tests.integration_scientific` подтвердил ранний и поздний Recheck A на обеих ревизиях, ранний Recheck C в Search и Exploration, до пяти входов Replay на свойство, приоритет подтверждённых находок и строгий Recheck Replay перед Exploration. Mock A/C дал D/F/F_all 0/0/0 и 1/0/0. При исполнении сохранённых Full-артефактов `intervals` получены 1/0/0 и 1/0/UNKNOWN. На `reservations` проверена атрибуция явно обработанного исключения цели и сохранение UNKNOWN при недостаточных свидетельствах для исключений цели, оракула, предусловия и зависимости. Это технические результаты.
- **Отмена, восстановление и экспорт.** В научном Mock C отмена сохранила записанные находки и оставила следующий повтор отменённым до запуска. Сверены продолжение SSE с сохранённого курсора, UNKNOWN, промежуточный ZIP и автономный пересчёт. Дополнительно прошли `tests.integration_cancellation`, `tests.integration_reporting` и `tests.integration_quota` с девятью контролируемыми записями. После перезапуска только тестовых Web и Runner совпали первичные события завершённой научной Mock-сессии, курсоры Monitor/SSE, метрики, хеши членов ZIP и автономный пересчёт. В Edge проверены Live Monitor, описательные Reports с F_all и охватом Replay, ссылка на ZIP.
- **Исторические свидетельства и корпус.** Подтверждены SHA-256 архива v0.1 и 52 файлов. Пять ZIP пересчитаны автономно и сверены по метрикам с текущим Reports, включая protocol-v2, generation-3, legacy Ollama и технический generation-4. Для `restart-partial.zip` проверена целостность CRC. Каталог валидируется, научная группа пуста.
- **Блокировка.** Codex и Ollama в научном профиле получили HTTP 422 для профилей experiment, pilot и technical без создания заданий. Публичный запуск архивной научной пары получил HTTP 403. В изолированном стеке недоступные провайдеры отклоняются до постановки в очередь, Mock работает независимо. [#34](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/34) и [#44](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/44) остаются открытыми.

Дефектов продукта, требующих исправления, не обнаружено. Реальные генерации, независимый допуск #44, нагрузочные замеры и аварийные остановки #51 не выполнялись. Контролируемый перезапуск проверял сохранность завершённой сессии, а восстановление прерванных состояний покрыто модульными тестами и прежними свидетельствами. [Дочерняя задача #57](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/57) · [Базовая регрессия #51](#итоговая-техническая-регрессия-51)

### Итог технического подбора Ollama #53

Испытаны семь конфигураций на RTX 2060 6 ГиБ с Ollama 0.40.21, `checks-4` и бюджетом T=120 с. Сравнение `universal-4` и `universal-4-compact-1` проведено на независимом прогретом контексте. Подбор завершён с отрицательным результатом в испытанных условиях. Единственный принятый валидатором набор в изолированном Runner дал 16 технических ошибок и ноль исполненных оракулов.

Сохранены профиль `ollama-technical-4`, локальные модели и кэш, команды воспроизведения, сырые ответы и контрольные суммы. Основным кандидатом для научного эксперимента остаётся Codex. Последняя регрессия прошла 136 модульных тестов. [Итоговый отчёт](checks/ollama-generation-4/report.md) · [#53](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/53)

### Итоговая техническая регрессия #51

Контрольный коммит `bf5361aac0732f7f6aad04395c38aedbfc0842ac` проверен в отдельном Compose-проекте. Собрались frontend (TypeScript и Vite), Web, Runner и образ инструмента Codex. Python Gateway скомпилирован, пройдены 12 тестов Gateway и проверка выпуска и обновления сертификата. Прошли 134 теста основного набора на Python 3.12 с Hypothesis, 12 тестов корпуса, проверки квот Node и конфигурации Compose, 8 тестов API и 7 тестов Runner. Пройдены сквозные сценарии очереди и отмены, типизированного транспорта и экспорта, а также браузерные проверки Mock, истории, отчётов, SSE, квоты, отмены, диагностики и статусов провайдеров.

В режиме Mock A получил D=0/F=0, C получил D=1/F=0. C выполнил 10 004 проверки Search и 10 004 проверки Exploration. Для C сверены 20 127 первичных событий в API, SSE, постраничном журнале и ZIP. Отмена сохранила находки, SSE продолжился с сохранённого курсора. После перезапуска выделенного Web и Runner события исходной сессии совпали с ZIP. Компактный Reports на сохранённой сессии #43 сохранил метрики и занял 21 835 байт в HTTP против 53 272 169 байт полного ответа. Все 37 779 архивных событий сохранились при экспорте. Контрольные суммы членов ZIP и автономный пересчёт совпали. Сверены сохранённые результаты #43 и #47, SHA-256 всех 52 файлов v0.1 и четыре исторических офлайн-пересчёта. Нагрузочные замеры и сценарии SIGKILL использованы из прежних проверок. [Нагрузка и гарантии записи](docs/generation-4-load.md) · [Журнал Runner](docs/generation-4-observation-delivery.md)

Матрица провайдеров прошла для Mock, Ollama с закреплённой моделью только на readiness и тестового HTTPS Gateway. Проверены независимость запуска, остановка Gateway, ошибки авторизации и TLS, отсутствие модели и отказ без создания сессии. Активный выбор в UI и API ограничен A/C, B и передача раннего Recheck с приоритетным Replay отклоняются API во всех профилях. Технические и Mock-данные отделены от научных агрегатов. Для автоматической научной выборки используется фильтр корпуса и метаданных из #50, отдельный от исторических меток Reports. Синтетическая пара и пилот BugsInPy воспроизвели Buggy FAIL и Fixed PASS с совпадающими публичными сигнатурами. Статистика #50 проверена на синтетике, научная группа пуста.

Исправлены только проверки, выявленные регрессией. Тест типизированного экспорта читает потоковый ответ ZIP, проверка истории открывает ссылку ZIP сессии в Reports, а Linux-тест сертификата закреплён с LF для Windows checkout. Сценарии с реальными генерациями и #44 исключены из прогона. До научного эксперимента остаются согласование #32, утверждение корпуса #34 и отдельный технический допуск #44 после прежней неполной доставки при насыщении Search. При аварийной остановке гарантируется сохранение записанного префикса, а статистические варианты и правила H1/H2 остаются предварительными. [История живого допуска](docs/generation-4-live-admission.md) · [Предварительный анализ](docs/ac-analysis.md)

### Техническая приёмка #46

Техническая приёмка завершена на Runner `fb1ba74b4a40643e526cb12eaf9c5e3154647cb0`. Исправлены абсолютный дедлайн вложенного Recheck, обработка ошибки запуска и повторная подача фаз с хешем до #46. Пройдены 3 новые регрессии Runner и 6 тестов execution-4. Независимый пересчёт совпал для 10 завершённых прогонов, включая 8 архивных. Архивная сверка охватила 809 попыток Fixed Replay, 265 166 наблюдений и 57 122 уникальные находки. В четырёх архивных парах D изменилось с UNKNOWN на 1, F остался UNKNOWN из-за неполного Replay. Историческая серия и настройки научного протокола сохранены. [Первичные данные, агрегаты и повторение сверки](docs/generation-4-early-recheck.md#итоговая-техническая-приёмка)

### Исходная проверка #46

Контрольный коммит `7b0f12c06eaacd55254899ddf4d19132c667d1f4`. Проверены сохранённые данные 18 прогонов без новых прогонов и модельных запросов. Совпали SHA-256 двух SQLite и агрегатов, последовательности, цепочки и хеши сводок 26 фаз, статусы подтверждений, 288 927 наблюдений и 52 477 уникальных находок. Ранний Recheck записан после соответствующей находки. В семи фазах после подтверждения сохранились последующие проверки Search или Exploration. Recheck и исходная фаза используют разные контейнеры с прежними ограничениями, включая отключённую сеть, read-only rootfs и непривилегированного пользователя. [Сравнение и агрегаты](docs/generation-4-early-recheck.md)

По первичным событиям восьми крайних прогонов независимо пересчитаны D/F/UNKNOWN. Сверен фактический префикс Fixed Replay с устойчивым порядком по подтверждению на Buggy и порядку обнаружения, а остаток учтён как NOT_RUN. Для десяти прогонов основной серии SQLite содержит наблюдения Search и итоговые снимки D/F, но не содержит первичных результатов Fixed Replay. Агрегаты не позволяют независимо подтвердить индивидуальные Replay, их порядок и итоговые D/F для этой серии. Главную серию следует сначала попытаться восстановить из сохранённых первичных материалов.

Единственный пропуск среди 31 целевого теста — `test_search_and_exploration_continue_after_failure_and_property_fault`. Его условие пропуска требует Hypothesis, отсутствующий в Runner-образе. Тест отдельно прошёл за 17,246 с в локальном образе `compare-v01-evaluation:generation-4-journal-fixed` без сети. С учётом уже сохранённого результата целевой набор прошёл 31/31. Исторический классификатор и анализатор `execution-4`, архивы и настройки научных профилей не изменились в проверяемом diff. Схема штатного Runner отвергла технический параметр, штатные вызовы из Web его не передают.

Целевое ревью оставило #46 открытой:

- При вложенном Recheck остаток бюджета преобразуется в дедлайн заново после подготовки Evaluator. Если собственный бюджет исходной фазы строже внешнего `observation_deadline`, Recheck получает более поздний дедлайн. Передать фактический абсолютный дедлайн исходной фазы. [Runner](runner/service.py)
- Ошибка создания контейнера Recheck выходит из обработчика результатов, прерывает Search при оставшемся времени и маркируется как `OBSERVATION_JOURNAL_ERROR`. Для ошибки запуска сохранить исход Recheck и возобновить Search при наличии времени. [Runner](runner/service.py)
- Воспроизведён конфликт повторной подачи обычной фазы из журнала до #46. Новое поле `execution_order:null` меняет хеш того же запроса и ведёт к HTTP 409. Нужна совместимость с прежним хешем без технического параметра. [Runner](runner/service.py)
- Для Fixed метрика первого подтверждения смешивает отсчёт от запуска Exploration у раннего Recheck с отсчётом от первого Fixed Replay у позднего. Эти времена пригодны для сравнения после приведения к одной точке отсчёта. [Клиент сравнения](checks/generation-4-admission/compare-recheck.py)

- В штатном C первый F=1 checkpoint теперь публикуется после обработки всех кандидатов Fixed Exploration, поскольку confirmations вычисляется целиком. Частичный пересчёт восстанавливает F=1 из события Recheck, но момент публикации checkpoint изменился. [Исполнение](app/versioned_run.py)

Предложение отдельной исследовательской Issue для #32 — сравнить полный Replay с лимитами 1, 3, 5 и 10 уникальных контрпримеров на свойство. Сохранять все первичные находки и для каждой записывать решение о включении. Фиксировать детерминированный отбор до первого вызова Fixed, отдавая приоритет строго подтверждённым на Buggy и используя порядок обнаружения внутри групп. Оценивать представительность по свойствам, долю воспроизведённых находок, время для Exploration и расхождения D/F/UNKNOWN с полным Replay при одинаковом T−G. Лимит сужает наблюдение F до выбранного Replay и доступной Exploration. При неполном воспроизведении отсутствие подтверждённых падений Fixed оставляет F=UNKNOWN по действующим правилам. Подтверждённое падение по-прежнему даёт F=1. Решение о научном применении остаётся в #32.

### Предыдущие этапы

В [#43](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/43) устранён обрыв SSE при конкурентном чтении SQLite Worker. Подтверждены сохранность журнала при отмене и жёстких остановках, два архивных прогона `reservations C`, офлайн-пересчёт и проверка провайдеров на фикстурах. Замерены ресурсы и стоимость строгих фаз в T−G. [Отчёт и SHA-256](docs/generation-4-load.md)

В [#42](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/42) Search и Exploration переведены на постоянный журнал. Подтверждены восстановление после жёстких остановок и полная доставка обеих ячеек intervals C на опубликованной сборке. Сохранены агрегаты и контрольные суммы. [Свидетельства и границы проверки](docs/generation-4-observation-delivery.md)

Активный объём исследования ограничен A и C. При 30 дефектах, двух вариантах требований и трёх повторах предварительная матрица содержит 360 прогонов и 360 модельных запросов. Исторический план v0.1 сохранён в стабильной ветке. [Протокол и вопросы #32](docs/experiment-decisions.md)

Подготовлены четыре независимые пары, проверены 16 ячеек с контролируемыми ответами, TLS и точная модель. После обрыва, тайм-аута и физической остановки Worker сохраняются доступные первичные данные. Реальная техническая серия зафиксировала тайм-аут доставки на большой нагрузке Search. Обязательный критерий целостности не пройден, независимый контроль не запускался. Восемь реальных ответов, артефакты и полученные события сохранены в двух ZIP с SHA-256. [Реальный технический допуск](docs/generation-4-live-admission.md) · [Порядок продолжения](HANDOFF.md)

Продолжение от `9679dc8`: записываются первичные результаты Search/Exploration, ограничена очередь Runner, начальная выдача Live Monitor ограничена последними событиями и актуальным прогрессом свойств. Сравнение расписаний сохраняет порции по 32 в кандидате допуска. Ранний Recheck проверен отдельным техническим прототипом. [Замеры и ограничения](docs/generation-4-continuation.md)

Повторная синтетика подтвердила строгий Replay, выполнение A/C на границе 64 КиБ, воспроизводимость порций Hypothesis и курсор SSE до 100 000 событий. Исправлен вывод нулевых метрик при технической ошибке перед тайм-аутом. Контрольные задания независимо сверены с Full и Fixed, границы Short записаны отдельно. [Повторные проверки](docs/generation-4-followup.md) · [Критерии допуска](docs/generation-4-admission.md)

Ветка `generation-4` отделена от кандидата #31. [#37 и дочерние задачи](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/37) фиксируют контракт, накопительный поиск, Replay, отчёты, изоляцию и допуск. Сквозная синтетика прошла с 100 случаями A на версию, тремя уникальными находками C и 10 004 вызовами на Search и Exploration. Прототип нескольких процессов в одном контейнере сохранил общее файловое состояние, поэтому Replay/Recheck использует строгий режим. Статус открытых критериев и замеры в [отчёте проверок](docs/generation-4-checks.md). Живых запросов не было.

## Завершение #30 и передача #31

Кандидат `ef072f672bd44ebd7f55bce024f77e1e0ce38e4b` прошёл 15/15 шагов Mock, 90/90 unit, защищённый WSL2, Replay, восстановление и экспорт. Все 52 файла архива сверены, четыре исторических ZIP пересчитаны без сети. Новых модельных генераций не было. Исправления проверок включены в ветку. Точный SHA коммита передачи записан в #31. Следующий этап — переносимость и физическая перезагрузка по #31, далее итоговое решение #16. [Отчёт](checks/acceptance/final-local-30.md) · [Инструкция](docs/second-machine-acceptance.md)

## Инвентаризация на момент паузы

Состояние интеграции подтверждено на первом Windows/Docker Desktop/Ubuntu WSL2 ПК. Реализованы выбор провайдера и Full/Short, пакетный A, гибридный C, изолированный Runner, типизированный Replay, очередь с независимыми seed, REST/SSE, восстановление, отмена, обработка квот, история, отчёт D/F/UNKNOWN и воспроизводимый ZIP. Mock и Ollama сохранены, Codex generation-3 прошёл допуск. B в интерфейсе недоступен. Архитектура и ограничения в [HANDOFF](HANDOFF.md) и [плане v0.1](docs/v0.1-delivery.md).

### Проверки этой сессии

- 90 Python unit, 10 WSL2 gateway, 2 Node quota, TypeScript/Vite, браузерный сценарий с имитированным входом Codex и переключением Mock прошли. Gateway suite выдал ResourceWarning о тестовом HTTP 409, итог 10/10.
- Синтетические проверки типизированного Runner и экспорта прошли. Подтверждены несколько ранних находок, принудительный тайм-аут, исходные типы и точный Replay. Четыре ZIP пересчитаны без сети и запуска сохранённых тестов: текущий BugsInPy, generation-2 BugsInPy, архивный Ollama и сохранённая отчётная сессия. Контрольные суммы 52 файлов сверены. Ollama healthcheck подтвердил сохранённый digest без генерации.
- Новых LLM-генераций, научной серии, модели или настроек в этой сессии не меняли. Полная повторная матрица на точном финальном коммите остаётся в #30. Вторая машина и физическая перезагрузка остаются в #31. Подтверждённое историческое поведение не заменяет эти ворота.

### Аудит задач GitHub

Проверены задачи #1–#29, включая описания, комментарии, состояния, метки, milestone, нативные родительские связи и блокировки. Исторические закрытия сохранены. Действуют следующие статусы.

| Задачи | Решение и свидетельство |
|---|---|
| #1 | Открытая зонтичная спецификация v0.1. Следующий инженерный шаг #31, итоговая приёмка #16 |
| #2–#8 | Исторические закрытия по WSL2, оригинальной паре, A/очереди, C/Search/Replay/Exploration сохранены |
| #9 | Закрыта. Свежий официальный вход через UI, защищённый WSL2, закреплённая модель и живой App Server. Переносимость выделена в #31 |
| #10–#15 | Исторические закрытия по квотам, восстановлению, отмене, SSE, истории и экспорту подтверждены сохранёнными отчётами |
| #16 | Открыта до #31, финального сверения критериев, разрешения на выпуск и решения по переносимости Codex. Подготовка выпуска относится к v0.1 |
| #17–#20 | Исторический пилот Ollama, адаптер, UI и миграция Compose сохранены. Этот допуск транспорта не означает допуск поздней конфигурации для исследования |
| #21–#24 | Закрыты. Универсальный набор A, C/Replay, счётчики и раздельный отчёт, материализованные seed и синтетическая проверка подтверждены кодом, тестами и первичными записями |
| #25–#26 | Закрыты. Предрегистрация, заморозка технической конфигурации и отдельный сквозной пилот выполнены |
| #27 | Исследование закрыто с отрицательным исходом. 20 запросов, 0/5 конфигураций, подбор остановлен |
| #28–#29 | Закрыты. Типизированный generation-3, 4/4 на техническом наборе, 6/8 на независимом контроле и отдельный BugsInPy ZIP. Нативная зависимость #28 от #29 отражает итоговый путь |
| #30 | Завершена. 15 шагов Mock, 90 unit и архивы подтверждены в отчёте. |
| #31 | Следующая задача v0.1. Чистый второй физический ПК, переносимость и физическая перезагрузка. |
| #32 | После v0.1 по тематике НИР, может согласовываться параллельно приёмке. Требуется пользователь и научный руководитель |
| #33 | B без LLM, зависимость от #32 и #16 |
| #34 | Корпус около 30 дефектов, зависимость от #32 |
| #35 | Основной эксперимент и первичные данные, зависимости #16, #32, #33, #34 |
| #36 | Парный анализ D/F и H1/H2, зависимости #32 и #35 |

Milestone v0.1 остаётся открытым. Научные задачи #32–#36 за пределами релизного milestone. Список критериев и их нативные связи доступны в [GitHub Issues](https://github.com/byrybdyk/Compare-auto-generated-tests/issues).

### Подтверждённое и открытое

- [Архив и процедура восстановления](checks/evidence/README.md) сохраняют отрицательные и положительные данные. [Пилот generation-3](docs/codex-typed-admission.md) использует 4/4, 6/8 и отдельный BugsInPy. D/F по ячейкам — A/Full 1/1, A/Short UNKNOWN/1, C/Full 1/0, C/Short 0/1. Технические серии и Mock исключены из основного исследования.
- Конфигурация относится к техническому кандидату. Исчерпание реальной квоты ChatGPT не наблюдалось в сохранённых проверках, проверены контролируемые сценарии. Windows/Docker Desktop не дал строгий рантайм Codex напрямую, действующий путь использует WSL2. Первый CUDA/JIT запуск на чистом кэше дорогой; отдельная подготовка и её время фиксируются без изменения T. Известные исключения и ложные падения в последнем пилоте остаются в истории.
- Временные границы v0.1 — одна пара BugsInPy, фиксированный профиль локальной машины с E:, последовательная очередь, B отсутствует, научная статистика и bootstrap отсутствуют. Упаковка/полное восстановление живой SQLite истории отдельно от экспортированных сессий остаются на первом ПК. В Git есть воспроизводимые первичные архивы, локальные credential/runtime artifacts исключены.
- Руководитель согласует источник оракулов B, машиночитаемые требования, состав корпуса и классы, бюджеты и число повторов для основного исследования, политику квот, перенос, D/F/UNKNOWN, статистические интервалы, H1/H2 и чувствительность. Эти вопросы предварительны. [Методология](docs/experiment-decisions.md) · [#32](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/32)

## История этапов

Записи ниже отражают состояние на дату соответствующей проверки. Для возобновления используйте инвентаризацию и HANDOFF выше.

**#29.** Типизированный generation-3 проверен автоматическими тестами. Codex gpt-6.2-sol прошёл повторный технический набор 4/4 и контроль 6/8. Отдельный BugsInPy завершён на четырёх ячейках с проверенным ZIP. Свежий вход через UI завершён отдельно. [Отчёт](docs/codex-typed-admission.md).

**Исторический результат generation-2.** Вход в Codex через UI завершён. Технический пилот gpt-6.2-sol при T=120 с дал 2 из 4 допущенных артефактов. Контроль и новый BugsInPy остаются за порогом допуска. [Отчёт](docs/codex-admission-result.md).

## Текущая последовательность допуска

Технический подбор Ollama завершён с результатом **0 из 5** при T=120 с. Контроль и новый пилот BugsInPy для Ollama не запускались. Сохраняются контейнер, модели, параметры и история. Codex App Server в WSL2 с `gpt-6.2-sol` возвращён как кандидат для основного эксперимента. Последовательность допуска начинается со свежего официального входа через UI в #9 и продолжается синтетическим пилотом, независимым контролем и отдельным пилотом BugsInPy при положительном контроле. [ADR0009](docs/adr/0009-codex-candidate.md).

## #26–#28 Local Ollama configuration admission

Pre-registered separate tuning and control fixtures, fixed acceptance thresholds
and a sequential measurement plan at T=120 s. The harness keeps raw requests,
streamed responses, phase outcomes and host/container resource samples separate
for every model digest and context/output configuration.
Five configurations and 20 requests completed tuning without admission.
The reserved control set and new BugsInPy pilot were not run.
[Decision and criteria](docs/adr/0008-local-ollama-configuration-pilot.md).
[Technical evidence](checks/ollama-config/report.md).

## #26–#28 Local Ollama configuration admission

Pre-registered separate tuning and control fixtures, fixed acceptance thresholds
and a sequential measurement plan at T=120 s. The harness keeps raw requests,
streamed responses, phase outcomes and host/container resource samples separate
for every model digest and context/output configuration.
Five configurations and 20 requests completed tuning without admission.
The reserved control set and new BugsInPy pilot were not run.
[Decision and criteria](docs/adr/0008-local-ollama-configuration-pilot.md).
[Technical evidence](checks/ollama-config/report.md).

## #21–#25 Experimental generation contract

Added versioned A batches, a common args/kwargs shape for C, immutable Replay,
full request provenance, a precomputed seed schedule, separated execution
counters and classification. Historical reports and exports retain their
protocol version. Independent synthetic acceptance passed on 8/8 runs at
temperature 0.2. The frozen BugsInPy pilot recorded four terminal model errors
and zero substantive checks. The main experiment and release gates are open.
See [ADR0007](docs/adr/0007-versioned-generation-contract.md) and
[acceptance evidence](checks/protocol-v2/report.md).

## #20 Compose GPU Ollama

User-approved deployment change: official0.40.18 Linux/amd64 image pinned by
digest, unprivileged GPU service, E: model/cache persistence, private DNS/API,
health/restart and container cleanup evidence. Provider/prompts/model/options,
Runner/protocol preserved. Historical Windows data retained. Empty-cache request
hit120s; explicit setup129.277s is infrastructure, not experimental G. Prepared
cache8/8 synthetic A/C passed; cold56.49/32.04s, warm1.23–10.12s. Three warm and
three cold cancellations plus1s deadline verified. UI: AFullINVALID_RESULT,
AShortD0/F1, C INCOMPATIBLE/UNKNOWN. 60unit tests and18 regression steps passed;
lifecycle/persistence and independent Mock outage checks passed. Owned native
serve/observer stopped after acceptance; Docker Ollama and saved Codex ready.
[Report](checks/ollama-container/report.md). #16/#9 stay open, no release.

Final restart fault tests additionally verify cancellation across a paused Go
backend and replacement namespace, without model reload/new generation. Same/
too-early instances are rejected; late events cannot bypass cleanup. Final61unit
tests and production cancellation/deadline/Mock boundary rechecks passed.

## #16 local acceptance, external gates open

All 18 automated local steps and 7 pair/recovery/cancellation checks passed.
Actual UI: default A/Full retained INVALID_RESULT (G25.486s, D0/FUNKNOWN), then
12 scheduled independent A/C Full/Short repeats reached the isolated pair.
AShort D0/F1; other conditions INCOMPATIBLE/UNKNOWN; no real C Replay applicable.
Both saved providers are ready. Protected ZIP checks now require and verified
the actual credential; earlier conditional-check flag limitation is documented.
[Evidence](checks/acceptance/report.md). #16 remains OPEN for second-computer
Ollama/Codex portability; #9 remains OPEN for fresh official UI login.
No main merge, public release or claim of host-reboot verification.

## #15 descriptive reports and standalone ZIP

Equal-defect aggregation, independent D/F coverage, UNKNOWN bounds, N/A and
cancelled-session denominators are implemented. Mock is excluded from scientific
groups; cancelled results remain intermediate. ZIP format 2 contains primary
events/artifacts, CSV, pinned pair/provider metadata, hashes and standard-library
offline recomputation. 58 unit tests, actual ZIP/API and browser checks passed;
earlier real Ollama D/F and G were preserved. Two-axis review passed. See
[acceptance](checks/reporting/report.md). Next: local #16 acceptance; portability
and fresh Codex UI login remain open.

## #13 Live Monitor recovery

Snapshots include persisted event IDs and cursor; SSE resumes after that cursor
or Last-Event-ID. UI rebuilds after disconnect and deduplicates by ID. Actual
API/browser tests cover the handoff race, reset, duplicate delivery, reload and
closed-tab independence. Two-axis review passed. See [report](checks/live/report.md).
Next: #15 and local #16 checks; fresh Codex UI login/second computer remain open.

## #12 session cancellation

Durable whole-session cancellation stops generation, owned Runner work and
queued runs, preserves known outcomes and partial ZIPs, and survives SIGKILL.
Terminal statuses are separate from D/F; unstarted runs are excluded and zero
started is N/A. Native cold cancellation requires correlated official abort
and fresh read-only Windows process evidence; warm cancellation uses a bounded
slot probe. Ambiguous cleanup stays pending. 53 unit tests, 9 gateway tests,
API phase boundaries, browser and real Ollama checks passed. See
[acceptance](checks/cancellation/report.md). Next: #13, then #15/#16.

## #11 crash recovery

WAITING/PAUSED state survives restart; interrupted RUNNING work gets no
fresh T and is closed with preserved outcomes after scoped resource cleanup.
Durable phase/outcome checkpoints and Codex process-finish reconciliation
implemented. Actual crash/restart and integration checks passed; 44 app
unit tests and 7 gateway contracts passed. See
[recovery report](checks/recovery/report.md). Next: #12, #13, then #15/#16.

## #10 controlled quota and provider errors

Durable global queue pause/backoff, same-run clean attempts and partial
diagnostics implemented. Only confirmed quota resets G; explicit nonquota
resume preserves accumulated generation and remaining execution budgets.
Mock/API/Edge acceptance and 39 unit tests passed. See
[quota report](checks/quota/report.md). Next: #11 restart recovery.

## #19 UI and provenance

Native Ollama UI, server-owned immutable provenance, prompt/implementation
hashes, observed runtime model/context/GPU bytes and active generation
cancellation implemented. Real Edge A/C Full/Short with schema2 reached
the existing isolated Runner. A Short D=0/F=1; other final runs were
INCOMPATIBLE/UNKNOWN, a retained generation-quality limitation. Earlier
rejected artifacts remain separate. Actual unavailable-service UI and
independent Mock passed; Codex readiness preserved. See
[UI report](checks/ollama/ui-report.md). Next graph task: #10.

## #18 native provider adapter

Implemented the pinned Ollama client and common Mock/Codex boundary.
37 unit tests, TypeScript/Vite build and real synthetic A/C/cancellation
passed. Reviews fixed socket cancellation, readiness deadlines and typed
truncated HTTP handling. See [adapter report](checks/ollama/adapter-report.md).
Next: #19 UI, immutable provenance and real isolated A/C acceptance.

## #17 Ollama technical pilot — 2026-11-28

Official portable Ollama 0.40.18 verified by SHA-256 and Authenticode.
Both Qwen models installed on E:\Ollama\models through OLLAMA_MODELS.
16 ordinary synthetic requests and 12 cancellation probes recorded.
Selected qwen2.5-coder:3b Q4_K_M for #18: full GPU placement, 78–102
output tokens/s, peak total VRAM 3887 MiB, active cancellation recovery
under 0.068 s in strengthened probes. Worker loopback route works and
LAN-address access is refused. See [report](checks/ollama/report.md) for
exact digest, settings, comparisons and raw evidence. Schema/syntax
validity does not establish usable CHECK/oracle/strategy artifacts; #18
must enforce that contract. No scientific protocol or Runner changes.
#9 fresh UI authorization and #16 second-machine portability remain open.

## #17 Ollama technical pilot — 2026-11-28

Official portable Ollama 0.40.18 verified by SHA-256 and Authenticode.
Both Qwen models installed on E:\Ollama\models through OLLAMA_MODELS.
16 ordinary synthetic requests and 12 cancellation probes recorded.
Selected qwen2.5-coder:3b Q4_K_M for #18: full GPU placement, 78–102
output tokens/s, peak total VRAM 3887 MiB, active cancellation recovery
under 0.068 s in strengthened probes. Worker loopback route works and
LAN-address access is refused. See [report](checks/ollama/report.md) for
exact digest, settings, comparisons and raw evidence. Schema/syntax
validity does not establish usable CHECK/oracle/strategy artifacts; #18
must enforce that contract. No scientific protocol or Runner changes.
#9 fresh UI authorization and #16 second-machine portability remain open.


## Текущий план v0.1

Ветка integration/v0.1. Ollama запланирована как рекомендуемый локальный провайдер после #17–#19. Mock сохраняется. Codex WSL2 и gpt-6.2-sol сохранены. В #9 остаётся свежий интерактивный вход через UI. Общие задачи #10–#16 могут двигаться после Ollama независимо от #9. Установка Ollama, загрузка моделей, код адаптера и приёмка ещё впереди. Следующая задача — #17. См. [HANDOFF](HANDOFF.md) и [план пилота](docs/ollama-v0.1-plan.md). Записи ниже описывают ход работы на момент соответствующей проверки.

Integration branch: integration/v0.1. The main branch has not been merged.

| Issue | Status and evidence | Commits |
| --- | --- | --- |
| #2 | Offline Docker handshake and clean account gate passed on Codex 0.163.0. Official ChatGPT login in the target container is pending. | ab6611b, 5cc5aff, current checkpoint |
| #3 | Closed. Pin youtube-dl/1. Identical original regression fails on Buggy and passes on Fixed in Docker; both preserve the public interface and serializable inputs. | ab6611b, 5cc5aff |
| #4 | Closed. Fixture, API, browser and Runner isolation checks passed. | 869a7b3, 79338f3 |
| #5 | Closed. Immutable artifact, Buggy/Fixed, reproducibility, D/F and Mock ZIP verified. | 9599400, 8362701 |
| #6 | Closed. Four Full/Short jobs retained order and distinct generator sessions, containers and archives. | bd59d02, 7e965d2 |
| #7 | Closed. Hypothesis streamed counterexamples before termination, including during timeout. Replay reused the same checksum and arguments. | eda2a04, 415a2d6 |
| #8 | Closed. Remaining/no remaining budget, skipped Replay, F=0, F=UNKNOWN and D=1/F=1 verified. | f1e322f, 1877bc1 |
| #14 | Closed. History, copy and submit, old links, input preview, themes and responsive layout verified. | 62d52a2, 5b50a14 |

Latest application verification passed 25 Python unit tests, 7 Runner
integration checks, 7 API checks, Ruff, Compose, TypeScript/Vite and both
Edge browser scenarios. The earlier pilot qualification and the current
offline Codex check also passed. Follow README.md to prepare the pilot
images and start the application locally.

Remaining #2 checks require official ChatGPT authorization, available
model access and an authenticated run in the target Docker environment.
The model, structured output, event stream, interruption, quota behavior
and generator isolation are unverified. No authenticated requests were
made. The offline image reports bundled bubblewrap and declines creation
of helper binaries under its temporary directory.

Next concrete action: complete the official login in the target Docker
environment, then run #2 authenticated admission checks on safe fixtures
without deliberately exhausting a quota. Issues #9-#13, #15 and #16 are
outside the authorized work.

Codex follow-up: the pinned offline image now verifies two distinct empty
ephemeral threads plus the reported read-only and never-approve policies.
Docker verification passed. Runtime isolation and authenticated behavior
remain pending until the official ChatGPT login.

Official ChatGPT device login succeeded after installing the system CA
bundle (5eb594d). The authenticated Docker App Server returned eight model
entries and a rate-limit snapshot and started two empty ephemeral threads.
Selected-model generation, schema, interruption, quota classification and
runtime tool isolation still require verification.

Live #2 check: gpt-6.1-terra passed JSON schema, event and turn interruption
fixtures. The current configuration failed admission on the command fixture:
one command tool invocation was recorded; command exit was 1 and the
canary did not run. The issue is open. Next: identify an official method
to remove tool exposure, then re-run the full isolation fixture set and
verify quota classification without inducing exhaustion.

The required project model is now gpt-6.2-sol with no fallback. Offline
thread settings passed. The authenticated catalogue for App Server 0.163.0
did not contain gpt-6.2-sol. No generation ran in that check. Confirm
availability with a supported Codex client and this account before
repeating the live admission fixtures.

Codex CLI 0.172.0 now advertises the pinned gpt-6.2-sol. Offline and live
Docker verification passed for startup, ChatGPT, catalogue, quota snapshot,
clean threads, JSON schema, events and interruption. The tool isolation
probe still emits a command invocation (failed exit 1, canary absent).
No quota exhaustion was induced. #2 remains open pending a tool-free
configuration and full admission checks.

#2 hardening: shell and executable tools off yielded zero command events
on the harmless probe. Apps, plugins, web search, MCP and delegation were
also restricted in configuration. Empty MCP catalog, live structured
output, streamed events and timed interruption passed on GPT-6.2 Sol.
Two synthetic quota-classification tests passed. Automatic approval review
blocked a combined authenticated access probe because that container
contains the login volume. It was removed without running it. Remaining:
verify runtime isolation of web, agents and protected data in a test
environment whose model-accessible side contains no credentials.

#2 follow-up: offline tool and payload capture passed in Docker with no
volumes or external network. Requests to the localhost fixture declared
no tools, sent no Authorization header and excluded all five synthetic
protected file markers. Both quota tests passed again. The remaining
evidence gap is equivalent runtime coverage on the authenticated ChatGPT
route without exposing credentials to a model-accessible environment.

#2 authenticated configuration verification passed on 0.172.0 and the
pinned GPT-6.2 Sol account. Effective config has web search disabled and
all eight restricted feature flags false; empty MCP, catalogue, quota
snapshot and clean threads passed. The same assertions passed on the
credential-free request fixture. Full live isolation remains unverified.

#2 strict permission-profile check was added and tested without credentials.
The current Docker host reproducibly rejects the user namespace needed by
bubblewrap when App Server starts a restricted thread. Ordinary offline
and quota tests pass. A compatible isolated Linux environment is needed
to verify named-profile enforcement; no container security was relaxed.

#2 strict offline profile passed twice in Ubuntu WSL2 using Node and
Codex from the pinned Docker image. The new run-strict-linux.sh reproduces
the credential-free result. This confirms profile activation in WSL,
while strict Docker Desktop and the full authenticated isolation
acceptance remain unresolved.

## WSL2 admission work

WSL2 was approved as the preferred Generation Service candidate. On the
current machine Ubuntu used kernel 6.18.58.1-microsoft-standard-WSL2 and
bubblewrap 0.11.1. The existing Docker web service, which currently hosts
the Worker, reached a loopback-only HTTPS fixture on WSL through
host.docker.internal. It verified the fixture certificate, received 401
without the synthetic token and 200 with it. This probe does not expose
generation and does not prove LAN reachability restrictions.

Separate official ChatGPT device authorization succeeded inside the
WSL admission wrapper. No Docker token was copied. With the strict named
profile active in two clean ephemeral threads, 0.172.0 selected exactly
gpt-6.2-sol, reported a ten-entry catalog and quota snapshot, returned the
expected structured JSON, emitted item and terminal events, and interrupted
the second turn by timer. The offline strict fixture and both synthetic
quota tests passed again. No quota exhaustion was induced.

The authorized live turns exercised benign output and interruption.
Remaining: demonstrate the full protected-data/tool runtime restrictions,
verify the actual generation interface including denial from outside the
trusted boundary, and perform the second-developer installation check.
Issue #2 remains open and #9 has not started. ADR and spec updates are
deferred to positive local admission as requested.

## WSL Worker gateway verification

The separate admission-only HTTPS gateway bound to 127.0.0.1:18444 on
both Ubuntu WSL and Windows. The actual Docker web/Worker container
validated its pinned certificate and bearer control, saw 401 for missing
authorization and 400 for an attempted model override. Through this same
interface the pinned gpt-6.2-sol strict turn returned the admitted marker
in schema-constrained JSON with incremental events. A second turn
ended interrupted after the Worker used the interrupt endpoint. A
non-listening endpoint returned a bounded client connection error.

The gateway now bounds the startup and execution deadline, TLS handshake,
socket I/O and retained events. Five gateway unit tests cover context,
validation, hung startup and readiness errors. The two synthetic quota
tests now exercise the classifier the gateway uses. The credential-free
filesystem probe read admitted text and denied /auth and an outside file.
Authenticated commands use synthetic context, check for tool events and
scan output for staged protected canaries. A direct live read/web attempt
with the real login directory is not part of this evidence. Interface
startup, authorization and troubleshooting commands are in
checks/codex/README.md. Second-developer portability was added as a
separate unchecked criterion to #16.

Issue #2 remains open until all required local isolation evidence is
verified. #9 and follow-on integration have not started. Test Runner and
the protocol have not changed.

#2 local admission accepted for Ubuntu WSL2 and gpt-6.2-sol. Authorized
strict turns through the Docker Worker HTTPS gateway verified permitted
context, schema result, event stream, interruption, rejection of invalid
and unauthorized requests, and bounded service unavailability. Separate
authorized shell and synthetic file denial probes passed. Exact profile,
empty MCP, disabled web/delegation and credential-free file/network
enforcement checks passed. Both local listeners were loopback-only.
Five gateway unit tests and two shared quota-classifier tests passed.
Portability remains open in #16. Next: begin #9 production Worker provider
integration using the admitted WSL2 contract. No scientific protocol or
Test Runner changes.

## #9 provider integration

#2 closed after local strict WSL2 admission, recorded in a0b7af5. #9
now routes A and C through the authenticated HTTPS Worker client, pins
gpt-6.2-sol, stores generation events, and uses a web-only Compose secret.
A real live API acceptance completed both methods. In the saved local
runs A was Buggy FAIL / Fixed PASS (D=1, F=0); C was Buggy FAIL, Replay
PASS, Exploration FAIL (D=1, F=1). No success metric was assumed.

Browser checks passed for the simulated unauthenticated UI and Mock.
A separate real official App Server device-code request succeeded in a
fresh WSL auth directory without printing the code. End-to-end completion
of a new device login through the application UI still needs a human
to approve the code. Existing saved authorization stayed untouched.
Review hardened cold startup and deadlines and added code expiry recovery.
#9 remains open pending that verification. Remaining issues depend on #9.
