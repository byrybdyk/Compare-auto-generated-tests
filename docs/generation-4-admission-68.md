# Подготовка повторного технического допуска #68

Кандидат `generation-4` — `dcc66549e651d7b166e7d7aea4c7b0193c0b1fcc`. Регрессия выполнена на `ff26b07507a0a9fcc5d0acb870cdcde28beeb18b`. Между этими SHA изменены только документы. Ни одна новая ячейка с модельной генерацией не выполнена. Для допуска A/v1 + C/v2 нужны поддерживаемый защищённый маршрут, разрешение владельца на реальные запросы и независимая оценка новых результатов. [#68](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/68) · [Регрессия #67](generation-4-regression-67.md)

## Параметры кандидата

| Серия | Пары в порядке запуска | Master seed | Запросы |
|---|---|---:|---:|
| Техническая | `intervals`, `reservations` | 63041 | 8 |
| Независимый контроль | `route_weight`, `journal` | 52187 | 8 |

На каждой паре одна последовательность `A/Full`, `A/Short`, `C/Full`, `C/Short`, один повтор и не более одного фактического запроса модели на ячейку. Seed управляет планированием и исполнением, seed сэмплирования Codex не задан. Порядок исполнения A — `scientific-generation-4-v1`, C — `scientific-generation-4-v2`. `generation_profile=technical`. Протокол `generation-4`, промпты `universal-4`, артефакт `checks-4` до 65 536 байт UTF-8. Лимиты Gateway — 32 768 байт на запрос и 262 144 байта на события. `candidate-configuration.json` фиксирует входы и контракты #44. Его `execution-4` и параметры расписания описывают исходный кандидат #44. [Конфигурация и хеши промптов и схем](../checks/generation-4-admission/candidate-configuration.json) · [Хеши четырёх фикстур](../checks/generation-4-admission/sha256.json)

`T=120 с` на ячейку. `G` учитывает суммарное время всех попыток генерации ячейки. Buggy и Fixed получают независимые остатки `T−G`, которые не переносятся между ревизиями. Замороженный верхний предел измеряемого времени для 16 ячеек — 3 840 с до вычета суммарного G и без подготовки, ожидания квоты и аварийной уборки. Codex CLI 0.172.0, `gpt-6.2-sol`, строгий App Server в Ubuntu WSL2. Python Evaluator 3.7.17, Hypothesis 6.79.4, `generate` без базы и внутреннего дедлайна, до 32 примеров в порции и 10 000 на свойство отдельно в Search и Exploration. Строгий Recheck, максимум пять уникальных типизированных входов на свойство в Fixed Replay, приоритет строго воспроизведённых находок Buggy, далее порядок обнаружения. В C/v2 ранняя перепроверка ведётся по свойствам. Replay и обязательный Recheck предшествуют Exploration. Exploration использует остаток бюджета Fixed без принудительного резерва. При прерывании Replay или обязательной перепроверки Exploration пропускается, а хвост плана сохраняется. [Решения по профилям](experiment-decisions.md#экспериментальный-профиль-c-scientific-generation-4-v2) · [Границы допуска](generation-4-admission.md)

### Паспорт исходников и среды

SHA-256 рассчитаны для байтов Git-объектов кандидата. SHA-256 фикстуры в ZIP проверяется по манифесту самого ZIP. Экспорт сериализует тот же JSON заново, поэтому при сверке с замороженной фикстурой сопоставляются все поля JSON и отдельно SHA-256 файла из Git.

| Путь | SHA-256 |
|---|---|
| `Dockerfile` | `73e788ceaa48b91e713427fb3644b926a66baa71669d61ed4c35e13eb8281a0f` |
| `compose.yaml` | `99774ff73dd9d3d152ecb88136974d6bc043ce905e7dd6e626633d941d781c92` |
| `compose.codex.yaml` | `76487ea4805a41d805cf400a33603aa22c3c72b2e4fe12908de44a351f441824` |
| `compose.manual-scientific.yaml` | `841847f6e77001831ba7e815dc0cc9e33f97ab25b711e31aa296c3386d7a193a` |
| `checks/codex/wsl_admission_gateway.py` | `2fbf118910d0666ee199483d8d887cb64161441c2727a9853477680adb3deba3` |
| `checks/codex/run-wsl-gateway.sh` | `d7f34ad5cda0cae8d66bac3984ff41b30f280ce72693434b60551fc556d48656` |
| `checks/generation-4-admission/candidate-configuration.json` | `3939fe5413bb7a1a8e93698e652a34b49e0ce622e899698b3caf509fcbf71322` |
| `app/web.py` | `3a38e28eeaa4f857f4fe96403a6bcda5f110e792830aaeb1a03bfd5a37f834c2` |
| `app/technical_execution.py` | `64cdf356697a17660ad071591f1dac9a30ef421fb03c21afb21dfdce6186333a` |
| `app/protocol_v2.py` | `6ffc67103e61710d063dca3a9e88873feba8103667feb704c1889851dc98807f` |
| `app/argument_wire.py` | `b41d11f18d1b7e50e96dad0ae01a5718c36d30dcf24c8ece458330123de3e32b` |
| `app/seed_plan.py` | `7c2d4db605b298e8363ebda020b71a1009359978c723cf8f728180464b04aed6` |
| `runner/evaluator_v2.py` | `286d00668dec7d72f12532277a7f05de655c6c7be3849cba1eb6b059f2ce7937` |
| `runner/service.py` | `27c65dc7910172910dccb447c39d0fbf72c99c69abf56a7aed14928c3e4b2bc0` |
| `ui/package-lock.json` | `0c1b6d906869e55d8149b8c60f1f1dfb413c281d7f1392381fbeea36cbf706f4` |

Docker Engine 29.9.1, Compose 5.6.0. Образы регрессии `benchmark-issue67-web` (`sha256:7308a4bff0c17965db01f292fc88f255b36cbde7797f38d9b0159e9d21ab2d80`, Python 3.12.15) и Runner (`sha256:1f95ed5b5cf0a7e70488a151fbaabe972540ab851c0ce4f4fc391d25ac610f04`). В локальном образе `route_weight-fixed` подтверждены Python 3.7.17 и Hypothesis 6.79.4. SHA-256 доступного файла CLI `ad83b94c093f0cdd8176a6bc8005a461bdf23a759863e157d40f562b8a9d664d` совпал с паспортом #44. Перед будущими запросами повторно фиксируются версии и ID фактических образов, SHA-256 Gateway и CLI и результат проверки готовности шлюза. [Паспорт исторического #44](../checks/generation-4-admission/issue-44-runtime.json)

| Локальный образ `compare-v01-evaluation` | ID SHA-256 |
|---|---|
| `typed-fixed` | `b810f57c03309d78b0d66a89854b22fddda58c25c2cf6c669423223f556495f8` |
| `generation-4-intervals-buggy` | `50a17b11bc204e9fa8748bc74dfc10fe3b8f18706b932f186f76096d36627763` |
| `generation-4-intervals-fixed` | `d3dd332647dd0c3c3068af0a4318831b2e874797d6d568901d16cc54befd7aa7` |
| `generation-4-reservations-buggy` | `06e2242911ab7718691fcaa71e4c250d8cfff2435fbc4137c00c099cb8e8b0c9` |
| `generation-4-reservations-fixed` | `8fb12bfcb3d0cb3f3f8eaa27d4f8676b565463b56267f73b079e9376c173a89c` |
| `generation-4-route_weight-buggy` | `97e89ec29aa3ed6cd5d30d335f4ea3144992393a35465a82e863de949c9027fe` |
| `generation-4-route_weight-fixed` | `9ed1182aef4dab15576ac3132f734d96d4c356e0b06e68cf48313e61346e284b` |
| `generation-4-journal-buggy` | `9d78cd07db004b1e7e8862b95772dd6e91ac2ca2b8d5aab750c0f86c0461e873` |
| `generation-4-journal-fixed` | `aee7ad6245434d9ad45db32dcb36a247c2eee4df1f6f55255cf2361fc112d3e0` |

## Офлайн-команды

Выполнять без доступа к провайдерам. Для сопоставления кандидата с проверенной реализацией используйте чистый закреплённый checkout и `git diff --name-only ff26b07507a0a9fcc5d0acb870cdcde28beeb18b dcc66549e651d7b166e7d7aea4c7b0193c0b1fcc`. Хеш отдельного пути можно проверить по точным байтам Git без перекодирования PowerShell.

```powershell
python -c "import hashlib,subprocess,sys; print(hashlib.sha256(subprocess.check_output(['git','show',sys.argv[1]])).hexdigest())" 'dcc66549e651d7b166e7d7aea4c7b0193c0b1fcc:Dockerfile'
$web68 = 'sha256:7308a4bff0c17965db01f292fc88f255b36cbde7797f38d9b0159e9d21ab2d80'
$fixtures68 = (Resolve-Path checks/generation-4-admission).Path
@'
from hashlib import sha256
import json
from pydantic import ValidationError
from app import admission_fixtures as f, protocol_v2 as p, web
from app.codex_provider import MAX_GATEWAY_EVENT_BYTES, MAX_GATEWAY_REQUEST_BYTES

c = json.loads((f.ROOT/'candidate-configuration.json').read_bytes())
assert c['fixtures_sha256'] == json.loads((f.ROOT/'sha256.json').read_bytes())
assert (MAX_GATEWAY_REQUEST_BYTES, MAX_GATEWAY_EVENT_BYTES) == (32768, 262144)
assert p.ACCUMULATED_MAX_ARTIFACT_BYTES == 65536
assert (p.ACCUMULATED_PROTOCOL, p.ACCUMULATED_PROMPT, p.ACCUMULATED_ARTIFACT) == ('generation-4', 'universal-4', 'checks-4')
for method, prompt in p.ACCUMULATED_PROMPTS.items():
    assert sha256(prompt.encode()).hexdigest() == c['prompt_sha256'][method]
    assert p.content_hash(p.response_schema(method, p.ACCUMULATED_ARTIFACT)) == c['canonical_schema_sha256'][method]
for pair, group in f.FIXTURES.items():
    f.load(pair)
    matrix = dict(provider='Codex', defect=pair, generation_profile='technical', budget=120,
                  methods=['A', 'C'], requirements=['Full', 'Short'], master_seed=f.SEEDS[group],
                  queue_order='sequential', repeats=1)
    web.RunSettings(**matrix, execution_order=web.SCIENTIFIC_V1)
    for methods in (['A', 'C'], ['C']):
        try:
            web.RunSettings(**{**matrix, 'methods': methods}, execution_order=web.SCIENTIFIC_V2)
        except ValidationError as error:
            assert error.errors()[0]['msg'] == 'Value error, Generation-4 v2 requires method C in the technical profile'
        else:
            raise AssertionError(f'Codex v2 accepted for {pair}/{methods}')
    print(pair, group, f.SEEDS[group], 'v1 model accepted, v2 admission model rejected for both lists')
'@ | docker run --rm --pull never --network none -i `
    --mount "type=bind,source=$fixtures68,target=/admission,readonly" $web68 python -B -
if ($LASTEXITCODE) { throw 'Offline preflight failed' }
```

Сверка архива требует заранее известного SHA-256. Команда с `--recompute` запускает Python из доверенного ZIP в одноразовом контейнере `--network none`. Сама команда проверяет хеш архива, CRC, точный состав и хеши членов, равенство Reports и метрик при наличии отдельного Reports, равенство первичных событий, артефактов и замороженной фикстуры, покрытие матрицы, бюджет и первичные Replay отдельно от строгих Recheck. Оригиналы подключаются только для чтения. Замените значение `$zip68` на путь к исходному файлу. Для остальных архивов подставьте пару, seed и хеш из таблицы. Для контроля дополнительно подключите сохранённый Reports к `/report.json` в режиме `readonly` и передайте `--report /report.json`.

```powershell
$audit68 = (Resolve-Path checks/generation-4-admission).Path
$zip68 = (Resolve-Path "$env:USERPROFILE/Downloads/26870e12c22f44aca7ee7bd4fe2c10f4.zip").Path
docker run --rm --pull never --network none `
    --mount "type=bind,source=$audit68,target=/audit,readonly" `
    --mount "type=bind,source=$zip68,target=/evidence.zip,readonly" `
    $web68 python -B /audit/reconcile-admission-archive.py /evidence.zip `
    6664e1d0332607c6c845c257256fb064d38ee99286bd3638bbc960b39492cbf9 intervals 63041 --recompute
if ($LASTEXITCODE) { throw 'Archive reconciliation failed' }
```

## Свидетельства и границы

| Проверка | Источник и ожидаемый результат |
|---|---|
| Полная матрица A/v1 + C/v2, Reports, PDF, ZIP и автономный пересчёт | #67, смешанный Mock A/C × Full/Short. В обеих ячейках C совпали пять Replay с планом и порядок перед Exploration. Mock дал ноль реальных запросов. |
| Прерванная запись, SSE, остановка Worker, перезапуск Runner/Web и Gateway | #67, Runner control, `integration_scientific` и `integration_gateway_recovery`. Уцелевшие события и метрики, курсор SSE, Diagnostics и экспорт после перезапуска совпали. При неизвестном статусе диспетчеризации повтор блокировался. |
| Пропуск фаз и дедлайн | В #67 `test_c_scheduling.py` проверил отказ C/v2 от параметров принудительного резерва и порядок строгих Recheck перед Exploration. Та же группа тестов отдельно проверила техническую опцию резерва, включая сохранение пропущенного типизированного входа в плане с `EXPLORATION_RESERVE`. Для новой серии C/v2 фиксировать причину каждого пропуска и остаток бюджета. |
| Изоляция, дедупликация и бюджет | #67, адресная отмена Runner и запреты публичного API. В синтетической очереди 360 уникальных turn при 462 обращениях к заглушке. Суммарное G и независимые T−G сошлись. |
| Неполная доставка | Историческая техническая серия с нарушением целостности и сценарии Mock #67. Нужны признак неполноты в Reports и ZIP, сохранение подтверждённых единиц и UNKNOWN для неподтверждённых нулей при пересчёте. |

Сверка также использует оригинальные ZIP ручной технической серии из локального архива и оригинальные ZIP и Reports контроля из `.scratch/control-44-final/<session-id>/`. По техническим ZIP сверяются встроенные полные метрики и события. Строки контроля с JSON-ошибкой и с повторной локальной попыткой сохраняют исторические метрики. Доказательством числа фактических запросов служат пары Gateway `started`/`completed`, а локальные `request` записываются отдельно и учитываются в G. [Технический аудит #44](generation-4-manual-scientific.md) · [Исторический контроль #44](generation-4-control-decision.md)

| Набор и ID сессии | События / члены манифеста / первичные Replay | SHA-256 исходного ZIP |
|---|---:|---|
| `intervals`, `26870e12c22f44aca7ee7bd4fe2c10f4` | 167 512 / 64 / 50 | `6664e1d0332607c6c845c257256fb064d38ee99286bd3638bbc960b39492cbf9` |
| `reservations`, `5cc3460270424750ad7810c4e6125d4d` | 113 048 / 64 / 50 | `1b1d5561458b7db320b87d19cd0a2e2f597363dab60c8d722ebb01bd8d9d6ba4` |
| `route_weight`, `6b7b1399d38746b289cea30d4d220343` | 118 690 / 63 / 25 | `dc3bc82c75ee676a6a941bae4ce936867a9f34c60970357353fc0b813c8f9e08` |
| `journal`, `ac0b8424bdc94b129e45c0ccb27b35e5` | 60 207 / 64 / 50 | `abdbbc72aeca7f36519de3040f771d551df3694b71f873488273388b2b624faf` |

Сверены 459 457 первичных событий, 255 записей манифестов, 15 артефактов и 175 первичных Replay. Для `journal` отдельно учтены 15 строгих Fixed Recheck. Пересчёт в Docker без сети воспроизвёл `metrics.json` всех четырёх оригинальных ZIP. Два сохранённых полных Reports контроля совпали с архивными полями. У всех 16 исторических ячеек подтверждены T−G, доставка и один фактический запрос. Четыре лишних локальных события `request` относятся к `route_weight`. Пропущенных фаз в этих четырёх архивах нет. Проверка пропущенных фаз опирается на #67.

Отдельно проверен [архив неполной исходной серии `intervals`](../checks/generation-4-admission/evidence/technical/intervals.zip), SHA-256 `e08876dc5b3c89b602e2b525a37160d995c1caecc6f8770c0356ed68af3f0d41`. Сверены 82 894 события и 52 члена манифеста. Пересчёт сохранил `intermediate=true` и две неполные ячейки. Для повторения используйте команду выше с этим архивом и хешем, парой `intervals` и seed 63041. Утилита также проверена на синтетической последовательности C/v2 с ранним Fixed Recheck, пропущенным Replay и изменённым порядком типизированных `kwargs`. Режим `python -O` и неверный внешний SHA-256 были отклонены.

## Критерии и форма независимой рецензии

В каждой серии требуется минимум 6 из 8 исполнимых артефактов, в том числе минимум один в каждой комбинации A/C × Full/Short. Исполнимость означает прохождение схемы и минимум одну содержательную проверку публичной цели на каждой ревизии без блокирующей технической ошибки. Минимум один A исполняет два разных содержательных сценария. Минимум один C исполняет два независимых свойства с двумя допустимыми различными входами на каждое свойство либо с обоснованным одноэлементным доменом по требованиям. Диапазоны 50–100 случаев A и 10–20 свойств C диагностические. Ожидаемые исключения проверяются по типу и условию. Независимость оракула оценивается по выданному Full или Short и фиксируется до агрегирования. D/F/F_all/UNKNOWN остаются наблюдениями.

Обязательны полная доставка наблюдений, изоляция, отдельный T−G для обеих ревизий, отсутствие дополнительного фактического запроса и точное исполнение Replay. Неполную ячейку исключают из числа успешно прошедших. Нарушение целостности или изоляции блокирует допуск. На широкой независимой синтетике проверяют продолжение после FAIL и отсутствие остановки на 100 примерах. Для каждого C с FAIL фиксируют результаты после первого содержательного FAIL, остаток времени и причину остановки. Пороги взяты из #44. Владелец фиксирует их применение к смешанному кандидату до первого запроса, а исторический допуск 7/8 остаётся результатом v1. [Полные критерии](generation-4-admission.md#критерии-оценки-до-первого-запроса)

Рецензент заполняет по одной строке на случай A или свойство C, затем сводку из восьми строк на серию.

| Форма | Поля |
|---|---|
| Решение по случаю или свойству | Серия, пара, ячейка, SHA-256 артефакта, ID, ссылка на выданное требование, типизированный вход или домен, независимое ожидание, результат Buggy и Fixed, зачёт и причина. Для A — дубликат «вход и ожидание». Для C — сгенерированные примеры, уникальные допустимые входы, содержательные вызовы и отказы предусловий. |
| Находка C | ID свойства и находки, исходный типизированный вход, SHA-256 артефакта, строгий Buggy Recheck, позиция в Fixed Replay, итог и строгий Fixed Recheck либо причина отсутствия результата. |
| Сводка ячейки | Session/run ID, профиль и версия, исполнимость, D/F/F_all и причины UNKNOWN, попытки и фактические turn, G и остатки Buggy/Fixed, длительности и очистка, пропущенные фазы, статус доставки, источники доказательств. |
| Решение серии | Рецензент и дата, выполнено из 8, покрытие четырёх комбинаций, счётчики и медиана/диапазон четырёх A, два квалифицирующих свойства C, результат каждого обязательного критерия, решение и ссылки. |

## Условия реального маршрута

На данном SHA прямой вызов `RunSettings` для каждой из четырёх пар отвергает Codex с `scientific-generation-4-v2` и методами `['A','C']` или `['C']`. Полученная ошибка Pydantic — `Value error, Generation-4 v2 requires method C in the technical profile`. HTTP-маршрут дополнительно требует полный список `['A','C']` и `['Full','Short']` для пар допуска. Реализация смешанного запуска в демонстрации привязана к отдельной цели `youtube-dl-1`. Исторические ручные команды #44 и `run-series.py` не реализуют требуемый маршрут. [Валидатор и вход API](../app/web.py)

1. Владелец отдельно подтверждает способ защищённого смешанного запуска на четырёх утверждённых парах, применение порогов и затем разрешает реальные запросы технической серии. Если нужен код маршрута, его реализация и проверка требуют отдельного поручения и новой фиксации SHA. До модельных запросов повторить офлайн-проверку разрешённых входов и отказов, очереди, назначения версии по методу, T−G, изоляции, точного Replay и экспорта. Сохранить паспорт фактической среды и подтвердить, что Fixed и эталоны не попадают в модельный контекст.
2. В утверждённом маршруте отправлять по одной паре. Сразу сохранять ответ с ID сессии и ячеек. При обрыве проверять историю и сверять идентификаторы очереди и Gateway до продолжения. Неопределённый статус диспетчеризации блокирует повтор. После каждой пары сохранить полный Reports, ZIP и внешний SHA-256, данные SSE/SQLite или выгрузку исходных событий, первичные события Gateway/Worker/Runner с идентификаторами попыток, границами фаз, состояниями доставки и бюджетом. Не публиковать секреты и конфигурацию авторизации.
3. Независимый рецензент оценивает восемь технических ячеек. Контроль открывается после документированного положительного решения по технической серии и отдельного разрешения владельца. Тот же процесс применяется к восьми контрольным ячейкам. Результаты контроля исключены из настройки и основной выборки. Допуск стенда не открывает пилот BugsInPy и не разрешает применять A/v1 + C/v2 к H1/H2. [Граница научного фильтра #67](generation-4-regression-67.md#текущая-граница-научного-фильтра)
