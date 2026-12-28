# Real agent: OpenAI Codex CLI

Machine: Linux 7.0.0-48-generic aarch64. Harness: 312 MB. 30 starts per design. Files in `/var/lib/matrix-codex`.

Codex ran a command inside: task-00 (alpine), task-01 (debian), task-02 (debian).

| Design | Start, p50 | Load harness + mount, p50 |
|---|---|---|
| fetch | 1,098 ms | 1,012.4 ms |
| copy | 119 ms | 37.2 ms |
| overlay | 65 ms | 0.2 ms |
