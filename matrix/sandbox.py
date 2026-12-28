"""Start a sandbox. The only thing that differs between the designs is how the
harness gets into the root filesystem. Everything else is the same code.

  overlay   our design: mount the shared harness layers above the task layers
  copy      baseline B: copy the unpacked harness from the host cache
  fetch     baseline A: get the compressed harness and unpack it, with no cache
"""
import ctypes
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

# runc keeps the environment, and so any secret in it, in its config and state
# files. /dev/shm is memory, so those files never reach a disk.
RUN = Path("/dev/shm/matrix")
libc = ctypes.CDLL(None, use_errno=True)
DELIVERIES = ("fetch", "copy", "overlay")


def mount_overlay(lower, upper, work, target):
    opts = f"lowerdir={':'.join(map(str, lower))},upperdir={upper},workdir={work}".encode()
    if len(opts) >= 4096:  # mount(2) takes one page of options
        raise ValueError(f"too many layers: mount options need {len(opts)} bytes")
    if libc.mount(b"overlay", str(target).encode(), b"overlay", 0, opts):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(target))


class Sandbox:
    def __init__(self, store, task, harness, delivery="overlay", env=None):
        self.id = "mx-" + uuid.uuid4().hex[:10]
        self.dir = store.boxes / self.id
        self.upper, self.root = self.dir / "upper", self.dir / "rootfs"
        self.bundle = RUN / self.id
        self.runc = ["runc", "--root", str(RUN / "state")]
        self.proc = None
        self.times = {}
        # Resolve names to layer ids once. A later publish cannot change this sandbox.
        task_ids, pack_ids = store.image(task), store.image(harness)
        try:
            self._start(store, task_ids, pack_ids, delivery, env or {})
        except BaseException:
            self.stop()
            raise

    def _start(self, store, task_ids, pack_ids, delivery, env):
        t0 = time.perf_counter()
        lower = [store.ensure(i) for i in reversed(task_ids)]
        for d in (self.upper, self.root, self.dir / "work"):
            d.mkdir(parents=True)

        if delivery == "overlay":
            lower = [store.ensure(i) for i in reversed(pack_ids)] + lower
        elif delivery == "copy":
            for i in pack_ids:
                subprocess.run(["cp", "-a", "--reflink=auto", f"{store.ensure(i)}/.",
                                self.upper], check=True)
        elif delivery == "fetch":
            for i in pack_ids:
                subprocess.run(["tar", "-xzpf", store.blob(i), "-C", self.upper], check=True)
        else:
            raise ValueError(delivery)
        t1 = time.perf_counter()

        mount_overlay(lower, self.upper, self.dir / "work", self.root)
        t2 = time.perf_counter()

        name = next((self.root / "opt/harness").iterdir()).name
        spec = json.loads((self.root / "opt/harness" / name / "harness.json").read_text())
        self.bundle.mkdir(parents=True, mode=0o700)
        (self.bundle / "config.json").write_text(
            json.dumps(runc_config(self.root, spec["entry"], env)))
        self.proc = subprocess.Popen(
            [*self.runc, "run", "--bundle", str(self.bundle), self.id],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        line = self._wait_until_ready(spec.get("probe", {"send": [], "expect": "READY "}))
        t3 = time.perf_counter()
        self.ready = json.loads(line[line.index("{"):])
        self.times = {"deliver": t1 - t0, "mount": t2 - t1, "boot": t3 - t2, "total": t3 - t0}

    def _wait_until_ready(self, probe):
        """Send the harness its first messages, if it needs any, and return the
        output line that proves it is ready. Give up after 60 seconds."""
        timer = threading.Timer(60, self._kill)
        timer.start()
        output = []
        try:
            for message in probe["send"]:
                self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()
            for line in self.proc.stdout:
                if line.startswith(probe["expect"]):
                    return line
                output.append(line)
        except BrokenPipeError:
            output.append(self.proc.stdout.read())
        finally:
            timer.cancel()
        raise RuntimeError(f"harness did not start: {''.join(output)}")

    def _kill(self):
        subprocess.run([*self.runc, "delete", "--force", self.id], capture_output=True)

    def written_bytes(self):
        """Disk space that belongs to this sandbox alone."""
        return int(subprocess.check_output(["du", "-s", "-B1", self.upper]).split()[0])

    def stop(self):
        if self.proc:
            self._kill()
            self.proc.communicate()
        libc.umount2(str(self.root).encode(), 0)
        if os.path.ismount(self.root):
            raise RuntimeError(f"could not unmount {self.root}")
        shutil.rmtree(self.dir, ignore_errors=True)
        shutil.rmtree(self.bundle, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()


def runc_config(root, entry, env):
    base = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": "/root"}
    caps = ["CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_FOWNER", "CAP_KILL", "CAP_SETGID", "CAP_SETUID"]
    return {
        "ociVersion": "1.0.2",
        "process": {
            "user": {"uid": 0, "gid": 0}, "cwd": "/task", "args": entry,
            "env": [f"{k}={v}" for k, v in {**base, **env}.items()],
            "capabilities": {k: caps for k in ("bounding", "effective", "permitted")},
            "noNewPrivileges": True,
        },
        "root": {"path": str(root)},
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc"},
            {"destination": "/dev", "type": "tmpfs", "source": "tmpfs",
             "options": ["nosuid", "mode=755", "size=65536k"]},
        ],
        "linux": {"namespaces": [{"type": t} for t in
                                 ("pid", "mount", "ipc", "uts", "network")]},
    }
