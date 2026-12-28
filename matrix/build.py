"""Build the sample matrix with Docker: N task images, 3 harness packs."""
import json
import os
import random
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HARNESSES = ("node", "python", "go")


def bases():
    return json.loads(Path(os.environ.get("MATRIX_BASES", REPO / "bases.json")).read_text())


def docker_build(tag, context, dockerfile, **args):
    cmd = ["docker", "build", "-q", "--provenance=false", "-t", tag, "-f", str(dockerfile)]
    for k, v in args.items():
        cmd += ["--build-arg", f"{k}={v}"]
    start = time.perf_counter()
    result = subprocess.run([*cmd, str(context)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return time.perf_counter() - start


def task_name(i):
    return f"matrix/task-{i:02d}:latest"


def pack_name(harness):
    return f"matrix/pack-{harness}:latest"


def build_task(i, version="v1"):
    """A real base image, plus a MOCK task: its own files, 5 to 40 MB of data."""
    ctx = REPO / ".build" / f"task-{i:02d}"
    ctx.mkdir(parents=True, exist_ok=True)
    rng = random.Random(f"{i}")
    (ctx / "repo.bin").write_bytes(rng.randbytes(rng.randint(5, 40) * 1_000_000))
    (ctx / "id").write_text(f"task-{i:02d}\n")
    (ctx / "instruction.md").write_text(f"Fix the bug in task {i}. ({version})\n")
    base = bases()["tasks"][i % len(bases()["tasks"])]
    (ctx / "Dockerfile").write_text(
        f"FROM {base}\nCOPY repo.bin /task/\nCOPY id instruction.md /task/\n")
    return docker_build(task_name(i), ctx, ctx / "Dockerfile")


def build_pack(harness, version="v1"):
    return docker_build(pack_name(harness), REPO / "harnesses",
                        REPO / "harnesses" / harness / "Dockerfile",
                        BASE=bases()[harness], VERSION=version)


def build_prebuilt(i, harness):
    """The main alternative: one ready image for each pair. COPY --link makes the
    harness layer the same for all tasks, which is the best case for this design."""
    ctx = REPO / ".build" / "prebuilt"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "Dockerfile").write_text(
        "ARG TASK\nARG PACK\nFROM ${PACK} AS pack\nFROM ${TASK}\n"
        "COPY --link --from=pack /opt/harness /opt/harness\n")
    tag = f"matrix/pair-{i:02d}-{harness}:latest"
    return tag, docker_build(tag, ctx, ctx / "Dockerfile",
                             TASK=task_name(i), PACK=pack_name(harness))
