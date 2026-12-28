#!/usr/bin/env python3
"""Build deterministic, header-only PROS ZIPs using the official create-template command."""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXTERNAL_TEMPLATE = "pros.conductor.templates.external_template.ExternalTemplate"


def build(package_file, destination, pros):
    cfg = json.loads(package_file.read_text(encoding="utf-8"))
    package = package_file.parent
    name, version = cfg["name"], cfg["version"]
    files = sorted(cfg["files"])
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9]+", name)
            or not re.fullmatch(r"(?:0|[1-9][0-9]*)[.](?:0|[1-9][0-9]*)[.](?:0|[1-9][0-9]*)", version)
            or cfg["id"] != package.name or package.is_symlink()):
        raise ValueError(f"Invalid package identity: {package_file}")
    for file in files:
        parts = file.split("/")
        if (parts[:2] != ["include", "pluslib_extensions"]
                or any(part in {"", ".", ".."} for part in parts)
                or "\\" in file or ":" in file
                or any(package.joinpath(*parts[:i]).is_symlink() for i in range(1, len(parts) + 1))
                or not (package / file).is_file()):
            raise ValueError(f"Invalid template file: {file}")
    payload_files = {f.relative_to(package).as_posix() for f in (package / "include").rglob("*")
                     if f.is_file() or f.is_symlink()}
    if (len(files) != len({f.casefold() for f in files}) or payload_files != set(files)):
        raise ValueError(f"Invalid template file list: {package_file}")
    archive = destination / f"{name}@{version}.zip"
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td) / archive.name
        cmd = [pros, "c", "create-template", str(package), name, version,
               "--kernels", cfg["supported_kernels"], "--target", cfg["target"],
               "--destination", str(raw)]
        for file in files:
            cmd.extend(["--system", file])
        subprocess.run(cmd, check=True)
        with zipfile.ZipFile(raw) as zin:
            expected = set(files + ["template.pros"])
            if len(zin.namelist()) != len(expected) or set(zin.namelist()) != expected:
                raise ValueError(f"Unexpected files from PROS: {zin.namelist()}")
            descriptor = json.loads(zin.read("template.pros"))
            state = descriptor["py/state"]
            for key in ("name", "version", "target", "supported_kernels"):
                if state[key] != cfg[key]:
                    raise ValueError(f"Template metadata mismatch: {key}")
            if (descriptor["py/object"] != EXTERNAL_TEMPLATE
                    or sorted(state["system_files"]) != files or state["user_files"]):
                raise ValueError("Unexpected PROS template metadata")
            # Preserve the CLI descriptor while sorting the unordered system-file list.
            state["system_files"] = files
            payload = {"template.pros": (json.dumps(descriptor, sort_keys=True, indent=4) + "\n").encode()}
            for file in files:
                actual = zin.read(file)
                if actual != (package / file).read_bytes():
                    raise ValueError(f"Packaged file differs: {file}")
                payload[file] = actual
        # The CLI assigns local timestamps and set iteration order to ZIP members.
        # Normalize these, without adding or modifying the installed files, for reproducible hashes.
        normalized = pathlib.Path(td) / "normalized.zip"
        with zipfile.ZipFile(normalized, "w", compression=zipfile.ZIP_STORED) as zout:
            for file in sorted(payload):
                info = zipfile.ZipInfo(file, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                zout.writestr(info, payload[file])
        archive.write_bytes(normalized.read_bytes())
    return archive


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pros", default="pros", help="Path to the official PROS CLI")
    p.add_argument("--output", type=pathlib.Path, default=ROOT / "dist")
    p.add_argument("--package", action="append", help="Only build this package ID; repeatable")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    manifests = sorted(ROOT.glob("packages/*/package.json"))
    chosen = set(args.package or [])
    if chosen:
        manifests = [m for m in manifests if m.parent.name in chosen]
        if {m.parent.name for m in manifests} != chosen:
            p.error("Unknown package ID")
    if not manifests:
        p.error("No packages found")
    installed_files = set()
    for manifest in manifests:
        cfg = json.loads(manifest.read_text(encoding="utf-8"))
        overlap = installed_files.intersection(f.casefold() for f in cfg["files"])
        if overlap:
            raise ValueError(f"Overlapping package files: {overlap}")
        installed_files.update(f.casefold() for f in cfg["files"])
    for manifest in manifests:
        archive = build(manifest, args.output, args.pros)
        print(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}")


if __name__ == "__main__":
    main()
