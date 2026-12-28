"""Layer store: one mocked remote registry, and one cache per host.

registry/blobs/<id>.tar.gz   compressed layers      (MOCK: a local directory)
registry/images/<name>.json  image name -> ordered layer ids, bottom first
layers/<id>/                 unpacked, read-only, shared by every sandbox

A layer id is the first 12 hex digits of the sha256 of the uncompressed source
layer (the OCI diff_id). Layers never change. Only image names move.
"""
import fcntl
import json
import os
import posixpath
import shutil
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path

PREFIX = "opt/harness"


def sh(*cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


class Store:
    def __init__(self, root="/var/lib/matrix"):
        self.root = Path(root)
        self.blobs = self.root / "registry/blobs"
        self.images = self.root / "registry/images"
        self.layers = self.root / "layers"
        self.boxes = self.root / "boxes"
        for d in (self.blobs, self.images, self.layers, self.boxes):
            d.mkdir(parents=True, exist_ok=True)

    # ---- publish ---------------------------------------------------------

    def publish(self, image, kind):
        """Copy a local Docker image into the registry. Return the new layer ids."""
        diff_ids = json.loads(sh("docker", "image", "inspect", "-f",
                                 "{{json .RootFS.Layers}}", image))
        ids = [d.split(":")[1][:12] for d in diff_ids]
        new = [i for i in dict.fromkeys(ids) if not self.blob(i).exists()]
        if new:
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                sh("docker", "save", "-o", f"{tmp}/image.tar", image)
                sh("tar", "-xf", f"{tmp}/image.tar", "-C", tmp)
                paths = json.loads((Path(tmp) / "manifest.json").read_text())[0]["Layers"]
                staged = {}
                for layer, path in zip(ids, paths, strict=True):
                    if layer in new:
                        staged[layer] = Path(tmp) / f"{layer}.gz"
                        normalize(Path(tmp) / path, staged[layer], kind)
                for layer, path in staged.items():
                    path.rename(self.blob(layer))
        self._write_json(self.image_file(image), {"kind": kind, "layers": ids})
        return new

    # ---- read ------------------------------------------------------------

    def blob(self, layer):
        return self.blobs / f"{layer}.tar.gz"

    def image_file(self, image):
        return self.images / (image.replace("/", "_").replace(":", "_") + ".json")

    def image(self, image):
        return json.loads(self.image_file(image).read_text())["layers"]

    def ensure(self, layer):
        """Return the unpacked layer. Fetch it if this host does not have it.
        Safe when many sandboxes ask for the same missing layer at once."""
        dst = self.layers / layer
        if dst.exists():
            return dst
        with open(self.layers / f".{layer}.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not dst.exists():
                tmp = Path(tempfile.mkdtemp(dir=self.layers, prefix=".tmp-"))
                try:
                    unpack(self.blob(layer), tmp)
                    tmp.chmod(0o755)
                    tmp.rename(dst)  # atomic: a half-unpacked layer is never visible
                except BaseException:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise
        return dst

    def evict(self, layer):
        shutil.rmtree(self.layers / layer, ignore_errors=True)

    @staticmethod
    def _write_json(path, value):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value))
        tmp.rename(path)


def normalize(src, dst, kind):
    """Copy one layer into the registry format, and check it on the way.

    Ownership: a harness owns /opt/harness and nothing else, and a task never
    touches /opt/harness. So a harness cannot hide or change a task file.

    Links: images are untrusted and we unpack them on the host. Absolute links
    (/bin/sh -> /bin/busybox) become relative ones, which mean the same inside
    the sandbox. A link that leaves the root filesystem is an error.
    """
    with tarfile.open(src) as tar, tarfile.open(dst, "w:gz", compresslevel=6) as out:
        for m in tar:
            name = posixpath.normpath(m.name).lstrip("/")
            if name == ".." or name.startswith("../"):
                raise ValueError(f"path leaves the root filesystem: {m.name}")
            inside = name == PREFIX or name.startswith(PREFIX + "/")
            parent = m.isdir() and name in (".", "opt")
            if kind == "harness" and not (inside or parent):
                raise ValueError(f"harness layer writes outside /{PREFIX}: {name}")
            if kind == "task" and inside:
                raise ValueError(f"task layer writes inside /{PREFIX}: {name}")
            if m.issym():
                here = posixpath.dirname(name) or "."
                if m.linkname.startswith("/"):
                    target = posixpath.normpath(m.linkname).lstrip("/") or "."
                    m.linkname = posixpath.relpath(target, here)
                elif posixpath.normpath(posixpath.join(here, m.linkname)).startswith(".."):
                    raise ValueError(f"link leaves the root filesystem: {name}")
                m.pax_headers.pop("linkpath", None)
            out.addfile(m, tar.extractfile(m) if m.isreg() else None)


def unpack(blob, dst):
    subprocess.run(["tar", "-xzpf", blob, "-C", dst, "--numeric-owner"], check=True)
    # OCI records a deletion as a file named .wh.<name>. Overlayfs needs a 0/0
    # character device, or an xattr when a whole directory is replaced.
    for here, _, files in os.walk(dst):
        for f in files:
            if f == ".wh..wh..opq":
                os.unlink(f"{here}/{f}")
                os.setxattr(here, "trusted.overlay.opaque", b"y")
            elif f.startswith(".wh."):
                os.unlink(f"{here}/{f}")
                os.mknod(f"{here}/{f[4:]}", stat.S_IFCHR, os.makedev(0, 0))
