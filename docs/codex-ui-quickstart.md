# Запуск тестов с Codex через интерфейс

Инструкция для Windows x64, Docker Desktop и Ubuntu WSL2. Ветка `generation-4`
содержит актуальный код стенда. Кнопка **Run BugsInPy pilot** запускает
реальную генерацию тестов на паре `youtube-dl-1` по пилотному маршруту
generation-3. Отдельный технический маршрут generation-4 для `intervals`
и `reservations` описан в [процедуре #44](generation-4-manual-scientific.md).

## 1. Подготовьте Windows и Ubuntu

Установите Git и Docker Desktop. В Docker Desktop включите движок WSL2 и
режим Linux-контейнеров. Если Ubuntu ещё не установлена, откройте PowerShell
от администратора и выполните:

```powershell
wsl --install -d Ubuntu
```

Перезагрузите компьютер, если Windows попросит, откройте Ubuntu и завершите
первичную настройку пользователя. В терминале Ubuntu установите зависимости
защищённого шлюза:

```sh
sudo apt update
sudo apt install -y bubblewrap python3 openssl util-linux
```

Запустите Docker Desktop. Проверьте в PowerShell, что у Ubuntu указана
версия 2 и Docker видит запущенный сервер:

```powershell
wsl -l -v
docker version
docker compose version
```

Node, Python для Web/Runner и закреплённый Codex CLI подготавливаются
сборкой образов и скриптом запуска. Для этого сценария достаточно сервисов
Web, Runner и Codex Gateway.

## 2. Скачайте актуальную ветку и соберите Buggy и Fixed

В PowerShell из каталога, где будет лежать новый клон:

```powershell
git clone --branch generation-4 https://github.com/byrybdyk/Compare-auto-generated-tests.git
Set-Location Compare-auto-generated-tests
git rev-parse HEAD
```

Для обновления отдельного чистого клона позже используйте
`git pull --ff-only origin generation-4` на ветке `generation-4`. SHA можно
сохранить вместе с результатом прогона.

Из корня клона соберите два образа с закреплёнными ревизиями `youtube-dl`.
Runner будет использовать их для запуска одного и того же сгенерированного
артефакта на Buggy и Fixed.

```powershell
foreach ($revision in 'buggy', 'fixed') {
    docker build --target "evaluation-$revision" -t "compare-v01-evaluation:$revision" pilots/youtube-dl-1
    if ($LASTEXITCODE -ne 0) { throw "Не удалось собрать образ $revision" }
}
```

## 3. Поднимите Web, Runner и Codex Gateway

Запустите из корня клона в PowerShell:

```powershell
./checks/codex/start-wsl-admission.ps1 -Distribution Ubuntu -EnableCodex -PrepareLogin
Invoke-RestMethod 'http://127.0.0.1:8000/api/providers/codex'
```

Скрипт подготовит закреплённый Codex CLI, запустит Gateway в Ubuntu WSL2
на порту `18444` и подключит его к Web через `compose.codex.yaml`.
Интерфейс штатного стенда откроется на порту `8000`. Запуск сервисов
и проверка подключения сами по себе не запускают генерацию.

1. Откройте [New Experiment](http://127.0.0.1:8000/?view=new), выберите
   **Provider → Codex** и нажмите **Check Codex connection**.
2. При **Authorization required** нажмите **Sign in to ChatGPT**, затем
   **Open ChatGPT device sign-in**. Подтвердите показанный код на официальной
   странице под своим аккаунтом. Код вводится только на странице входа.
3. Вернитесь в интерфейс и повторите **Check Codex connection**.
   `ready: true` и модель `gpt-6.2-sol` означают, что шлюз, аккаунт и модель
   доступны.

Если используете уже настроенный локальный проект `benchmark-ui-smoke`
с подключённым Gateway, его интерфейс доступен на
[порту 18060](http://127.0.0.1:18060/?view=new).

## 4. Запустите один пилотный прогон

| Поле | Значение для первого прогона |
|---|---|
| Provider | Codex |
| Master seed | 42 |
| Queue order | Sequential |
| Generation profile | Pilot |
| Method | A |
| Run budget T (seconds) | 120 |
| Independent runs | 1 |
| Requirements | Full |

Нажмите **Run BugsInPy pilot**. С этими настройками в очередь попадёт
один прогон и начнётся реальная генерация через авторизованный аккаунт
Codex. В **Live Monitor** видны этапы и статус. После завершения откройте
**Reports** для просмотра D/F и свидетельств. **Download session ZIP**
сохраняет артефакты и первичные события.

**Experiment Summary** в Reports открывается для завершённых сессий
generation-4 по одному дефекту. Пилот `youtube-dl-1`, запущенный этой кнопкой,
смотрите в обычном Reports. Для четырёхколоночной сводки используйте
сохранённую сессию `intervals` из #44.
[Инструкция по архивной сводке](generation-4.md#отчёты-и-допуск)

## Что меняют настройки New Experiment

| Настройка | Как влияет на прогон |
|---|---|
| **Provider** | **Codex** отправляет запрос через WSL Gateway с закреплённой моделью GPT-6.2 Sol. **Ollama** использует отдельный локальный сервис и его закреплённую модель. **Mock** подставляет подготовленный ответ. Модель Codex с этой страницы не выбирается. |
| **Master seed** | Целое число от 0 до 2 147 483 647. Из него стенд выводит seed для перемешивания очереди и отдельные seed для поиска Hypothesis на Buggy и Exploration на Fixed. У каждого номера повтора свои производные seed. Seed модели Ollama передаётся при генерации. В Codex seed модели не передаётся, поэтому одинаковое значение поля не гарантирует одинаковый код тестов. |
| **Queue order** | **Sequential** идёт по методам, внутри метода по вариантам требований и номерам повторов. Для **A and C** и **Both** порядок при одном повторе будет A/Full, A/Short, C/Full, C/Short. **Randomized** воспроизводимо перемешивает тот же набор по seed очереди. Состав и количество прогонов остаются теми же. |
| **Generation profile** | **Pilot** маркирует пилотную серию, **Deterministic technical check** — техническую, **Experiment** — экспериментальную. Reports исключает Pilot и Technical из научных групп. Для Codex профиль сохраняется в метаданных, а модель и параметры генерации остаются закреплёнными. Даже при **Deterministic technical check** Codex отправляет реальный запрос. У Ollama технический профиль дополнительно задаёт температуру 0. |
| **Method** | **A** просит модель сформировать конкретные тестовые случаи и оракулы. **C** просит свойства, стратегии и оракулы для Hypothesis, затем выполняет поиск на Buggy, Replay на Fixed и Exploration на Fixed при наличии бюджета. **A and C** добавляет отдельные прогоны обоих методов. |
| **Run budget T (seconds)** | Лимит одного прогона в секундах. Сначала из T оплачивается время генерации G. Затем Buggy и Fixed получают по T−G. Малый остаток сокращает доступное время проверок, включая Replay или Exploration для C. Для N прогонов интерфейс показывает оценку учтённого времени до N × 2T. Подготовка окружения, ожидание квоты и некоторые служебные операции идут отдельно. |
| **Independent runs** | Положительное целое число повторов **для каждой** комбинации метода и требований. При **A and C**, **Both** и двух повторах будет 2 × 2 × 2 = 8 прогонов с отдельной генерацией для каждого. |
| **Requirements** | **Full** передаёт модели подробный контракт, **Short** — краткий. Выбор меняет текст задания для генератора. **Both** ставит в очередь отдельные прогоны для обоих вариантов. Каждый прогон использует свою генерацию, а полученный артефакт внутри прогона используется на обеих ревизиях. |
| **Mock scenario** | Появляется только при Mock. **Success** подставляет штатный результат, **Quota recovers** имитирует восстановление после квоты. **Network error**, **Authorization required**, **Unknown provider error**, **Incomplete response** и **Local service unavailable** проверяют обработку соответствующих отказов. **Timeout** имитирует исчерпание времени, **Invalid generation** — некорректный артефакт, **Fixed false positive** — ложное срабатывание на Fixed в пилоте. |

**Preview pilot inputs** показывает **Buggy code**, **Full** и **Short**.
Переключение вкладок предпросмотра меняет только показанный текст. Для
генерации вариант задаёт поле **Requirements**. **Check Codex connection**
и **Check Ollama connection** проверяют доступность выбранного провайдера.
**Sign in to ChatGPT** открывает процедуру входа, а **Clear expired code**
убирает истёкший код из интерфейса. **Run experiment** доступна в Mock
для короткого контрольного прогона. **Run BugsInPy pilot** использует
настройки формы для пары `youtube-dl-1`.

## Если запуск остановился

| Симптом | Что проверить |
|---|---|
| `HTTP 503` при входе или `SERVICE_UNAVAILABLE` | Проверьте `GET /api/providers/codex` на том же порту. Для чистого клона повторите запуск штатным скриптом с `-EnableCodex -PrepareLogin`. Базовый Compose самостоятельно Gateway не подключает. Если скрипт сообщает об ошибке шлюза, проверьте `.scratch/strict-wsl/gateway.err.log`. [Диагностика WSL Gateway](../checks/codex/README.md#wsl2-admission-gateway) |
| `AUTH_REQUIRED` | Пройдите вход через **Sign in to ChatGPT** и повторите **Check Codex connection**. |
| `MODEL_MISMATCH` при проверке подключения | Проверьте отчёт готовности. Стенд ожидает `gpt-6.2-sol` в каталоге авторизованного аккаунта. |
| Docker сообщает `all predefined address pools have been fully subnetted` | Выделите две свободные подсети в конфигурации Compose для этого стенда. На текущем ПК для уже настроенного проекта `benchmark-ui-smoke` используются `10.253.59.0/28` и `10.253.60.0/28` в локальном `.scratch/compose.ui-smoke.yaml`. На другом ПК проверьте занятые сети через `docker network ls` и `docker network inspect`. |
| Runner сообщает, что образ `compare-v01-evaluation:buggy` или `:fixed` отсутствует | Повторите сборку образов из шага 2 в том же Docker Engine, где запущен Runner. |

Для просмотра журналов штатного Compose-проекта выполните
`docker compose logs --tail 100 web runner`. Чтобы остановить Web и Runner
с сохранением истории, выполните `docker compose stop web runner`.
При следующем запуске снова используйте `start-wsl-admission.ps1`
с `-EnableCodex -PrepareLogin`.
