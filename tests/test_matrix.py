"""Tests for the claims the design depends on. Run: sudo -E python3 -m unittest -v"""
import io
import os
import shutil
import tarfile
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from matrix import build
from matrix.build import HARNESSES, pack_name, task_name
from matrix.sandbox import DELIVERIES, Sandbox, mount_overlay
from matrix.store import Store, normalize, unpack

ROOT = "/var/lib/matrix-test"


def snapshot(path):
    """Every file under path, with its size, mode and change time."""
    return {str(p): (p.lstat().st_size, p.lstat().st_mode, p.lstat().st_ctime_ns)
            for p in Path(path).rglob("*")}


def layer(tmp, *members):
    """Make a tar layer. A member is (name, text) or (name, None, link target)."""
    path = Path(tmp) / "in.tar"
    with tarfile.open(path, "w") as tar:
        for name, text, *link in members:
            info = tarfile.TarInfo(name)
            if link:
                info.type, info.linkname = tarfile.SYMTYPE, link[0]
                tar.addfile(info)
            else:
                info.size = len(text)
                tar.addfile(info, io.BytesIO(text.encode()))
    return path


class SandboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shutil.rmtree(ROOT, ignore_errors=True)
        cls.store = Store(ROOT)
        for i in range(3):  # one task on each base image, Alpine (musl) included
            build.build_task(i)
            cls.store.publish(task_name(i), "task")
        for h in HARNESSES:
            build.build_pack(h)
            cls.store.publish(pack_name(h), "harness")

    def test_every_pair_starts_and_can_use_the_task_tools(self):
        for i in range(3):
            for h in HARNESSES:
                for d in DELIVERIES:
                    with self.subTest(task=i, harness=h, delivery=d):
                        with Sandbox(self.store, task_name(i), pack_name(h), d) as box:
                            self.assertEqual(box.ready["harness"], h)
                            self.assertEqual(box.ready["shellTask"], f"task-{i:02d}")

    def test_sandboxes_are_isolated_and_shared_layers_do_not_change(self):
        ids = self.store.image(task_name(0)) + self.store.image(pack_name("node"))
        before = {i: snapshot(self.store.ensure(i)) for i in ids}
        with Sandbox(self.store, task_name(0), pack_name("node")) as a, \
             Sandbox(self.store, task_name(0), pack_name("node")) as b:
            (a.root / "opt/harness/node/agent.js").write_text("changed")
            (a.root / "task/id").unlink()
            self.assertIn("READY", (b.root / "opt/harness/node/agent.js").read_text())
            self.assertEqual((b.root / "task/id").read_text(), "task-00\n")
        self.assertEqual(before, {i: snapshot(self.store.ensure(i)) for i in ids})

    def test_update_does_not_change_a_running_sandbox(self):
        try:
            with Sandbox(self.store, task_name(1), pack_name("python")) as old:
                build.build_pack("python", "v2")
                new_layers = self.store.publish(pack_name("python"), "harness")
                self.assertEqual(len(new_layers), 1)  # the runtime layer is reused
                with Sandbox(self.store, task_name(1), pack_name("python")) as new:
                    self.assertEqual(new.ready["version"], "v2")
                    version = "opt/harness/python/VERSION"
                    self.assertEqual((old.root / version).read_text().strip(), "v1")
        finally:
            build.build_pack("python", "v1")
            self.store.publish(pack_name("python"), "harness")

    def test_harness_does_not_leak_settings_into_task_commands(self):
        for h in HARNESSES:
            with Sandbox(self.store, task_name(1), pack_name(h)) as box:
                # Python itself sets LC_CTYPE for its children (PEP 538). It is harmless.
                names = {line.split("=")[0] for line in box.ready["env"]}
                self.assertFalse(names - {"PATH", "HOME", "PWD", "SHLVL", "_", "OLDPWD", "LC_CTYPE"}, h)

    def test_secret_given_at_start_never_reaches_disk(self):
        secret = "sk-test-not-a-real-key"
        with Sandbox(self.store, task_name(2), pack_name("node"),
                     env={"API_KEY": secret}) as box:
            self.assertIn(f"API_KEY={secret}", box.ready["env"])
            for p in Path(ROOT).rglob("*"):
                if p.is_file() and not p.is_symlink() and p.stat().st_size < 1_000_000 \
                        and box.root not in p.parents:
                    self.assertNotIn(secret.encode(), p.read_bytes(), p)

    def test_many_sandboxes_can_need_the_same_missing_layer(self):
        for i in self.store.image(pack_name("go")):
            self.store.evict(i)
        with ThreadPoolExecutor(8) as pool:
            boxes = list(pool.map(
                lambda i: Sandbox(self.store, task_name(i % 3), pack_name("go")), range(8)))
        for b in boxes:
            b.stop()
        self.assertEqual([p.name for p in self.store.layers.glob(".tmp-*")], [])

    def test_failed_start_leaves_nothing_behind(self):
        with self.assertRaises(ValueError):
            Sandbox(self.store, task_name(0), pack_name("go"), "unknown")
        self.assertEqual(list(self.store.boxes.iterdir()), [])


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir="/var/lib")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = Path(self.tmp) / "out.tar.gz"

    def test_harness_cannot_touch_task_files(self):
        with self.assertRaisesRegex(ValueError, "outside /opt/harness"):
            normalize(layer(self.tmp, ("usr/bin/git", "x")), self.out, "harness")

    def test_task_cannot_replace_the_harness(self):
        with self.assertRaisesRegex(ValueError, "inside /opt/harness"):
            normalize(layer(self.tmp, ("opt/harness/node/agent.js", "x")), self.out, "task")

    def test_links_cannot_leave_the_root_filesystem(self):
        with self.assertRaisesRegex(ValueError, "link leaves"):
            normalize(layer(self.tmp, ("a", None, "../../etc")), self.out, "task")
        normalize(layer(self.tmp, ("bin/sh", None, "/bin/busybox")), self.out, "task")
        with tarfile.open(self.out) as tar:
            self.assertEqual(tar.getmember("bin/sh").linkname, "busybox")

    def test_deleted_files_stay_deleted(self):
        dirs = {}
        for name, member in (("low", ("gone", "x")), ("high", (".wh.gone", ""))):
            normalize(layer(self.tmp, member), self.out, "task")
            dirs[name] = Path(self.tmp) / name
            dirs[name].mkdir()
            unpack(self.out, dirs[name])
        up, work, root = (Path(self.tmp) / d for d in ("up", "work", "root"))
        for d in (up, work, root):
            d.mkdir()
        mount_overlay([dirs["high"], dirs["low"]], up, work, root)
        try:
            self.assertEqual(os.listdir(root), [])
        finally:
            os.system(f"umount {root}")

    def test_too_many_layers_is_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "too many layers"):
            mount_overlay(["/var/lib/matrix/layers/0123456789ab"] * 200, "/u", "/w", "/m")


if __name__ == "__main__":
    unittest.main()
