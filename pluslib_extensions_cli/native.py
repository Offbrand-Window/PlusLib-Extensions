"""Select complete, ABI-matched header/archive sets. No code generation on the robot."""
from contextlib import contextmanager
import hashlib
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile

from .cli import MarketplaceError, require, read_json, project_templates, records_files, safe_relative, SHA256

IDS = {
    "custom-motions": "Native path/pose pursuit, waypoint overrides, natural headings, heading lock and signed distance.",
    "gain-scheduling": "Fixed or scheduled chassis and standalone PIDs, compatible with PlusTune C++ exports.",
    "wall-localization": "Optional distance-sensor wall resets or EKF, configured once and toggled on demand.",
}
KERNELS = ("4.2.1", "4.2.2")
DATA = Path(__file__).with_name("native_data")
STATE = ".pluslib-marketplace.json"
PENDING = ".pluslib-marketplace.pending.json"
BASE = "stock"
SCHEMA = 1


def profile(features):
    return "+".join(sorted(features)) or BASE


def all_profiles():
    return {profile(items) for n in range(len(IDS) + 1) for items in itertools.combinations(IDS, n)}


def allowed(rel):
    return (safe_relative(rel) and (rel == "firmware/LemLib.a" or
            (rel.startswith(("include/lemlib/", "include/pluslib/")) and
             re.fullmatch(r"[A-Za-z0-9_./-]+\.(?:h|hpp)", rel))))


def inspect(project, rel):
    """Disallow symlinks/reparse points or a nonregular destination at every component."""
    path = project
    parts = PurePosixPath(rel).parts
    for i, component in enumerate(parts):
        path = path / component
        try:
            mode = path.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(mode.st_mode) and not (getattr(mode, "st_file_attributes", 0) & 1024),
                f"Refusing linked path: {path}")
        require(stat.S_ISREG(mode.st_mode) if i == len(parts) - 1 else stat.S_ISDIR(mode.st_mode),
                f"Unexpected file type: {path}")
    return path


def hash_file(path):
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def catalog(kernel):
    index = DATA / (kernel + ".json")
    require(index.is_file(), "No native build catalog in this installation. Install the complete v0.4.0 release wheel.")
    data = read_json(index)
    require(isinstance(data, dict) and set(data) == all_profiles(), "Incomplete native build catalog.")
    for entries in data.values():
        require(isinstance(entries, dict) and len({p.casefold() for p in entries}) == len(entries) and "firmware/LemLib.a" in entries and all(
            allowed(p) and isinstance(sha, str) and SHA256.fullmatch(sha) for p, sha in entries.items()
        ), "Invalid native build file list.")
    return data


def record(kernel, key):
    return {"format": SCHEMA, "marketplace": "0.4.0", "kernel": kernel, "profile": key}


def read_state(project, kernel):
    path = inspect(project, STATE)
    if not path.exists():
        return BASE
    row = read_json(path)
    require(isinstance(row, dict) and isinstance(row.get("profile"), str) and
            row["profile"] in all_profiles() - {BASE} and row == record(kernel, row["profile"]),
            "Unsupported or mismatched marketplace state. Use the matching CLI and kernel.")
    return row["profile"]


