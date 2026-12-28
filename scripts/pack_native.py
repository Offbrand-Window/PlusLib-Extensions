"""Build a content-addressed install catalog from the verified ARM build matrix.

Run once for each supported kernel. The wheel consumes this generated directory;
the verified build's native source is not recompiled on a user's machine.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pluslib_extensions_cli import native

STOCK_SHA = "396923f36e8bd0ba2b29dda786c3987026c1927ecfbaf036f3b01ef3faa1f472"
MAX_BYTES = 100 * 1024 * 1024


def read_package(path):
    with zipfile.ZipFile(path) as f:
        files = {}
        total = 0
        for entry in f.infolist():
            if entry.is_dir() or entry.filename == "template.pros":
                continue
            total += entry.file_size
            if total > MAX_BYTES or entry.filename.casefold() in {p.casefold() for p in files}:
                raise ValueError(f"Unexpected size/duplicate files: {path}")
            files[entry.filename] = f.read(entry)
        return files


def build(kernel, stock, profiles, destination):
    if native.hash_file(stock) != STOCK_SHA:
        raise ValueError("Expected official LemLib v0.5.6 ZIP (published SHA-256).")
    base = read_package(stock)
    dest = Path(destination)
    blobs = dest / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    result = {}
    digests = lambda f: {p: hashlib.sha256(b).hexdigest() for p, b in f.items() if native.allowed(p)}
    result[native.BASE] = digests(base)
    for key in sorted(native.all_profiles() - {native.BASE}):
        payload = read_package(profiles / (key + ".zip"))
        if not set(base) <= set(payload):
            raise ValueError(f"{key}: missing stock template payload.")
        for p in set(base) | set(payload):
            old, new = base.get(p), payload.get(p)
            if old == new:
                continue
            if not native.allowed(p) or new is None:
                raise ValueError(f"{key}: non-native/user file changed: {p}")
            for b in (old, new):
                if b is not None:
                    sha = hashlib.sha256(b).hexdigest()
                    out = blobs / sha
                    if not out.exists():
                        out.write_bytes(b)
                    if native.hash_file(out) != sha:
                        raise ValueError(f"Corrupt native blob: {out}")
        result[key] = digests(payload)
        for required in ("firmware/LemLib.a", "include/pluslib/api.hpp"):
            if result[key].get(required) == result[native.BASE].get(required):
                raise ValueError(f"{key} missing replacement {required}")
    (dest / (kernel + ".json")).write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf8")
    print(f"{kernel}: seven non-empty combinations and stock verified.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", choices=native.KERNELS, required=True)
    p.add_argument("--stock", type=Path, required=True)
    p.add_argument("--profiles", type=Path, required=True)
    p.add_argument("--output", type=Path, default=native.DATA)
    args = p.parse_args()
    build(args.kernel, args.stock, args.profiles, args.output)
