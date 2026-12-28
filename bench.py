#!/usr/bin/env python3
"""Run the whole comparison. Writes results/raw.json and results/summary.md.

    sudo -E python3 bench.py [--tasks 20] [--rounds 3]
"""
import argparse
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from matrix import build
from matrix.build import HARNESSES, REPO, pack_name, task_name
from matrix.sandbox import DELIVERIES, Sandbox
from matrix.store import Store

MB = 1_000_000


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def drop_page_cache():
    os.sync()
    with open("/proc/sys/vm/drop_caches", "w") as f:
        f.write("3")


def cached_bytes():
    fields = dict(line.split(":") for line in open("/proc/meminfo"))
    return int(fields["Cached"].split()[0]) * 1024


def disk(path):
    return int(subprocess.check_output(["du", "-s", "-B1", path]).split()[0])


def start(store, i, harness, delivery):
    """Start one sandbox, check that it is correct, and stop it."""
    with Sandbox(store, task_name(i), pack_name(harness), delivery) as box:
        assert box.ready["task"] == box.ready["shellTask"] == f"task-{i:02d}", box.ready
        assert box.ready["harness"] == harness, box.ready
        load = box.times["deliver"] + box.times["mount"]
        return {"task": i, "harness": harness, "delivery": delivery,
                "written": box.written_bytes(), "load": load, **box.times}


def timed(fn, *args):
    t = time.perf_counter()
    value = fn(*args)
    return time.perf_counter() - t, value


def pct(rows, key, p):
    values = sorted(r[key] for r in rows)
    return values[min(len(values) - 1, int(len(values) * p))]


def bench_build(store, n):
    out = {"task_s": [], "pack_s": {}}
    for i in range(n):
        s = build.build_task(i)
        p, _ = timed(store.publish, task_name(i), "task")
        out["task_s"].append(s + p)
    for h in HARNESSES:
        s = build.build_pack(h)
        p, _ = timed(store.publish, pack_name(h), "harness")
        out["pack_s"][h] = s + p
    return out


def bench_first_use(store, n):
    """A host that has never seen the image: decompress and unpack (no network)."""
    groups = {"task": [store.image(task_name(i)) for i in range(n)],
              "harness": [store.image(pack_name(h)) for h in HARNESSES]}
    out = {}
    for kind, images in groups.items():
        out[kind] = []
        for layers in images:
            for layer in layers:
                store.evict(layer)
            out[kind].append(timed(lambda ids: [store.ensure(x) for x in ids], layers)[0])
    return out


def bench_starts(store, n, rounds):
    pairs = [(i, h, d) for i in range(n) for h in HARNESSES for d in DELIVERIES]
    rows = []
    for r in range(rounds):
        random.Random(r).shuffle(pairs)  # spread machine noise over all designs
        rows += [start(store, *p) for p in pairs]
    return rows


