# Приёмка на втором физическом компьютере

[#31](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/31) открыта. Локальная приёмка [#30](../checks/acceptance/final-local-30.md) завершена. Работайте по коммиту передачи из #31. Приёмочные скрипты входят в ветку.

## Установка

- Физический ПК с Windows x64, аппаратной виртуализацией, поддерживаемой версией Windows и WSL2. Нужны Docker Desktop с Linux-контейнерами и Compose v2+, Git, PowerShell, Node.js 24 с npm и Edge. Можно выбрать другой установленный канал Playwright через `BENCHMARK_BROWSER`. [Требования и установка Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
- Для закреплённого GPU-профиля Ollama нужна поддерживаемая NVIDIA GPU и драйвер Windows для CUDA в WSL2. Запишите Windows build, CPU, RAM, GPU, VRAM, драйвер и свободное место под веса, образы и CUDA-кэш. Если GPU недоступна, зафиксируйте ограничение в #31. [Поддержка GPU в Docker Desktop](https://docs.docker.com/desktop/features/gpu/)
- В PowerShell от администратора выполните `wsl --install -d Ubuntu`, перезагрузитесь по запросу и завершите первичную настройку Ubuntu. Выполните `wsl --update` и `wsl -l -v`, убедитесь, что Ubuntu использует WSL2. Установите Docker Desktop, включите WSL 2 engine, запустите Docker Desktop и проверьте `docker version` и `docker compose version`. [Установка WSL2](https://learn.microsoft.com/en-us/windows/wsl/install)
- В Ubuntu для Codex выполните `sudo apt update && sudo apt install -y bubblewrap python3 openssl util-linux`. Запишите версии `bwrap`, Python и OpenSSL. Штатный скрипт извлекает закреплённый Codex CLI 0.172.0 и Node из образа. [Настройка Codex WSL2](../checks/codex/README.md)

## Чистый клон и запуск без генераций

```powershell
git clone --branch integration/v0.1 https://github.com/byrybdyk/Compare-auto-generated-tests.git
Set-Location Compare-auto-generated-tests
git status --short --branch
git rev-parse HEAD
git ls-remote --heads origin integration/v0.1
```

Сопоставьте SHA с #31. Используйте отдельный клон: скрипты записывают результаты в `checks/`. По умолчанию модели и CUDA-кэш хранятся в `.local/ollama/models` и `.local/ollama/cuda-cache` внутри клона. Для другого диска задайте `BENCHMARK_OLLAMA_MODELS_DIR` и `BENCHMARK_OLLAMA_CUDA_CACHE_DIR` в локальном `.env` без секретов или в PowerShell. После перезагрузки используйте тот же клон, Compose project, том SQLite и параметры путей. Установите, соберите и авторизуйте всё локально.

```powershell
./checks/ollama-container/start.ps1
docker compose ps
docker compose exec -T ollama ollama --version
docker compose exec -T ollama nvidia-smi
docker compose exec -T ollama ollama show qwen2.5-coder:3b
Invoke-RestMethod http://127.0.0.1:8000/api/providers/ollama
./pilots/youtube-dl-1/check.ps1
foreach ($revision in 'buggy', 'fixed') {
    docker build --target "evaluation-$revision" -t "compare-v01-evaluation:$revision" pilots/youtube-dl-1
    if ($LASTEXITCODE) { throw "Evaluation image build failed for $revision" }
}
npm.cmd ci --prefix ui
./checks/acceptance/local.ps1
node ui/codex-test.mjs
./checks/recovery/check.ps1
./checks/cancellation/restart-check.ps1
```

Откройте `http://127.0.0.1:8000`. Проверьте отсутствие проброса порта 11434, внутреннее подключение Worker и `ready=true`. Сверьте образ Ollama 0.40.18 Linux/amd64 с digest `4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`, `qwen2.5-coder:3b` Q4_K_M и model digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`. Фактические точки монтирования возьмите из базовой конфигурации Compose. Пути из метаданных исторического профиля относятся к первому ПК. [Параметры Ollama](../checks/ollama-container/README.md)

## Codex Generation Service

```powershell
./checks/codex/start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex -PrepareLogin
```

В UI выберите **Codex** → **Check Codex connection**. При запросе авторизации владелец аккаунта нажимает **Sign in to ChatGPT**, вводит код на официальной странице и повторяет проверку. Зафиксируйте результат официального входа и готовность `gpt-6.2-sol`. Код устройства сохранять в журнале нельзя.

```powershell
./checks/codex/probe-wsl-gateway.ps1 -Distribution Ubuntu -ReadinessOnly
./checks/acceptance/local.ps1 -ProtectedExport
```

Проверьте loopback-шлюз, TLS и авторизацию Worker, отсутствие секрета в готовом и частичных Mock ZIP. Если перенос Codex не подтверждён, запишите причину в #31. Обязательность для релиза решается в #16.

## Живые сценарии и физическая перезагрузка

Следующие команды запускают модель и требуют отдельного согласования для #31:

```powershell
./checks/ollama-container/start.ps1 -InitializeCudaCache
node ui/acceptance-ollama.mjs
./checks/acceptance/local.ps1 -Recovery
```

Запишите default и три независимых повтора каждой ячейки A/C × Full/Short, фактический GPU offload, холодную и тёплую отмену, аварийное восстановление. Подготовку CUDA-кэша фиксируйте отдельно от измеряемого времени, T=120 с сохраняется. Сохраните все исходы, включая ошибки и UNKNOWN. Пометьте сессии как приёмочные и храните отдельно от научной выборки.

Перед физической перезагрузкой Windows запишите UTC, `(Get-CimInstance Win32_OperatingSystem).LastBootUpTime`, ID завершённой сессии и сохраните ZIP. После входа запустите Docker Desktop, дождитесь `docker version`, откройте тот же клон, повторите запуск Ollama и Codex. Подтвердите новое время загрузки, готовность сервисов и digest, доступность прежней сессии и отчёта, статус Codex и короткий Mock-прогон. Проверьте отсутствие оставшихся контейнеров оценки через `docker ps -a --filter label=benchmark.run_id`.

## Журналы и критерии

В #31 приложите инвентаризацию, SHA исходников, коды возврата, `checks/acceptance/logs/summary.json`, `checks/acceptance/protected-export-logs/`, записи Mock-восстановления, разрешённые живые JSON/ZIP и наблюдения до и после перезагрузки. Для диагностики сохраните проверенные `docker compose ps`, `docker compose logs --no-color web runner ollama` и статус провайдеров. Перед публикацией исключите токены, ключи, коды устройства, каталоги авторизации и развёрнутую конфигурацию Compose с секретом.

Критерии #31 подтверждаются фактическими наблюдениями со второго ПК: установка из чистого клона, точные Ollama digest и GPU offload, приватный API, сценарии A/C и сохранение весов/кэша, устойчивость данных после физической перезагрузки, доступность или документированное ограничение защищённого Codex. #16 остаётся открытой до проверки #31 и решения о выпуске.

| Симптом | Диагностика |
|---|---|
| Compose не запускается | Проверьте backend WSL2, Linux-контейнеры, место, виртуализацию, занятость 8000 и `docker compose ps -a`. |
| Ollama unhealthy или неверный digest | Проверьте mounts, `ollama list/show`, драйвер, GPU и логи. Остановите приёмку при расхождении закреплённых версий. |
| Браузерный сценарий не стартует | Проверьте `npm ci`, Edge или выбранный канал и доступ к loopback. |
| Codex `AUTH_REQUIRED` или `SERVICE_UNAVAILABLE` | Повторите официальный вход при AUTH_REQUIRED. Проверьте Ubuntu, Bubblewrap, WSL loopback и журналы в `.scratch/strict-wsl`. Для TLS см. [диагностику шлюза](../checks/codex/README.md). |
| После перезагрузки отсутствуют сессии | Сверьте Compose project, том `runs` и путь клона. Сохраните диагностику до операций с томом. |

## Промпт для Codex на втором ПК

> Выполни приёмку #31 на втором физическом ПК по docs/second-machine-acceptance.md. Сверь integration/v0.1 с коммитом передачи из GitHub Issue #31, прочитай AGENTS.md, HANDOFF.md и отчёт #30. Запиши окружение и проверь чистый запуск, digest и приватность Ollama, Mock, официальный вход Codex через UI и TLS в режиме ReadinessOnly. Официальный вход выполняет владелец аккаунта. Согласуй со мной момент физической перезагрузки, запиши время загрузки и ID сессии до неё и проверь восстановление того же стека и сессии после неё. Живые сценарии запускай только после отдельного согласования. Сохрани результаты и журналы без секретов и отметь фактические критерии и ограничения в #31. Сохрани исторические данные и протокол. Основной эксперимент, merge в main и релиз не выполняй.
