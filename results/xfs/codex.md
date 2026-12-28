# Real agent: OpenAI Codex CLI

Machine: Linux 7.0.0-48-generic aarch64. Harness: 312 MB. 30 starts per design. Files in `/mnt/xfs/codex`.

Codex ran a command inside: task-00 (alpine), task-01 (debian), task-02 (debian).

| Design | Start, p50 | Load harness + mount, p50 |
|---|---|---|
| fetch | 1,141 ms | 1,021.1 ms |
| copy | 125 ms | 1.0 ms |
| overlay | 102 ms | 0.2 ms |