@contextmanager
def lock(project):
    # Lock the project directory identity, not project.pros (Conductor may replace it).
    # The Windows mutex is non-persistent and does not deny reads of project.pros.
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        lib = ctypes.WinDLL("kernel32", use_last_error=True)
        lib.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        lib.CreateMutexW.restype = wintypes.HANDLE
        lib.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        lib.WaitForSingleObject.restype = wintypes.DWORD
        lib.ReleaseMutex.argtypes = lib.CloseHandle.argtypes = [wintypes.HANDLE]
        key = hashlib.sha256(os.path.normcase(str(project.resolve())).encode()).hexdigest()
        mutex = lib.CreateMutexW(None, False, "Local\\PlusLibMarketplace-" + key)
        require(mutex, "Unable to create project mutex.")
        try:
            require(lib.WaitForSingleObject(mutex, 0) in (0, 128), "Another operation holds the project lock.")
            try:
                yield
            finally:
                lib.ReleaseMutex(mutex)
        finally:
            lib.CloseHandle(mutex)
    else:
        import fcntl
        fd = os.open(project, os.O_RDONLY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise MarketplaceError("Another operation holds the project lock.") from exc
            yield
        finally:
            os.close(fd)


def kernel_for(project):
    t = project_templates(project)
    require("PlusLib" not in t, "Native v0.4 features require vanilla LemLib, not the legacy PlusLib fork.")
    require(t.get("LemLib", {}).get("version") == "0.5.6", "Install official LemLib 0.5.6 first.")
    kernel = t.get("kernel", {}).get("version")
    require(kernel in KERNELS, "Supported V5 PROS kernels: 4.2.1, 4.2.2.")
    return kernel, t


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pluslib-tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if os.name != "nt":
            mode = (stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644) & 0o777
            os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_json(path, data):
    write_atomic(path, (json.dumps(data, sort_keys=True) + "\n").encode())


def check_ownership(templates, index, paths):
    base = {p.casefold() for p in index[BASE]}
    owned = records_files(templates["LemLib"])
    require(base <= owned, "Stock LemLib registry does not own its expected native files.")
    for name, info in templates.items():
        if name != "LemLib":
            require(not records_files(info).intersection(p.casefold() for p in paths),
                    f"Native files overlap installed template {name}.")
    require(not any(p.casefold() in owned - base for p in paths), "Unexpected overlapping LemLib ownership.")


def apply_set(project, index, old, new, templates, *, recover=False, dry=False):
    source, target = index[old], index[new]
    # Check both the archive and all stock/selected API headers before writing anything.
    paths = sorted({path for manifest in index.values() for path in manifest})
    check_ownership(templates, index, paths)
    def check(p):
        path = inspect(project, p)
        value = hash_file(path)
        good = (source.get(p), target.get(p)) if recover else (source.get(p),)
        require(value in good, f"Unexpected local file or missing content: {p}. Back up edits and restore the expected bytes; nothing will overwrite that file.")
        return path, value
    for p in paths:
        check(p)
    # Verify every needed blob prior to changes; filesystem writes are journaled below.
    blobs = {}
    for p in paths:
        if source.get(p) == target.get(p):
            continue
        for sha in (target.get(p), source.get(p)):
            if not sha or sha in blobs:
                continue
            file = DATA / "blobs" / sha
            require(file.is_file() and hash_file(file) == sha, f"Missing/corrupt marketplace payload for {p}. Reinstall the verified wheel.")
            blobs[sha] = file
    if dry or old == new:
        return
    for p in paths:
        if source.get(p) == target.get(p):
            continue
        path, value = check(p)
        sha = target.get(p)
        if value != sha:
            if sha is None:
                path.unlink()
            else:
                data = blobs[sha].read_bytes()
                require(hashlib.sha256(data).hexdigest() == sha, f"Payload changed during installation: {p}")
                write_atomic(path, data)
            require(hash_file(path) == sha, f"File verification failed: {p}")


def set_state(project, kernel, profile_key):
    state = inspect(project, STATE)
    if profile_key == BASE:
        if state.exists():
            state.unlink()
    else:
        write_json(state, record(kernel, profile_key))


def transaction(project, package=None, *, remove=False, dry=False, recover=False):
    with lock(project):
        from .helpers import JOURNAL
        require(not inspect(project, JOURNAL).exists(), "Interrupted helper transaction. Run 'pluslib recover'.")
        kernel, templates = kernel_for(project)
        index = catalog(kernel)
        old = read_state(project, kernel)
        pending = inspect(project, PENDING)
        if recover:
            if not pending.exists():
                print("No interrupted native transaction.")
                return
            row = read_json(pending)
            require(isinstance(row, dict) and set(row) == {"from", "to", "kernel", "format"} and
                    row["format"] == SCHEMA and row["kernel"] == kernel and
                    all(isinstance(row[k], str) and row[k] in index for k in ("from", "to")) and
                    old in (row["from"], row["to"]), "Unrecognized recovery journal; refusing to change files.")
            apply_set(project, index, row["to"], row["from"], templates, recover=True)
            set_state(project, kernel, row["from"])
            pending.unlink()
            print("Rolled back the interrupted transaction. Clean and rebuild before use.")
            return
        require(not pending.exists(), "Interrupted native transaction. Run 'pluslib recover' before continuing.")
        ids = set() if old == BASE else set(old.split("+"))
        if package is None:  # actual status, not just bookkeeping
            apply_set(project, index, old, old, templates, dry=True)
            return ids
        require(package in IDS, "Unknown native feature.")
        if remove:
            ids.discard(package)
        else:
            ids.add(package)
        new = profile(ids)
        apply_set(project, index, old, new, templates, dry=True)
        if old == new:
            print(f"Already in requested profile: {new}.")
            return
        print(f"LemLib 0.5.6 native profile: {old} -> {new}")
        if dry:
            print("Dry run: no files changed.")
            return
        write_json(pending, {"format": SCHEMA, "kernel": kernel, "from": old, "to": new})
        try:
            apply_set(project, index, old, new, templates)
            set_state(project, kernel, new)
        except (Exception, KeyboardInterrupt):
            apply_set(project, index, new, old, templates, recover=True)
            set_state(project, kernel, old)
            pending.unlink()
            raise
        pending.unlink()
        print("Verified native headers and archive. Run 'pros make clean' then 'pros make' before use.")
