# Ручная техническая проверка Codex в #44

Стенд запускает `scientific-generation-4-v1` на технических парах `intervals` и `reservations`. Маршрут требует отдельную конфигурацию Compose, явный заголовок намерения и прежнюю фиксированную матрицу A/C × Full/Short с одним повтором на ячейку, T=120 и master seed 63041. Результаты помечаются как технические. Формальный допуск #44 и заморозка корпуса #34 требуются для основного исследования.

## Подготовка стенда

Из корня репозитория в PowerShell. Команды поднимают изолированные Web с Worker и Runner на `127.0.0.1:18044`, запускают или переиспользуют защищённый WSL Gateway на порту 18444 и проверяют готовность Codex.

    .\checks\codex\start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex -ManualScientific
    $base = 'http://127.0.0.1:18044'
    Invoke-RestMethod "$base/api/providers/codex"

Ожидается `ready: true`, модель `gpt-6.2-sol`. При `AUTH_REQUIRED` откройте [локальный интерфейс](http://127.0.0.1:18044), выберите Codex, выполните вход и повторите проверку готовности. Стенд использует четыре локальных образа с тегами `compare-v01-evaluation:generation-4-<pair>-<revision>`, где ревизия имеет значение `buggy` или `fixed`. На подготовленном ПК эти образы уже есть.

## Отправка одной пары владельцем

Выполните следующий блок только для выбранной пары. POST сразу создаёт очередь из четырёх модельных запросов, по одному на ячейку. Дополнительные попытки возможны при подтверждённой квоте. Чтобы запустить другую пару, дождитесь результата первой и измените `$pair` на `reservations`.

    $pair = 'intervals'
    $body = @{
        provider = 'Codex'
        defect = $pair
        generation_profile = 'technical'
        execution_order = 'scientific-generation-4-v1'
        budget = 120
        methods = @('A', 'C')
        requirements = @('Full', 'Short')
        master_seed = 63041
        queue_order = 'sequential'
        repeats = 1
    } | ConvertTo-Json
    $run = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType 'application/json' `
        -Headers @{ 'X-Benchmark-Intent' = 'generation-4-manual-scientific' } -Body $body
    $session = $run.session_id
    Start-Process "$base/?view=monitor&session=$session&run=$($run.id)"

При потере ответа POST проверьте историю сессий перед повторной отправкой.

## Просмотр свидетельств

    Start-Process "$base/?view=reports&session=$session&run=$($run.id)"
    Invoke-RestMethod "$base/api/sessions/$session/report?compact=true"
    Invoke-WebRequest "$base/api/sessions/$session/export" -OutFile "$pair-$session.zip"

Live Monitor показывает ход фаз и находки. В Reports раскройте прогон, затем разделы с требованиями, тестовым кодом, входами и оракулами, Recheck, Replay и Exploration. D/F/F_all видны в описательной сводке, причины UNKNOWN и охват Replay/Exploration доступны на уровне прогона. Для исходных событий используйте `/api/runs/<run_id>/events`. ZIP сессии содержит входные данные, артефакты, события, `metrics.json` и `recompute.py`. После распаковки команда `python -I recompute.py` пересчитывает метрики по событиям.

## Результаты ручных прогонов #44

Обе технические сессии Codex завершили по четыре ячейки. Идентификаторы сессий совпадают с именами локальных ZIP.

| Пара | Сессия | A/Full | A/Short | C/Full | C/Short |
|---|---|---|---|---|---|
| intervals | `26870e12c22f44aca7ee7bd4fe2c10f4` | 1/0/0 | 1/0/0 | 1/0/UNKNOWN | 1/0/UNKNOWN |
| reservations | `5cc3460270424750ad7810c4e6125d4d` | 1/1/1 | 1/0/0 | 1/0/UNKNOWN | 1/0/UNKNOWN |

Тройки дают архивные D/F/F_all. В четырёх ячейках C все выбранные Fixed Replay завершились (20, 30, 30 и 20 соответственно), а F_all остался UNKNOWN из-за находок Buggy без Fixed PASS.

В reservations A/Full оракул `o47` проверки `47-case-sensitive-key` ожидает остаток `A=2`. При запасе `{"A": 3, "a": 1}` и списании `[("a", 1), ("A", 2)]` корректный результат Fixed — `{"A": 1, "a": 0}`. Fixed Recheck подтвердил срабатывание ошибочного оракула. Артефакт и архивные D/F/F_all сохранены.

### Воспроизводимость

Во всех четырёх ячейках C первичная находка содержит `NOT_RECHECKED` на момент обнаружения. Для того же `counterexample_id` последующее событие Buggy Recheck и первый выбранный вход в плане Replay содержат `REPRODUCED`. Первичный журнал помечает этот снимок как `NOT_RECHECKED at discovery`. Компактный и полный Reports и новый `metrics.json` показывают сводку `runs[].rechecks` по событиям Recheck. Поле `runs[].reproduction` в полном отчёте сохраняет записи в порядке событий, включая исходный снимок. Replay использует статус, известный при построении плана.

### Бюджет Buggy

| Ячейка C | T−G, с | Измерено, с | Разница, с | Очистка Runner, с |
|---|---:|---:|---:|---:|
| intervals / Full | 68,263 | 68,368 | +0,104 | 0,117 |
| intervals / Short | 71,250 | 71,373 | +0,124 | 0,134 |
| reservations / Full | 68,607 | 68,743 | +0,136 | 0,148 |
| reservations / Short | 80,735 | 80,894 | +0,160 | 0,169 |

Ранний Recheck проходит внутри измеренной длительности Search. Основной Evaluator ждёт результат, оба контейнера получают общий абсолютный дедлайн. Worker использует сохранённый результат раннего Recheck без повторного запуска или повторного списания времени. Длительность Search включает создание контейнера и очистку после завершения или тайм-аута. Во всех четырёх ячейках превышение покрывается временем очистки. Внутренний watchdog ограничивает процесс Evaluator общим дедлайном. Запас на доставку журнала действует отдельно от лимита исполнения оракула.

SHA-256 исходных ZIP в порядке таблицы: `6664e1d0332607c6c845c257256fb064d38ee99286bd3638bbc960b39492cbf9`, `1b1d5561458b7db320b87d19cd0a2e2f597363dab60c8d722ebb01bd8d9d6ba4`. Проверены контрольные суммы записей, исходные события, сводки Recheck и совпадение архивных метрик с пересчётом. Новых модельных генераций не было. Формальный допуск #44 остаётся открытым, расширение корпуса #34 приостановлено.

Прошли 36 целевых unit-тестов и сборка UI. Обе сессии повторно экспортированы при проверке на временной SQLite. События и D/F/F_all совпали с исходными ZIP, автономный пересчёт совпал с новым `metrics.json` целиком.
