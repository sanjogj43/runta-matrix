#!/usr/bin/env python3
"""Run the real OpenAI Codex CLI on all three base images, with all three designs.

    sudo python3 real_agent.py [--rounds 10] [--root DIR]

It needs no account and no key. Codex starts its app-server, and then runs one
shell command inside the task image. No model is called, and no task is solved.
"""
import argparse
import platform
import statistics

from matrix import build
from matrix.build import REPO, pack_name, task_name
from matrix.sandbox import DELIVERIES, Sandbox
from matrix.store import Store

ap = argparse.ArgumentParser()
ap.add_argument("--rounds", type=int, default=10)
ap.add_argument("--root", default="/var/lib/matrix-codex")
args = ap.parse_args()

store = Store(args.root)
print("Building three tasks and the Codex harness (the first run downloads Codex)...")
for i in range(3):
    build.build_task(i)
    store.publish(task_name(i), "task")
build.build_pack("codex")
store.publish(pack_name("codex"), "harness")
layers = [x for name in [*map(task_name, range(3)), pack_name("codex")] for x in store.image(name)]
for layer in layers:
    store.ensure(layer)
size = sum(f.stat().st_size for x in store.image(pack_name("codex"))
           for f in store.ensure(x).rglob("*") if f.is_file())

times = {d: [] for d in DELIVERIES}
loads = {d: [] for d in DELIVERIES}
systems = {}
for _ in range(args.rounds):
    for i in range(3):
        for d in DELIVERIES:
            with Sandbox(store, task_name(i), pack_name("codex"), d) as box:
                result = box.ready["result"]
                task, system = result["stdout"].split()
                assert result["exitCode"] == 0 and task == f"task-{i:02d}", box.ready
                systems[task] = system
                times[d].append(box.times["total"] * 1000)
                loads[d].append((box.times["deliver"] + box.times["mount"]) * 1000)

lines = ["# Real agent: OpenAI Codex CLI", "",
         f"Machine: Linux {platform.release()} {platform.machine()}. Harness: {size / 1e6:.0f} MB. "
         f"{len(times['overlay'])} starts per design. Files in `{args.root}`.", "",
         "Codex ran a command inside: " + ", ".join(f"{t} ({s})" for t, s in systems.items()) + ".",
         "", "| Design | Start, p50 | Load harness + mount, p50 |", "|---|---|---|"]
for d in DELIVERIES:
    lines.append(f"| {d} | {statistics.median(times[d]):,.0f} ms | {statistics.median(loads[d]):,.1f} ms |")
report = "\n".join(lines) + "\n"
(REPO / "results").mkdir(exist_ok=True)
(REPO / "results" / "codex.md").write_text(report)
print("\n" + report)
