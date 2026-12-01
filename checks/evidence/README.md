# Восстановление экспериментальных свидетельств v0.1

[Архив](v0.1-pilots.zip) и [манифест SHA-256](v0.1-pilots.sha256.json) хранятся в ветке `integration/v0.1`. Архив содержит 52 исходных файла из временной рабочей директории, включая журналы, JSONL, параметры, рецензии, отчёты и два самостоятельных ZIP. Исходные байты, в том числе BOM в некоторых файлах PowerShell, сохранены.

| Префикс внутри архива | Что сохранено |
|---|---|
| `typed-admission/` | Codex generation-3, 4/4 и независимый контроль 6/8, замороженная конфигурация, все ответы, отдельный BugsInPy ZIP и отчёт |
| `codex-admission/` | Codex generation-2, отрицательный результат 2/4, рецензия и параметры |
| `ollama-config/` | 20 запросов к пяти конфигурациям, ресурсные замеры, сводки и журналы подготовки; итог 0/5 |
| `protocol-v2/` | Переход на универсальные промпты, синтетика и отдельная сессия BugsInPy generation-2, первичные данные, ZIP и журналы |
| `mvp-verification/`, `report-cache-verification/` | Дополнительные локальные журналы старта и отчётности |

Более ранняя история хранится отдельно. [Codex и проверка окружений](../codex/README.md) · [Ollama 3B/7B](../ollama/report.md) · [Исторический A/C через UI](../ollama/ui-report.md) · [Перенос Ollama в Compose](../ollama-container/report.md) · [Восстановление](../recovery/report.md) · [Отмена](../cancellation/report.md) · [Исторические ZIP](../reporting/)

## Проверка и восстановление

Из корня клона выполните в PowerShell. Каталог восстановления должен быть новым.

```powershell
$m = Get-Content checks/evidence/v0.1-pilots.sha256.json -Raw | ConvertFrom-Json
$zip = Join-Path checks/evidence $m.archive
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ine $m.sha256) { throw 'Archive hash mismatch' }
$dest = Join-Path .scratch ("restored-v01-" + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $zip -DestinationPath $dest
foreach ($file in $m.files.PSObject.Properties) {
    if ((Get-FileHash (Join-Path $dest $file.Name) -Algorithm SHA256).Hash -ine $file.Value) {
        throw "Evidence hash mismatch: $($file.Name)"
    }
}
$run = Join-Path $dest 'bugsinpy-offline'
Expand-Archive -LiteralPath (Join-Path $dest 'typed-admission/bugsinpy-generation-3.zip') -DestinationPath $run
python -I (Join-Path $run 'recompute.py')
```

Для пересчёта требуется Python 3.10+ без сторонних пакетов. Сравните JSON результата с `metrics.json` внутри распакованного ZIP. Скрипт анализа читает первичные события и не запускает сгенерированные тесты. Остальные файлы архива аналитически независимы. Не объединяйте серии с разными моделями, версиями или профилями.

## Данные конкретного компьютера

Полный SQLite volume, локальные Docker-образы и кэш, веса Ollama в `E:/Ollama/models`, CUDA-кэш в `E:/Ollama/cuda-cache`, скачанные WSL-бинарники `.scratch/strict-wsl`, секреты TLS и авторизация ChatGPT остаются на первом ПК. В Git перенесены воспроизводимые первичные свидетельства указанных серий. Остальные временные checkout, журналы установки и промежуточные диагностические файлы остаются локальными. На другом ПК образы собираются из закреплённых исходников, веса проверяются по digest, а владелец аккаунта проходит собственный официальный вход. [Развёртывание](../../README.md) · [Приёмка второго ПК](../../docs/second-machine-acceptance.md)
