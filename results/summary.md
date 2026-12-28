# Benchmark results

Machine: Linux 7.0.0-48-generic aarch64, 4 CPUs. 20 tasks x 3 harnesses, 3 rounds.

## Start time, warm host (request to READY)

| Design | Starts | p50 | p95 | p50 load harness + mount | p50 boot | Disk written per start |
|---|---|---|---|---|---|---|
| A. fetch + unpack | 180 | 193 ms | 539 ms | 153.8 ms | 39 ms | 93.9 MB |
| B. copy from host cache | 180 | 71 ms | 163 ms | 30.0 ms | 39 ms | 93.9 MB |
| **Ours. shared overlay** | 180 | 38 ms | 47 ms | 0.2 ms | 38 ms | 12 KB |

## Start time by harness, p50

| Harness | Size | A. fetch | B. copy | Ours |
|---|---|---|---|---|
| node | 164.1 MB | 519 ms | 145 ms | 41 ms |
| python | 54.5 MB | 193 ms | 71 ms | 42 ms |
| go | 63.0 MB | 111 ms | 23 ms | 13 ms |

## Start time after the page cache is dropped, p50

| Design | Starts | p50 | p95 |
|---|---|---|---|
| A. fetch + unpack | 15 | 202 ms | 585 ms |
| B. copy from host cache | 15 | 128 ms | 517 ms |
| **Ours. shared overlay** | 15 | 57 ms | 86 ms |

## Whole matrix (60 starts, 4 at a time)

| Design | Wall time |
|---|---|
| A. fetch + unpack | 8.7 s |
| B. copy from host cache | 5.6 s |
| **Ours. shared overlay** | 2.1 s |

## Page cache for 8 live node sandboxes

| Design | Growth |
|---|---|
| B. copy from host cache | 1,385.5 MB |
| **Ours. shared overlay** | 110.9 MB |

## First use on a host (unpack only, no network)

| Image | Mean time |
|---|---|
| task | 245 ms |
| harness | 273 ms |

## Build and storage

| Design | Artifacts | Build time | Unpacked storage |
|---|---|---|---|
| Ours (and A, B) | 23 | 57.8 s | 997.3 MB |
| Prebuilt, shared layers | 23 + 60 | 84.7 s | about the same (46 unique layers) |
| Prebuilt, flat disk per pair | 60 | not built | 11,538.1 MB (calculated) |

## Cost of one change

| Change | Ours | New bytes (compressed) | Images rebuilt | Prebuilt (push not counted) | Images rebuilt |
|---|---|---|---|---|---|
| harness: node | 1.2 s | 1 KB | 1 | 17.3 s | 20 |
| harness: python | 0.9 s | 1 KB | 1 | 6.9 s | 20 |
| harness: go | 4.8 s | 61.7 MB | 1 | 7.5 s | 20 |
| task (1 text file) | 1.0 s | 0 KB | 1 | 1.8 s | 4 |

## Calculated for 1,000 x 10, with these image sizes

| Quantity | Value |
|---|---|
| Images to build, ours | 1,010 |
| Images to build, prebuilt | 10,000 (plus 1,010 sources) |
| Harness storage per host, ours | 938.7 MB |
| Flat prebuilt disks | 1.9 TB |
| Disk written by copy for one pass of 10,000 starts | 0.94 TB |
