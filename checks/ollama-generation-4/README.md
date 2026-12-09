# Технический профиль Ollama для generation-4

[#53](https://github.com/byrybdyk/Compare-auto-generated-tests/issues/53) продолжает #25 и #28 в ветке #37. Профиль `ollama-technical-4` используется отдельной командой с `universal-4`, `checks-4` и контрактом исполнения `execution-4`. Сборка артефакта использует штатный валидатор. Исполнение сгенерированного Python должно проходить через изолированный Runner.

## Среда

На 9 декабря 2026 года обнаружены Ryzen 7 5700X (8 ядер, 16 потоков), 31,9 ГиБ видимой RAM (18,1 ГиБ свободно), RTX 2060 (6144 МиБ, драйвер 610.88), Docker 29.9.1 (15,58 ГиБ памяти ВМ) и около 504 ГиБ свободных на E. Перед загрузкой NVML показала 3441 МиБ свободной VRAM. При старте контейнера Ollama обнаружила CUDA 7.5 и сообщила о 5,0 ГиБ доступной VRAM. Это снимки двух разных моментов.

Из корня репозитория в PowerShell. Команда запуска создаёт отдельные подкаталоги для модели и CUDA-кэша.

```powershell
docker run -d --name ollama-g4-issue53 --platform linux/amd64 --gpus all `
  -p 127.0.0.1:18153:11434 --memory 12g --memory-swap 12g `
  -e OLLAMA_MODELS=/models -e CUDA_CACHE_PATH=/cuda-cache `
  -e OLLAMA_FLASH_ATTENTION=1 -e OLLAMA_KV_CACHE_TYPE=q8_0 `
  -e OLLAMA_NUM_PARALLEL=1 -e OLLAMA_MAX_LOADED_MODELS=1 -e OLLAMA_NO_CLOUD=1 `
  -v E:/Ollama/models/generation-4-issue53:/models `
  -v E:/Ollama/cuda-cache/generation-4-issue53:/cuda-cache `
  ollama/ollama:0.40.21@sha256:0d86bde2e2f8bb0fd4798d233811601dead1f662d72164283f77e73ba1530fae
docker exec ollama-g4-issue53 ollama pull qwen3.5:4b-q4_K_M
```

Для существующего контейнера достаточно `docker start ollama-g4-issue53`. Перед новым кандидатом проверить свободное место и дождаться завершения текущего запроса. После серии `docker stop ollama-g4-issue53` освобождает память и сохраняет модель и кэш.

## Воспроизведение запроса

```powershell
$env:PYTHONPATH = (Get-Location).Path
$model = 'qwen3.5:4b-q4_K_M'
$digest = 'd8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04'
py -3 -B checks/ollama-generation-4/generate.py intervals A Full $model $digest .scratch/ollama-g4/4b-intervals-A-Full-cold
py -3 -B checks/ollama-generation-4/generate.py intervals A Full $model $digest .scratch/ollama-g4/4b-intervals-A-Full-warm --warm
py -3 -B checks/ollama-generation-4/generate.py intervals C Full $model $digest .scratch/ollama-g4/4b-intervals-C-Full-warm --warm
```

Стартовые параметры для отбора — 8192 токена контекста, максимум 6144 на ответ, автоматический offload, Flash Attention, KV q8_0, thinking выключен, температура 0, seed 42. Запрос запрещает truncate и shift. `G` включает готовность, сброс модели, холодную загрузку, поток и валидацию. `--warm` требует уже загруженную модель и измеряет весь новый запрос, включая стоимость всех его фактических операций. Этот режим описывает отдельный сценарий с возможным кэшем промпта. Сравнение холодного и прогретого режима не вычитает время загрузки из измеренного G.

Каталог запроса содержит поток ответа, параметры и диагностические события, замеры ресурсов и SHA-256. При успешной валидации сохраняются `checks.py` и остаток `120 − G` для каждой ревизии. Команда прекращает ожидание по дедлайну. После оборванного запроса перед следующим кандидатом проверить остановку обработки по журналу контейнера и `ollama ps`. Если остановку подтвердить не удаётся, перезапустить только тестовый контейнер.

`--fresh-warm` выгружает раннер, затем загружает веса запросом `/api/generate` без промпта. Режим записывает время предзагрузки и сумму `preload_plus_G` отдельно от G запроса. Для независимого контекста терминальный кадр должен показать `prompt_eval_cached_count=0`. Этот замер диагностирует прогретый сервис и не заменяет холодный бюджет.

## Изолированное исполнение

Офлайн-команда `execute.py` принимает каталог запроса с прошедшим валидацию `checks.py` и его SHA-256. Она передаёт исходный артефакт в штатный Runner с `execution-4`, фиксированным seed-планом 63041 и независимым бюджетом `120 − G` для каждой ревизии. Buggy и Fixed остаются в сетевой изоляции штатных evaluator-контейнеров. Команда создаёт компактный результат и полный архив исполнения, сохраняя происхождение Ollama.

```powershell
docker network create --internal --subnet 10.253.53.0/29 issue53-execution
docker run -d --name issue53-stage2-runner --network issue53-execution --network-alias runner `
  --read-only --tmpfs /observations:rw -v /var/run/docker.sock:/var/run/docker.sock `
  --mount "type=bind,source=$($PWD.Path)/runner,target=/src/runner,readonly" `
  --mount "type=bind,source=$($PWD.Path)/app,target=/src/app,readonly" gen4-final-51-runner
docker run --rm --network issue53-execution --tmpfs /data:rw `
  --mount "type=bind,source=$($PWD.Path),target=/work,readonly" `
  --mount "type=bind,source=$($PWD.Path)/.scratch/ollama-g4,target=/results" `
  -e PYTHONPATH=/work gen4-final-51-web python -B `
  /work/checks/ollama-generation-4/execute.py /work/.scratch/ollama-g4/accepted-request /results/request-execution
```

Для повторной серии использовать существующую внутреннюю сеть и запустить ранее остановленный Runner. Перед запуском проверить, что закреплённые локальные runtime-образы Buggy и Fixed соответствуют [сборке технических фикстур](../generation-4-admission/build-images.py).

## Порядок подбора

1. Начать с Qwen3.5 4B Q4_K_M и базового Qwen2.5-Coder 3B. Проверить холодные A/Full и C/Full на `intervals`. При штатном завершении добавить прогретую диагностику и Short. Проверить перспективные конфигурации на `reservations`.
2. По итогам первой ступени рассмотреть Qwen2.5-Coder 7B и Qwen3.5 9B с частичным CPU-offload. Вариант 12–14B оценивать после замера скорости токенов, доступной RAM и запаса VRAM. Контрольные задачи не входят в отбор.
3. Сверить артефакты и наблюдения с архивами Codex для тех же фикстур. Архивы отражают другой провайдер и другое время G. Незавершённый Replay ограничивает выводы по D/F. [Технический допуск](../../docs/generation-4-admission.md) · [Архивы](../generation-4-admission/evidence/technical/SHA256SUMS) · [Кандидаты и источники](research.md).

[Результаты первого этапа](report.md).

Парный технический отбор сохраняет одинаковые параметры и меняет только `universal-4` на `universal-4-compact-1`. Каждый запрос использует `--fresh-warm`. При принятии артефакта сценарий выгружает модель и вызывает изолированный Runner. Пример после предварительной загрузки закреплённого тега и запуска контейнеров.

```powershell
& checks/ollama-generation-4/paired.ps1 ministral-3:3b-instruct-2512-q4_K_M `
  f04aa1c738f64e13c625b82ae92504fc0260fa6723b509ed1ece0fa188179b1d ministral3b
```
