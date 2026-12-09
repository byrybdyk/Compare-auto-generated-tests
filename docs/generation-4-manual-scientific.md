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
