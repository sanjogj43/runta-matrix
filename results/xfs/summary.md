# Benchmark results

Machine: Linux 7.0.0-48-generic aarch64, 4 CPUs. 20 tasks x 3 harnesses, 3 rounds.

## Start time, warm host (request to READY)

| Design | Starts | p50 | p95 | p50 load harness + mount | p50 boot | Disk written per start |
|---|---|---|---|---|---|---|
| A. fetch + unpack | 180 | 198 ms | 528 ms | 158.2 ms | 40 ms | 89.7 MB |
| B. copy from host cache | 180 | 77 ms | 149 ms | 27.0 ms | 49 ms | 89.7 MB |
| **Ours. shared overlay** | 180 | 39 ms | 51 ms | 0.2 ms | 39 ms | 4 KB |

## Start time by harness, p50

| Harness | Size | A. fetch | B. copy | Ours |
|---|---|---|---|---|
| node | 151.8 MB | 517 ms | 141 ms | 44 ms |
| python | 54.2 MB | 198 ms | 77 ms | 43 ms |
| go | 63.0 MB | 114 ms | 17 ms | 14 ms |

## Start time after the page cache is dropped, p50

| Design | Starts | p50 | p95 |
|---|---|---|---|
| A. fetch + unpack | 15 | 206 ms | 614 ms |
| B. copy from host cache | 15 | 98 ms | 230 ms |
| **Ours. shared overlay** | 15 | 67 ms | 102 ms |

## Whole matrix (60 starts, 4 at a time)

| Design | Wall time |
|---|---|
| A. fetch + unpack | 9.5 s |
| B. copy from host cache | 3.8 s |
| **Ours. shared overlay** | 2.1 s |

## Page cache for 8 live node sandboxes

| Design | Growth |
|---|---|
| B. copy from host cache | 775.1 MB |
| **Ours. shared overlay** | 214.3 MB |

## First use on a host (unpack only, no network)

| Image | Mean time |
|---|---|
| task | 267 ms |
| harness | 256 ms |

## Build and storage

| Design | Artifacts | Build time | Unpacked storage |
|---|---|---|---|
| Ours (and A, B) | 23 | 61.0 s | 981.0 MB |
| Prebuilt, shared layers | 23 + 60 | 89.8 s | about the same (46 unique layers) |
| Prebuilt, flat disk per pair | 60 | not built | 11,218.7 MB (calculated) |

## Cost of one change

| Change | Ours | New bytes (compressed) | Images rebuilt | Prebuilt (push not counted) | Images rebuilt |
|---|---|---|---|---|---|
| harness: node | 1.3 s | 1 KB | 1 | 22.2 s | 20 |
| harness: python | 0.9 s | 1 KB | 1 | 10.0 s | 20 |
| harness: go | 6.5 s | 61.7 MB | 1 | 11.0 s | 20 |
| task (1 text file) | 1.0 s | 0 KB | 1 | 2.3 s | 4 |

## Calculated for 1,000 x 10, with these image sizes

| Quantity | Value |
|---|---|
| Images to build, ours | 1,010 |
| Images to build, prebuilt | 10,000 (plus 1,010 sources) |
| Harness storage per host, ours | 896.8 MB |
| Flat prebuilt disks | 1.9 TB |
| Disk written by copy for one pass of 10,000 starts | 0.90 TB |
