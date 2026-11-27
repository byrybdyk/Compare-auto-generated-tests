# v0.1

## Technical checks

Run the original BugsInPy regression and public interface checks with Docker
Desktop and Windows PowerShell from the repository root.

```powershell
./pilots/youtube-dl-1/check.ps1
```

Build and run the offline Codex App Server handshake using the isolated image.

```powershell
docker build -t compare-v01-admission checks/codex
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=32m --cap-drop ALL --security-opt no-new-privileges --pids-limit 128 --memory 512m compare-v01-admission
```

The [pilot record](pilots/youtube-dl-1/README.md) and
[Codex check](checks/codex/README.md) contain the observed results.
