# Технический допуск Ollama

[ADR0008](../../docs/adr/0008-local-ollama-configuration-pilot.md) задаёт порядок подбора и контрольные пороги. В подбор идут `invoice` и `summarize`. В контроль идут `find_route` и `reconcile`. В исходном запросе используется целиком только модуль Buggy выбранной задачи. Fixtures Fixed создаются внутри отдельного образа и доступны только Runner.

Рабочий стенд должен быть запущен через Docker Compose, очередь должна быть свободна. Из корня репозитория подготовьте образы и сценарий.

    foreach ($revision in 'buggy','fixed') {
        docker build --target $revision -t "compare-v01-evaluation:admission-$revision" checks/ollama-config
        if ($LASTEXITCODE) { exit $LASTEXITCODE }
    }
    docker compose up -d --build web runner
    docker compose cp checks/ollama-config web:/tmp/ollama-config

Для каждой ячейки механизм запускает новый запрос и оставляет исходные файлы в `.scratch/ollama-config`. Windows-сборщик замеряет хост через системные счётчики, GPU через `nvidia-smi`, CPU и память Ollama через `docker stats`.

    python -B checks/ollama-config/observe.py tuning 3b 4096 2048
    python -B checks/ollama-config/observe.py tuning 3b 8192 2048
    python -B checks/ollama-config/summarize.py .scratch/ollama-config/tuning-3b-4096-2048.jsonl

Перед допуском проверьте оракулы по соответствующим синтетическим требованиям. Для каждого проверенного артефакта JSON-файл рецензии хранит ключ ID прогона и поля `substantive` (логическое значение) и `reason` (обоснование). Передайте путь через `summarize.py --review`. Сводка проверяет порог по исполнимости и рецензии, а значения D/F не входят в отбор.
