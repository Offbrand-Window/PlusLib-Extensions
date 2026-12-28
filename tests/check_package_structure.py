"""Fail closed if optional extension packages could overwrite each other or the base."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = ("include", "pluslib_extensions")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check_payload_path(path: str) -> None:
    # POSIX archives should be safe on Windows too. Reject alternate separators,
    # absolute paths, drive letters, ambiguous dot segments and Windows aliases.
    parts = path.split("/")
    require(tuple(parts[:2]) == PREFIX and len(parts) >= 3, f"Not an isolated extension path: {path!r}")
    require(all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) and p not in (".", "..")
                and not p.endswith(".") for p in parts), f"Unsafe payload path: {path!r}")
    for part in parts:
        stem = part.split(".")[0].upper()
        require(stem not in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                             *(f"LPT{i}" for i in range(1, 10))}, f"Reserved filename: {path!r}")
    require(PurePosixPath(path).as_posix() == path, f"Noncanonical path: {path!r}")


def check_nonoverlap(payloads: dict[str, set[str]]) -> None:
    assigned: dict[str, tuple[str, str]] = {}
    for package, paths in payloads.items():
        require(bool(paths), f"Empty package: {package}")
        for path in paths:
            check_payload_path(path)
            key = path.casefold()
            require(key not in assigned, f"Payload collision: {path} in {package} and {assigned.get(key)}")
            assigned[key] = (package, path)
    for key, (package, path) in assigned.items():
        parts = key.split("/")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            require(parent not in assigned, f"File-as-directory collision: {path} in {package}")


def source_payloads() -> dict[str, set[str]]:
    result = {}
    templates = set()
    for package in sorted((ROOT / "packages").iterdir()):
        require(package.is_dir() and not package.is_symlink(), f"Unexpected package entry: {package}")
        require(bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", package.name)), f"Invalid package ID: {package.name}")
        include = package / "include"
        require(include.is_dir() and not include.is_symlink(), f"Missing/linked include tree: {package.name}")
        paths = set()
        for child in include.rglob("*"):
            require(not child.is_symlink(), f"Symlink in package: {child}")
            if child.is_file():
                name = child.relative_to(package).as_posix()
                check_payload_path(name)
                paths.add(name)
            else:
                require(child.is_dir(), f"Unexpected source entry: {child}")
        manifest_path = package / "package.json"
        require(manifest_path.is_file() and not manifest_path.is_symlink(), f"Missing or linked manifest: {package.name}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        require(manifest["id"] == package.name, f"Manifest ID differs from directory: {package.name}")
        template = manifest["name"]
        require(isinstance(template, str) and bool(re.fullmatch(r"PlusLibExt[A-Za-z0-9]+", template)),
                f"Unsafe or core PROS template name: {template!r}")
        require(template.casefold() not in templates, f"Duplicate template name: {template}")
        templates.add(template.casefold())
        require(bool(re.fullmatch(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", manifest["version"])),
                f"Invalid version for {package.name}")
        require(manifest["target"] == "v5" and manifest["supported_kernels"] == ">=4.2.1,<4.3.0",
                f"Unexpected target or kernel range: {package.name}")
        files = manifest["files"]
        require(isinstance(files, list) and len(files) == len(set(files)) and set(files) == paths,
                f"Manifest/source payload mismatch: {package.name}")
        result[package.name] = paths
    require(bool(result), "No extensions found")
    check_nonoverlap(result)
    return result


def check_catalog(expected: dict[str, set[str]]) -> dict[str, dict]:
    catalog = json.loads((ROOT / "pluslib_extensions_cli" / "catalog.json").read_text(encoding="utf-8"))
    require(catalog.get("schema_version") == 1, "Unsupported marketplace catalog schema")
    records = {}
    for record in catalog["packages"]:
        slug = record["id"]
        require(slug in expected and slug not in records, f"Unexpected or duplicate catalog package: {slug}")
        manifest = json.loads((ROOT / "packages" / slug / "package.json").read_text(encoding="utf-8"))
        require(record["template"] == manifest["name"] and record["version"] == manifest["version"]
                and set(record["files"]) == expected[slug] and len(record["files"]) == len(expected[slug]),
                f"Catalog/source mismatch: {slug}")
        require(f"include/{record['header']}" in expected[slug], f"Unpackaged catalog header: {slug}")
        tag = f"{slug}-v{manifest['version']}"
        url = f"https://github.com/Offbrand-Window/PlusLib-Extensions/releases/download/{tag}/{manifest['name']}%40{manifest['version']}.zip"
        require(record["release_tag"] == tag and record["url"] == url, f"Unexpected release asset: {slug}")
        require(isinstance(record.get("sha256"), str) and bool(re.fullmatch(r"[0-9a-f]{64}", record["sha256"])),
                f"Missing or invalid archive checksum: {slug}")
        records[slug] = record
    require(set(records) == set(expected), "Catalog omits a package")
    return records


def check_archives(archive_dir: Path, expected: dict[str, set[str]], catalog: dict[str, dict]) -> None:
    actual = {}
    template_names = set()
    for archive in sorted(archive_dir.glob("*.zip")):
        with zipfile.ZipFile(archive) as package:
            infos = package.infolist()
            for info in infos:
                require(not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16),
                        f"Unexpected directory/symlink in {archive.name}: {info.filename}")
            names = [i.filename for i in infos]
            require(len(names) == len({n.casefold() for n in names}), f"Duplicate ZIP members: {archive.name}")
            require("template.pros" in names, f"Missing template metadata: {archive.name}")
            metadata = json.loads(package.read("template.pros"))
            require(set(metadata) == {"py/object", "py/state"} and
                    metadata.get("py/object") == "pros.conductor.templates.external_template.ExternalTemplate",
                    f"Unexpected template type: {archive.name}")
            metadata = metadata["py/state"]
            require(set(metadata) == {"metadata", "name", "supported_kernels", "system_files", "target", "user_files", "version"}
                    and metadata["metadata"] == {}, f"Unexpected template metadata fields: {archive.name}")
            template_name = metadata["name"]
            require(template_name.casefold() not in template_names, f"Duplicate PROS template name: {template_name}")
            template_names.add(template_name.casefold())
            require(metadata.get("target") == "v5", f"Wrong target: {archive.name}")
            require(not metadata.get("user_files"), f"Extension must not own user project files: {archive.name}")
            files = metadata.get("system_files")
            require(isinstance(files, list) and len(files) == len(set(files)), f"Invalid system_files: {archive.name}")
            paths = set(files)
            require(paths == set(names) - {"template.pros"}, f"ZIP payload/manifest mismatch: {archive.name}")
            matches = [slug for slug, payload in expected.items() if payload == paths]
            require(len(matches) == 1 and matches[0] not in actual, f"Unknown/duplicate archive payload: {archive.name}")
            slug = matches[0]
            require(hashlib.sha256(archive.read_bytes()).hexdigest() == catalog[slug]["sha256"],
                    f"Rebuilt archive checksum differs from catalog: {archive.name}")
            manifest = json.loads((ROOT / "packages" / slug / "package.json").read_text(encoding="utf-8"))
            require(all(metadata[k] == manifest[k] for k in ("name", "version", "target", "supported_kernels")),
                    f"Archive metadata differs from source: {archive.name}")
            require(archive.name == f"{manifest['name']}@{manifest['version']}.zip", f"Incorrect archive name: {archive.name}")
            for path in paths:
                require(package.read(path) == (ROOT / "packages" / slug / path).read_bytes(),
                        f"Packaged bytes differ from source: {archive.name}: {path}")
            actual[slug] = paths
    require(actual == expected, "Missing archive or source payload")
    check_nonoverlap(actual)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, help="Directory with freshly built PROS ZIPs")
    args = parser.parse_args()
    payloads = source_payloads()
    catalog = check_catalog(payloads)
    if args.archives is not None:
        check_archives(args.archives, payloads, catalog)
    print(f"PASS: {len(payloads)} independent extension payloads; no core or user paths")


if __name__ == "__main__":
    main()
