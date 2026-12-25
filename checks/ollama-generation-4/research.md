# Ollama для технической проверки Generation-4

Сверено 9 декабря 2026 года. На GitHub последняя стабильная версия Ollama — `0.40.21` от 4 декабря. Следующая публикация `0.40.22` помечена как предварительная. Репозиторий закрепляет `0.40.18` и Linux/amd64 digest `sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`. Для технического сравнения версий сначала нужен тот же baseline на образе `ollama/ollama:0.40.21@sha256:0d86bde2e2f8bb0fd4798d233811601dead1f662d72164283f77e73ba1530fae`. Docker Hub указывает этот digest для `linux/amd64` и digest индекса `sha256:8079c3b9ed3c128e1eb2f5f59157f5ad895b7050eb8a9fcd4c06f496b282c3fd`. [Релизы Ollama](https://github.com/ollama/ollama/releases) · [Манифест Docker Hub](https://hub.docker.com/layers/ollama/ollama/0.40.21/images/sha256-0d86bde2e2f8bb0fd4798d233811601dead1f662d72164283f77e73ba1530fae) · [Закреплённая конфигурация](../ollama-container/README.md).

RTX 2060 имеет CUDA compute capability 7.5 и входит в список поддерживаемых Ollama устройств. Для неё Ollama указывает минимальный драйвер 550. На рабочей станции ранее зафиксированы 6144 МиБ VRAM и драйвер 610.88. Поддержка GPU подтверждает возможность проверки CUDA. Полный offload и запас под контекст проверяются на конкретной модели. [Поддержка GPU](https://docs.ollama.com/gpu) · [Конфигурация станции](../ollama-container/README.md).

## Кандидаты

| Точный тег | Размер в каталоге | Лицензия | Идентификатор каталога | Роль в проверке |
| --- | ---: | --- | --- | --- |
| [`qwen2.5-coder:3b`](https://ollama.com/library/qwen2.5-coder:3b-instruct-q4_K_M) | 1,9 ГБ | Qwen Research License Agreement | `f72c60cabf62` | Закреплённый baseline, Q4_K_M |
| [`qwen3.5:4b-q4_K_M`](https://ollama.com/library/qwen3.5:4b-q4_K_M) | 3,3 ГБ | Apache-2.0 | `d8b0f5e9760c` | Первый новый кандидат. Поддерживает настраиваемый thinking и включает мультимодальный проектор |
| [`qwen3:4b-instruct-2507-q4_K_M`](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) | 2,5 ГБ | Apache-2.0 | `0edcdef34593` | Исторический контроль. Qwen описывает эту версию как Instruct без thinking. [Карточка Qwen](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) |
| [`qwen2.5-coder:7b-instruct-q4_K_M`](https://ollama.com/library/qwen2.5-coder:7b-instruct-q4_K_M) | 4,7 ГБ | Apache-2.0 | `dae161e27b0e` | Низкий приоритет из-за наблюдавшихся CPU-offload и тайм-аута |
| [`qwen3.5:9b-q4_K_M`](https://ollama.com/library/qwen3.5:9b-q4_K_M) | 6,6 ГБ | Apache-2.0 | `56671c2ab938` | Кандидат на частичный offload при достаточной скорости |
| [`qwen2.5-coder:14b-instruct-q4_K_M`](https://ollama.com/library/qwen2.5-coder:14b-instruct-q4_K_M) | 9,0 ГБ | Apache-2.0 | `9ec8897f747e` | Проверка после оценки предельной скорости и памяти гибридного режима |
| [`qwen3.5:2b-q4_K_M`](https://ollama.com/library/qwen3.5:2b-q4_K_M) | 1,9 ГБ | Apache-2.0 | `1e2d21a4f03a` | Резервный кандидат по памяти |

Размеры относятся к опубликованным артефактам. На расход памяти влияют контекст и размещение вычислений. Ollama по умолчанию выделяет 4k контекста при VRAM менее 24 ГиБ. Дайджест Qwen3.5 4B Q4_K_M по заголовку `ollama-content-digest` официального реестра — `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`. Провайдер сверяет его до запроса по `/api/tags` и после штатного завершения по `/api/ps`. [Манифест модели](https://registry.ollama.ai/v2/library/qwen3.5/manifests/4b-q4_K_M) · [Контекст Ollama](https://docs.ollama.com/context-length) · [Локальные модели](https://docs.ollama.com/api/tags) · [Загруженные модели](https://docs.ollama.com/api/ps).

В историческом отчёте сохранены полные SHA-256 манифестов. Их префиксы совпадают с текущим каталогом. [Отчёт подбора](../ollama-config/report.md#конфигурации-и-сохранённые-данные).

- `qwen2.5-coder:3b` — `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`.
- `qwen3:4b-instruct-2507-q4_K_M` — `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`.
- `qwen2.5-coder:7b` — `dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364`.

Дополнительно сверены заголовки официального реестра.

- `qwen3.5:9b-q4_K_M` — `56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90`. [Манифест 9B](https://registry.ollama.ai/v2/library/qwen3.5/manifests/9b-q4_K_M).
- `qwen2.5-coder:14b-instruct-q4_K_M` — `9ec8897f747e246e970bc5cfdda85d22f1123dc2e3d34978a010a75968716849`. [Манифест 14B](https://registry.ollama.ai/v2/library/qwen2.5-coder/manifests/14b-instruct-q4_K_M).

На той же RTX 2060 с Ollama 0.40.18 ни одна из пяти предыдущих конфигураций Generation-2 не прошла допуск. У Qwen3 4B при 8192/4096 медиана G составила 34,30 с и допуск получили 0 из 4 артефактов. У Coder 7B при 8192/2048 медиана G составила 84,47 с, один запрос исчерпал 120 с и на GPU разместились 24 из 29 слоёв. Эти наблюдения определяют приоритет проверки, а качество для текущего контракта требует отдельных данных. [Предыдущие замеры](../ollama-config/report.md).

## Технические проверки

1. Начать с `num_ctx=8192` и `num_predict=6144` для крупных выходов. Проверить размер входа с шаблоном и системным текстом. Провайдер передаёт `truncate=false` и `shift=false` в `/api/chat`. Сохранить `prompt_eval_count` и статус завершения для контроля контекста и выхода. [Текущий провайдер](../../app/ollama_provider.py) · [Параметры модели](https://docs.ollama.com/modelfile#valid-parameters-and-values) · [Исходный код Ollama 0.40.21](https://github.com/ollama/ollama/blob/v0.40.21/server/routes.go).
2. Использовать потоковый `/api/chat` и текущий контракт JSON Schema через `format`. Для кандидата с thinking зафиксировать выбранный режим и отдельно проверить его влияние на время до ответа. Пока модель удерживается в памяти, записать `PROCESSOR` и `CONTEXT` из `ollama ps` либо `size`, `size_vram`, `context_length` и `digest` из `/api/ps`. Проверить `100% GPU` для сравнения полностью размещённых на GPU кандидатов. [Chat API](https://docs.ollama.com/api/chat) · [Контекст и offload](https://docs.ollama.com/context-length) · [Running models API](https://docs.ollama.com/api/ps).
3. Измерять внешнее время ожидания и отдельно `load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `done_reason` и `total_duration`. Холодные и прогретые наблюдения записывать отдельно. В бюджете T=120 с учитывать полное время генерации G и оставшееся T−G в каждой ревизии для метода C. Для оценки качества применять валидацию артефакта, исполнение и текущие правила исходов. [Поля Chat API](https://docs.ollama.com/api/chat) · [Бюджет Generation-4](../../docs/generation-4.md) · [Расчёт бюджета в отчёте](../../app/reporting.py).
