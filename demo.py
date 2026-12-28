#!/usr/bin/env python3
"""Short live demo for the video: one pair, three ways to load the harness."""
import sys

from matrix import build
from matrix.build import pack_name, task_name
from matrix.sandbox import DELIVERIES, Sandbox
from matrix.store import Store

harness = sys.argv[1] if len(sys.argv) > 1 else "node"
store = Store("/var/lib/matrix-demo")
print("Building one Alpine task and one harness...")
build.build_task(0)
store.publish(task_name(0), "task")
build.build_pack(harness)
store.publish(pack_name(harness), "harness")
for image in (task_name(0), pack_name(harness)):
    for layer in store.image(image):
        store.ensure(layer)
print(f"\n{'design':<10}{'loading':>10}{'boot':>10}{'total':>10}{'written':>12}")
for d in DELIVERIES:
    with Sandbox(store, task_name(0), pack_name(harness), d) as box:
        t = {k: f"{v * 1000:.0f} ms" for k, v in box.times.items()}
        print(f"{d:<10}{t['deliver']:>10}{t['boot']:>10}{t['total']:>10}"
              f"{box.written_bytes() / 1e6:>9.1f} MB")