def bench_cold_cache(store, n):
    rows = []
    for i in range(0, n, max(1, n // 5)):
        for h in HARNESSES:
            for d in DELIVERIES:
                drop_page_cache()
                rows.append(start(store, i, h, d))
    return rows


def bench_parallel(store, n, workers):
    out = {}
    for d in DELIVERIES:
        os.sync()
        jobs = [(store, i, h, d) for i in range(n) for h in HARNESSES]
        with ThreadPoolExecutor(workers) as pool:
            out[d] = timed(lambda: list(pool.map(lambda j: start(*j), jobs)))[0]
    return out


def bench_memory(store, count):
    """Page cache growth for COUNT live sandboxes that run the same harness."""
    out = {}
    for d in ("copy", "overlay"):
        drop_page_cache()
        before = cached_bytes()
        boxes = [Sandbox(store, task_name(i), pack_name("node"), d) for i in range(count)]
        out[d] = cached_bytes() - before
        for b in boxes:
            b.stop()
    return out


def docker_layers(tag):
    return json.loads(subprocess.check_output(
        ["docker", "image", "inspect", "-f", "{{json .RootFS.Layers}}", tag]))


def bench_changes(store, n):
    """Cost of one change, for our design and for the prebuilt alternative."""
    out = {}
    build_all, tags = timed(lambda: [build.build_prebuilt(i, h)[0]
                                     for i in range(n) for h in HARNESSES])
    known = {x for t in tags for x in docker_layers(t)}
    out["prebuilt_build_s"] = build_all
    out["prebuilt_unique_layers"] = len(known)
    out["harness"] = {}
    for h in HARNESSES:
        s = build.build_pack(h, "v2")
        p, new = timed(store.publish, pack_name(h), "harness")
        rebuilt, _ = timed(lambda: [build.build_prebuilt(i, h) for i in range(n)])
        out["harness"][h] = {
            "ours_s": s + p,
            "ours_new_compressed": sum(store.blob(x).stat().st_size for x in new),
            "prebuilt_s": s + rebuilt}
        build.build_pack(h, "v1")
        store.publish(pack_name(h), "harness")
    s = build.build_task(0, "v2")
    p, new = timed(store.publish, task_name(0), "task")
    rebuilt, _ = timed(lambda: [build.build_prebuilt(0, h) for h in HARNESSES])
    out["task"] = {"ours_s": s + p,
                   "ours_new_compressed": sum(store.blob(x).stat().st_size for x in new),
                   "prebuilt_s": s + rebuilt}
    build.build_task(0)
    store.publish(task_name(0), "task")
    return out


def measure_storage(store, n):
    tasks = [store.image(task_name(i)) for i in range(n)]
    packs = [store.image(pack_name(h)) for h in HARNESSES]
    size = {x: disk(store.ensure(x)) for ids in tasks + packs for x in ids}
    task_flat = [sum(size[x] for x in ids) for ids in tasks]
    pack_flat = [sum(size[x] for x in ids) for ids in packs]
    return {
        "ours": sum(size.values()),
        "tasks_unique": sum(size[x] for x in {x for ids in tasks for x in ids}),
        "packs": dict(zip(HARNESSES, pack_flat)),
        "task_flat_mean": statistics.mean(task_flat),
        "prebuilt_flat": sum(t + p for t in task_flat for p in pack_flat)}


def summarize(raw):
    n, m = raw["config"]["tasks"], len(HARNESSES)
    ms = lambda x: f"{x * 1000:,.0f} ms"  # noqa: E731
    mb = lambda x: f"{x / MB:,.1f} MB" if x >= MB / 10 else f"{x / 1000:,.0f} KB"  # noqa: E731
    label = {"fetch": "A. fetch + unpack", "copy": "B. copy from host cache",
             "overlay": "**Ours. shared overlay**"}
    L = ["# Benchmark results", "",
         f"Machine: {raw['config']['machine']}, {raw['config']['cpus']} CPUs. "
         f"{n} tasks x {m} harnesses, {raw['config']['rounds']} rounds.", ""]

    def table(head, rows):
        L.extend(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)])
        L.extend("| " + " | ".join(map(str, r)) + " |" for r in rows)
        L.append("")

    L.append("## Start time, warm host (request to READY)\n")
    rows = []
    for d in DELIVERIES:
        r = [x for x in raw["starts"] if x["delivery"] == d]
        rows.append([label[d], len(r), ms(pct(r, "total", .5)), ms(pct(r, "total", .95)),
                     f"{pct(r, 'load', .5) * 1000:,.1f} ms", ms(pct(r, "boot", .5)),
                     mb(statistics.mean(x["written"] for x in r))])
    table(["Design", "Starts", "p50", "p95", "p50 load harness + mount", "p50 boot",
           "Disk written per start"], rows)

    L.append("## Start time by harness, p50\n")
    rows = []
    for h in HARNESSES:
        cell = [ms(pct([x for x in raw["starts"] if x["delivery"] == d and x["harness"] == h],
                       "total", .5)) for d in DELIVERIES]
        rows.append([h, mb(raw["storage"]["packs"][h]), *cell])
    table(["Harness", "Size", "A. fetch", "B. copy", "Ours"], rows)

    L.append("## Start time after the page cache is dropped, p50\n")
    table(["Design", "Starts", "p50", "p95"], [
        [label[d], len(r), ms(pct(r, "total", .5)), ms(pct(r, "total", .95))]
        for d in DELIVERIES for r in [[x for x in raw["cold"] if x["delivery"] == d]]])

    L.append(f"## Whole matrix ({n * m} starts, {raw['config']['workers']} at a time)\n")
    table(["Design", "Wall time"],
          [[label[d], f"{raw['parallel'][d]:.1f} s"] for d in DELIVERIES])

    L.append(f"## Page cache for {raw['config']['live']} live node sandboxes\n")
    table(["Design", "Growth"], [[label[d], mb(v)] for d, v in raw["memory"].items()])

    f = raw["first_use"]
    L.append("## First use on a host (unpack only, no network)\n")
    table(["Image", "Mean time"], [[k, ms(statistics.mean(v))] for k, v in f.items()])

    b, c, s = raw["build"], raw["changes"], raw["storage"]
    ours_build = sum(b["task_s"]) + sum(b["pack_s"].values())
    L.append("## Build and storage\n")
    table(["Design", "Artifacts", "Build time", "Unpacked storage"], [
        ["Ours (and A, B)", n + m, f"{ours_build:.1f} s", mb(s["ours"])],
        ["Prebuilt, shared layers", f"{n + m} + {n * m}",
         f"{ours_build + c['prebuilt_build_s']:.1f} s",
         f"about the same ({c['prebuilt_unique_layers']} unique layers)"],
        ["Prebuilt, flat disk per pair", n * m, "not built",
         mb(s["prebuilt_flat"]) + " (calculated)"]])

    L.append("## Cost of one change\n")
    rows = [[f"harness: {h}", f"{v['ours_s']:.1f} s", mb(v["ours_new_compressed"]), 1,
             f"{v['prebuilt_s']:.1f} s", n] for h, v in c["harness"].items()]
    t = c["task"]
    rows.append(["task (1 text file)", f"{t['ours_s']:.1f} s", mb(t["ours_new_compressed"]), 1,
                 f"{t['prebuilt_s']:.1f} s", 1 + m])
    table(["Change", "Ours", "New bytes (compressed)", "Images rebuilt",
           "Prebuilt (push not counted)", "Images rebuilt"], rows)

    copy_mean = statistics.mean(x["written"] for x in raw["starts"] if x["delivery"] == "copy")
    pack_mean = statistics.mean(s["packs"].values())
    L.append("## Calculated for 1,000 x 10, with these image sizes\n")
    table(["Quantity", "Value"], [
        ["Images to build, ours", "1,010"],
        ["Images to build, prebuilt", "10,000 (plus 1,010 sources)"],
        ["Harness storage per host, ours", mb(pack_mean * 10)],
        ["Flat prebuilt disks", f"{10_000 * (s['task_flat_mean'] + pack_mean) / 1e12:.1f} TB"],
        ["Disk written by copy for one pass of 10,000 starts", f"{10_000 * copy_mean / 1e12:.2f} TB"]])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=20)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--live", type=int, default=8)
    ap.add_argument("--root", default="/var/lib/matrix-bench")
    a = ap.parse_args()
    if os.geteuid():
        raise SystemExit("Run as root: overlay mounts need it.")
    a.live = min(a.live, a.tasks)

    shutil.rmtree(a.root, ignore_errors=True)
    subprocess.run(["docker", "builder", "prune", "-af"], check=True, capture_output=True)
    store = Store(a.root)
    raw = {"config": {**vars(a), "cpus": os.cpu_count(),
                      "machine": f"Linux {platform.release()} {platform.machine()}"}}
    log("build"); raw["build"] = bench_build(store, a.tasks)  # noqa: E702
    log("first use on a host"); raw["first_use"] = bench_first_use(store, a.tasks)  # noqa: E702
    log("storage"); raw["storage"] = measure_storage(store, a.tasks)  # noqa: E702
    log("warm starts"); raw["starts"] = bench_starts(store, a.tasks, a.rounds)  # noqa: E702
    log("cold page cache"); raw["cold"] = bench_cold_cache(store, a.tasks)  # noqa: E702
    log("whole matrix"); raw["parallel"] = bench_parallel(store, a.tasks, a.workers)  # noqa: E702
    log("memory"); raw["memory"] = bench_memory(store, a.live)  # noqa: E702
    log("changes"); raw["changes"] = bench_changes(store, a.tasks)  # noqa: E702
    out = REPO / "results"
    out.mkdir(exist_ok=True)
    (out / "raw.json").write_text(json.dumps(raw, indent=1))
    (out / "summary.md").write_text(summarize(raw))
    print(summarize(raw))


if __name__ == "__main__":
    main()
