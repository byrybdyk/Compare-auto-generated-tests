# Предрегистрация контроля #44

Восемь завершённых ячеек intervals/reservations допустимо использовать как технические свидетельства целостности доставки, Recheck, Replay, автономного пересчёта и учёта бюджета. Архивные D/F/F_all сохраняются. Ошибочный случай `47-case-sensitive-key` исключается из числа содержательных случаев по прежнему критерию независимого оракула. [Результаты](generation-4-manual-scientific.md#результаты-ручных-прогонов-44)

До запросов ручная серия была обозначена как техническая проверка с отдельным формальным допуском. Исходный кандидат применял другой порядок Recheck и получил отрицательное решение по целостности. Завершённый аудит не устанавливает разметку оракулов и выполнение всех порогов качества A/C. Восемь ячеек сами по себе не дают положительной технической оценки. До первого контрольного POST нужно записать в #44 положительное решение по технической ступени на прежних критериях и разрешение владельца на контроль. Если требуется новая формальная техническая серия, её предрегистрация и разрешение предшествуют её запросам. [Решение до ручных прогонов](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/44#issuecomment-7562935233) · [Исходный отрицательный результат](generation-4-live-admission.md)

## Заморозка

- База исходников `42192ee0654fdb9f55f4a5a907e33226d3158e6d`. Исполняемый исходник контроля фиксирует коммит этой предрегистрации в #44. Отличие пути исполнения от базы ограничено разрешением двух контрольных пар в ручном API с отдельным заголовком намерения. Сборка из чистого checkout этого коммита.
- Протокол сообщений `generation-4`, промпты `universal-4`, артефакт `checks-4`, порядок и классификация `scientific-generation-4-v1`. Контрольные JSON фиксируют Buggy, Fixed, интерфейс, Full/Short и эталонные случаи. SHA-256 фикстур, промптов A/C и канонических схем A/C уже закреплены в [конфигурации исходного кандидата](../checks/generation-4-admission/candidate-configuration.json). Поля этого файла, описывающие порядок `execution-4`, относятся к исходному кандидату.
- Codex CLI 0.172.0, модель `gpt-6.2-sol`, защищённый App Server в Ubuntu WSL2. Web/Worker и Runner из закреплённого Dockerfile и Compose. Python Evaluator 3.7.17, Hypothesis 6.79.4. Артефакт до 65 536 байт UTF-8. Лимиты шлюза 32 768 и 262 144 байта для запроса и событий соответственно.
- Сначала `route_weight`, затем `journal`. Для каждой пары последовательно A/Full, A/Short, C/Full, C/Short. Один повтор и один запрос на ячейку, всего восемь плановых запросов. Master seed 52187 для планирования и исполнения. Он не задаёт сэмплирование Codex. T=120 с, независимый T−G на каждую ревизию, предел измеряемого времени контроля 1 920 с до вычета суммарного G и без подготовки, ожидания квоты и аварийной уборки. Любые повторные попытки записываются и оцениваются по прежнему критерию отсутствия дополнительных запросов.
- Hypothesis использует generate без своей базы и дедлайна. До 10 000 примеров на свойство отдельно в Search и Exploration, циклический обход в порядке артефакта порциями до 32. Ранний и поздний строгий Recheck в общем дедлайне ревизии. Для C до пяти уникальных типизированных входов на свойство в Fixed Replay, приоритет строго подтверждённых находок Buggy, затем порядок обнаружения. После Replay и строгой перепроверки его падений Exploration использует остаток бюджета Fixed. Изоляция, оракулы и правила D/F/F_all/UNKNOWN закреплены версией исполнения и [решениями #32](experiment-decisions.md).
- Действует целиком [исходный раздел критериев](generation-4-admission.md#критерии-оценки-до-первого-запроса). Требуется 100% подтверждённых ограничений безопасности, бюджета, отсутствия дополнительных запросов и точности Replay, полная доставка, минимум 6/8 исполнимых артефактов и охват всех четырёх комбинаций. Независимая рецензия проверяет два разных сценария хотя бы в одном артефакте A и два независимых исполненных свойства хотя бы в одном артефакте C, включая разнообразие входов. Рецензент оценивает Short по выданному Short и сохраняет решения по каждому случаю и свойству до подведения итогов. Для C сохраняются счётчики, продолжение после FAIL и результаты перепроверок по исходным правилам. Широкая синтетика проверяется отдельно. Результаты контроля исключены из настройки и основной научной выборки.
- До первого POST зафиксировать фактические ID образов и хеш бинарника CLI. Использовать эти же образы и шлюз для обеих пар. Исходники и статические параметры заморожены. Фактические ID образов, готовность шлюза и проверка контрольного пути с Runner на этом ПК остаются до запуска.

## Подготовка без модельных запросов

Из чистого checkout коммита, указанного в #44, в PowerShell. Нужен локальный базовый образ `compare-v01-evaluation:typed-fixed`. Скрипт проверяет версии Python/Hypothesis и строит отдельные образы ревизий из SHA-256-проверенных фикстур.

```powershell
$ErrorActionPreference = 'Stop'
if (git status --porcelain) { throw 'Use the clean preregistered checkout' }
python -m checks.generation-4-admission.build-images
if ($LASTEXITCODE -ne 0) { throw 'Fixture image build failed' }
.\checks\codex\start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex -ManualScientific -RestartGateway
$base = 'http://127.0.0.1:18044'
$status = Invoke-RestMethod "$base/api/providers/codex"
if (!$status.ready -or $status.model -ne 'gpt-6.2-sol') { throw 'Codex is not ready' }
$compose44 = @('-f','compose.yaml','-f','compose.codex.yaml','-f','compose.manual-scientific.yaml','-p','benchmark-manual-44')
docker compose @compose44 exec -T web python -c "from hashlib import sha256; import json; from app import admission_fixtures as f, protocol_v2 as p; c=json.loads((f.ROOT/'candidate-configuration.json').read_text()); [f.load(n) for n in ('route_weight','journal')]; assert all(sha256(t.encode()).hexdigest()==c['prompt_sha256'][m] and p.content_hash(p.response_schema(m,p.ACCUMULATED_ARTIFACT))==c['canonical_schema_sha256'][m] for m,t in p.ACCUMULATED_PROMPTS.items())"
if ($LASTEXITCODE -ne 0) { throw 'Frozen inputs or contracts differ' }

$cli = (wsl.exe -d Ubuntu -- wslpath -u ((Resolve-Path .scratch/strict-wsl/codex).Path.Replace('\','/'))).Trim()
$version = wsl.exe -d Ubuntu -- $cli --version
if ($LASTEXITCODE -ne 0 -or $version -notmatch '0[.]172[.]0$') { throw 'Unexpected Codex CLI version' }
$images = docker image inspect --format '{{index .RepoTags 0}} {{.Id}}' compare-v01-evaluation:typed-fixed `
    compare-v01-evaluation:generation-4-route_weight-buggy compare-v01-evaluation:generation-4-route_weight-fixed `
    compare-v01-evaluation:generation-4-journal-buggy compare-v01-evaluation:generation-4-journal-fixed
if ($LASTEXITCODE -ne 0) { throw 'Missing runtime images' }
$services = foreach ($service in 'web','runner') {
    $container = docker compose @compose44 ps -q $service
    if ($LASTEXITCODE -ne 0 -or !$container) { throw "Missing $service" }
    "$service $(docker inspect --format '{{.Image}}' $container)"
    if ($LASTEXITCODE -ne 0) { throw "Cannot inspect $service" }
}
$cliHash = (Get-FileHash .scratch/strict-wsl/codex -Algorithm SHA256).Hash
@(git rev-parse HEAD; $version; $cliHash; $images; $services) |
    Set-Content -Encoding utf8 .scratch/control-44-runtime.txt
Invoke-RestMethod "$base/api/sessions"
```

Проверьте отсутствие активных или уже поставленных в очередь контрольных сессий. Сохраните локальный паспорт образов с материалами контроля. При `AUTH_REQUIRED` используйте [штатный вход](generation-4-manual-scientific.md#подготовка-стенда).

## Ручной POST владельцем

После выполнения условий открытия контроля отправьте один POST для `route_weight`. Дождитесь окончания всех четырёх ячеек и сохраните ZIP. Для `journal` повторите блок с `$pair = 'journal'` после подтверждения целостности первой сессии. При потере HTTP-ответа сначала проверьте историю. Повторный POST создаёт новую сессию.

```powershell
$pair = 'route_weight'
$body = @{
    provider = 'Codex'
    defect = $pair
    generation_profile = 'technical'
    execution_order = 'scientific-generation-4-v1'
    budget = 120
    methods = @('A', 'C')
    requirements = @('Full', 'Short')
    master_seed = 52187
    queue_order = 'sequential'
    repeats = 1
} | ConvertTo-Json
$run = Invoke-RestMethod "$base/api/runs" -Method Post -ContentType 'application/json' `
    -Headers @{ 'X-Benchmark-Intent' = 'generation-4-manual-scientific-control' } -Body $body
$session = $run.session_id
$run
Start-Process "$base/?view=monitor&session=$session&run=$($run.id)"
```

После окончания сессии сохраните полный Reports и ZIP. Сопоставьте автономный пересчёт с `metrics.json`, сохраните рецензию и решение по каждому критерию в #44.

```powershell
Invoke-WebRequest "$base/api/sessions/$session/report" -OutFile "$pair-$session-report.json"
Invoke-WebRequest "$base/api/sessions/$session/export" -OutFile "$pair-$session.zip"
Get-FileHash "$pair-$session.zip" -Algorithm SHA256
Expand-Archive "$pair-$session.zip" -DestinationPath "$pair-$session"
Push-Location "$pair-$session"
try { python -I -X utf8 recompute.py } finally { Pop-Location }
```
