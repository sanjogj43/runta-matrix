# Run every agent on every task

Store each agent harness once, as read-only layers. When a sandbox starts, mount
those layers on top of the task image. N tasks and M harnesses need N + M
images, not N x M, and a start copies nothing.

![Task images and agent harnesses are checked and stored once. A host keeps one
read-only copy of each layer and mounts it into every sandbox. Each sandbox adds
only its own writable layer.](docs/design.svg)

The diagram shows the 1,000 x 10 target. This repo builds and measures 20 tasks
x 3 sample harnesses, plus Codex, on one machine. A local folder stands in for
the registry.

## Result

20 tasks x 3 harnesses, 180 starts per design, in a 4-CPU arm64 Linux VM on a
MacBook Air:

| | A. fetch | B. copy | Ours |
|---|---|---|---|
| Start, p50 | 193 ms | 71 ms | **38 ms** |
| Start, p95 | 539 ms | 163 ms | **47 ms** |
| Time to load the harness and mount, p50 | 154 ms | 30 ms | **0.2 ms** |
| Disk written per start | 94 MB | 94 MB | **12 KB** |

The rest of our 38 ms is the container and the harness booting. This design
cannot reduce that part. All results: [results/summary.md](results/summary.md).

**The same test on XFS**, where `cp` can share disk blocks, p50:

| Harness | B. copy | Ours |
|---|---|---|
| All | 77 ms | 39 ms |
| node (3,000+ files) | 141 ms | 44 ms |
| go (one large file) | 17 ms | 14 ms |

Shared blocks do not help the median much, most likely because B must still create every
file. With one large file, B is almost as fast as ours. All XFS results:
[results/xfs/summary.md](results/xfs/summary.md). Its "Disk written per start"
comes from `du`, which counts shared blocks as new, so it is too high for B.

**The real Codex CLI**, one 312 MB file, 30 starts per design, p50:

| Filesystem | A. fetch | B. copy | Ours |
|---|---|---|---|
| VM default disk | 1,098 ms | 119 ms | **65 ms** |
| XFS | 1,141 ms | 125 ms | **102 ms** |

On XFS, loading Codex took 1.0 ms with B and 0.2 ms with ours, so loading is
almost a tie. This is the case where our design gains least: a harness that is
one file, on a filesystem that shares blocks. Results:
[results/codex.md](results/codex.md) and [results/xfs/codex.md](results/xfs/codex.md).

## Run it

You need Linux, root, Docker (with `runc`) and Python 3.10 or later. There are
no Python packages to install. The first run downloads the base images.

On a Mac, use a Linux VM:

```
brew install lima
limactl start --name=runta --cpus=4 --memory=4 --disk=60 template://docker-rootful
limactl copy -r <path to this repo> runta:/tmp/
limactl shell --workdir /tmp runta
mv /tmp/runta-matrix ~/ && cd ~/runta-matrix
```

Then, on Linux or inside the VM:

```
sudo python3 -m unittest -v         # tests
sudo python3 demo.py                # one pair, three designs
sudo python3 real_agent.py          # the real Codex CLI, writes results/codex.md
sudo python3 bench.py               # 20 x 3 matrix, writes results/
sudo python3 bench.py --tasks 4 --rounds 1   # short version
```

If the machine cannot reach Docker Hub (x86_64 only, needs node, python3 and
go): run `scripts/offline_bases.sh` and pass the path it prints:
`sudo MATRIX_BASES=<path> python3 bench.py`.

To repeat the XFS test:

```
sudo apt-get install -y xfsprogs
sudo truncate -s 20G /var/lib/xfs.img && sudo mkfs.xfs -f /var/lib/xfs.img
sudo mkdir -p /mnt/xfs && sudo mount -o loop /var/lib/xfs.img /mnt/xfs
sudo python3 bench.py --root /mnt/xfs/bench
```

Each run replaces the files in `results/`, so copy them first.

`bench.py` clears the Docker build cache, so that build times are real.

## What is compared

| Design | What happens at each start |
|---|---|
| A. `fetch` | Unpack the compressed harness into the sandbox. No cache. |
| B. `copy` | Copy the unpacked harness from a cache on the host. |
| **`overlay` (ours)** | Mount the shared harness layers. |
| Prebuilt | One image per pair. Build and change cost only. |

A, B and ours use the same launcher code. Only the loading step is different.
A reads from local disk with no network time and no `npm install`, so a real
install at start is slower than A.

The whole-matrix time includes stopping and deleting each sandbox. The page
cache numbers can be reclaimed by the kernel; they show how much is duplicated.

## Real and mocked

| Real | Mocked |
|---|---|
| Alpine and Debian base images | Task contents: 5 to 40 MB of random data |
| Node, Python and Go runtimes | The agents: they boot, load code, read the task, run one shell command and print READY. They call no model. |
| OCI layers, overlayfs, runc sandboxes | The registry: a local directory |
| Start, build, storage and change measurements | microVMs: containers are used instead |

**One real agent.** `real_agent.py` runs the real OpenAI Codex CLI on Alpine,
Debian 12 and Debian 13. Codex starts its app-server and runs a shell command
inside the task image. It needs no account or key. It calls no model and solves
no task. It is separate from the 20 x 3 benchmark, which uses the mock agents.

## Files

| File | Purpose |
|---|---|
| `matrix/store.py` | Publishes, checks and unpacks layers |
| `matrix/sandbox.py` | Starts a sandbox with one of the three designs |
| `matrix/build.py` | Builds tasks, harness packs and prebuilt pairs |
| `harnesses/` | The three sample packs, and Codex. `bundle.sh` adds the libraries each one needs |
| `bench.py` | The benchmark |
| `real_agent.py` | Runs the real Codex CLI with all three designs |
| `tests/` | Tests for the claims the design depends on |

## Rules that make it work

1. **A harness owns `/opt/harness` and nothing else.** Publishing fails if a
   harness writes elsewhere, or if a task writes there.
2. **A harness brings its own libraries**, including libc. So a harness built on
   Debian runs on Alpine.
3. **Layers never change.** An update publishes new layers and moves the name.
   Sandboxes that are already running keep the old ones.

## Known limits

- A dynamic harness starts through its own loader (`ld.so`). A program that
  restarts itself through `/proc/self/exe` gets the loader instead. A real pack
  should set the loader path in the binary with `patchelf`.
- The task image must have `/bin/sh` for the harness to run shell commands.
- Old layers are never deleted. A real host needs garbage collection.
- The sandbox runs as root in a container. It is a test tool, not a security
  boundary.
