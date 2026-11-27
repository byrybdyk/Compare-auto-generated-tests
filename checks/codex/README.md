# Codex App Server technical check

Codex CLI 0.163.0 built in the pinned Linux Node 24 image. Docker Desktop
4.96.0 and Engine 29.9.1 ran the container with a read-only root filesystem,
a bounded temporary filesystem, zero Linux capabilities, no network and no
host mounts. The clean temporary Codex home contained no credentials.

App Server replied to `initialize` over stdio. The process reported use of
bundled bubblewrap and declined to create helper binaries under the temporary
directory. The handshake confirms local protocol startup only. Generation
and tool isolation remain unverified.

Admission is pending. The remaining checks require official ChatGPT
authorization in the target Docker environment and a model available to that
account. Verify structured output, event streaming, forced interruption,
quota reading and classification, clean sessions and generation isolation.
No authenticated requests were made.
