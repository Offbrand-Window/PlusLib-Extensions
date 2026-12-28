"""Explicit, opt-in PROS template installs from a bundled, versioned catalog."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
import zipfile


CATALOG_PATH = Path(__file__).with_name("catalog.json")
RELEASES = "https://github.com/Offbrand-Window/PlusLib-Extensions/releases/download"
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
         "github-releases.githubusercontent.com"}
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_EXPANDED = 64 * 1024 * 1024
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
PACKAGE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
TEMPLATE_NAME = re.compile(r"PlusLibExt[A-Za-z0-9]+\Z")
SHA256 = re.compile(r"[a-f0-9]{64}\Z")


class MarketplaceError(Exception):
    """An actionable install, validation, or invocation error."""


def require(ok, message):
    if not ok:
        raise MarketplaceError(message)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MarketplaceError(f"Could not read {path}: {exc}") from exc


def safe_relative(path):
    # Reject ambiguous or platform-specific archive paths, including Windows drive names.
    if not isinstance(path, str) or not path or "\\" in path or ":" in path or "\0" in path:
        return False
    parts = path.split("/")
    return all(p and p not in {".", ".."} and not p.endswith((".", " ")) for p in parts)


def load_catalog():
    catalog = read_json(CATALOG_PATH)
    require(isinstance(catalog, dict) and catalog.get("schema_version") == 1,
            "Unsupported bundled catalog version.")
    packages = catalog.get("packages")
    require(isinstance(packages, list), "Invalid bundled catalog.")
    result, templates, owned_paths = {}, set(), set()
    for p in packages:
        require(isinstance(p, dict), "Invalid package record.")
        for key in ("id", "name", "description", "template", "version", "release_tag", "url", "header"):
            require(isinstance(p.get(key), str) and bool(p[key]), f"Invalid package field {key}.")
        pid, template, version = p["id"], p["template"], p["version"]
        require(PACKAGE_ID.fullmatch(pid) and pid not in result, f"Invalid/duplicate package ID {pid}.")
        require(TEMPLATE_NAME.fullmatch(template) and template.casefold() not in templates,
                f"Invalid/duplicate extension template {template}.")
        require(VERSION.fullmatch(version), f"Invalid version for {pid}.")
        tag = f"{pid}-v{version}"
        expected_url = f"{RELEASES}/{tag}/{template}%40{version}.zip"
        require(p["release_tag"] == tag and p["url"] == expected_url, f"Invalid release URL for {pid}.")
        sha = p.get("sha256")
        require(sha is None or (isinstance(sha, str) and SHA256.fullmatch(sha)), f"Invalid checksum for {pid}.")
        for key in ("pluslib_versions", "kernel_versions"):
            versions = p.get(key)
            require(isinstance(versions, list) and versions and all(isinstance(v, str) and VERSION.fullmatch(v)
                    for v in versions), f"Invalid supported versions for {pid}.")
        files = p.get("files")
        require(isinstance(files, list) and files, f"Missing file allowlist for {pid}.")
        for f in files:
            require(safe_relative(f) and (f.startswith("include/pluslib_extensions/")
                    or f == f"firmware/{template}.a"), f"Unexpected package file {f!r}.")
            require(f.casefold() not in owned_paths, f"Overlapping package file {f}.")
            owned_paths.add(f.casefold())
        require(f"include/{p['header']}" in files, f"Header missing from package {pid}.")
        result[pid] = p
        templates.add(template.casefold())
    return result


def find_project(start=None, required=True):
    """Find the nearest project.pros (no implicit project creation)."""
    initial = Path(start or Path.cwd()).expanduser()
    require(initial.exists(), f"Project directory does not exist: {initial}")
    if initial.is_file():
        require(initial.name == "project.pros", f"Expected a PROS directory or project.pros: {initial}")
        initial = initial.parent
    require(initial.is_dir(), f"Not a directory: {initial}")
    initial = initial.resolve()
    for candidate in (initial, *initial.parents):
        marker = candidate / "project.pros"
        if marker.is_file():
            require(not marker.is_symlink(), "Refusing a symlinked project.pros.")
            return candidate
    if required or start:
        raise MarketplaceError("No project.pros found. Run inside an existing PROS project or pass --project PATH.")
    return None


def unwrap(obj, label):
    require(isinstance(obj, dict), f"Invalid {label} metadata.")
    value = obj.get("py/state", obj)
    require(isinstance(value, dict), f"Invalid {label} state.")
    return value


def project_templates(project):
    data = unwrap(read_json(project / "project.pros"), "project")
    require(data.get("target") == "v5", "This marketplace supports VEX V5 PROS projects only.")
    templates = data.get("templates")
    require(isinstance(templates, dict), "Invalid project template registry.")
    result = {}
    for name, obj in templates.items():
        template = unwrap(obj, f"template {name}")
        require(template.get("name", name) == name and isinstance(template.get("version"), str),
                f"Invalid installed template metadata: {name}")
        result[name] = template
    return result


def records_files(record):
    result = set()
    for field in ("system_files", "user_files"):
        paths = record.get(field, [])
        require(isinstance(paths, list) and all(isinstance(p, str) for p in paths),
                "Invalid installed template file list.")
        # Existing PROS metadata may use Windows separators, so normalize for ownership comparisons only.
        result.update(path.replace("\\", "/").casefold() for path in paths)
    return result


def check_requirements(pkg, templates):
    core, kernel = templates.get("PlusLib"), templates.get("kernel")
    vanilla = templates.get("LemLib")
    if vanilla is not None and core is None:
        require(vanilla["version"] == "0.5.6", "The supported stock version is LemLib 0.5.6.")
        require(kernel and kernel["version"] in pkg["kernel_versions"], "Unsupported PROS kernel.")
        return
    require(core is not None, "PlusLib is not installed. Use vanilla LemLib@0.5.6 or a supported legacy project.")
    require(core["version"] in pkg["pluslib_versions"], f"Unsupported PlusLib {core['version']}; tested versions: {', '.join(pkg['pluslib_versions'])}.")
    require(kernel and kernel["version"] in pkg["kernel_versions"], f"Unsupported PROS kernel; tested versions: {', '.join(pkg['kernel_versions'])}.")
    require("LemLib" not in templates, "Remove the conflicting LemLib template using PROS before using PlusLib extensions.")


def check_paths(project, pkg, templates, installing):
    expected = {name.casefold() for name in pkg["files"]}
    for name, record in templates.items():
        if name != pkg["template"]:
            overlap = records_files(record) & expected
            require(not overlap, f"File already belongs to {name}: {', '.join(sorted(overlap))}")
    if not installing:
        record = templates[pkg["template"]]
        require(record["version"] == pkg["version"] and records_files(record) == expected,
                "Installed template differs from this catalog; use its matching CLI version or remove it manually using PROS.")
    for rel in pkg["files"]:
        path = project
        for component in PurePosixPath(rel).parts:
            path = path / component
            require(not path.is_symlink(), f"Refusing to modify symlinked path: {path}")
        if installing:
            require(not path.exists(), f"Existing file would be overwritten: {path}")
        else:
            require(not path.exists() or path.is_file(), f"Expected a package file, not a directory: {path}")


def allowed_https(url):
    parsed = urlsplit(url)
    return (parsed.scheme == "https" and parsed.hostname in HOSTS and parsed.username is None and
            parsed.password is None and parsed.port in (None, 443))


class ReleaseRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(allowed_https(newurl), "GitHub release redirected to an untrusted host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(pkg, destination):
    sha = pkg.get("sha256")
    require(sha is not None, f"{pkg['id']} has no published checksum in this catalog yet. Update the marketplace when its release is available.")
    require(allowed_https(pkg["url"]), "Invalid release URL.")
    digest = hashlib.sha256()
    total = 0
    try:
        opener = build_opener(ReleaseRedirectHandler())
        with opener.open(pkg["url"], timeout=30) as source, destination.open("xb") as target:
            require(allowed_https(source.geturl()), "Invalid asset host.")
            for chunk in iter(lambda: source.read(65536), b""):
                total += len(chunk)
                require(total <= MAX_ARCHIVE, "Release asset is too large.")
                digest.update(chunk)
                target.write(chunk)
    except (OSError, URLError, ValueError) as exc:
        raise MarketplaceError(f"Download failed: {exc}") from exc
    require(digest.hexdigest() == sha, "Downloaded archive checksum mismatch. No template was installed.")


def inspect_archive(path, pkg):
    """Ensure PROS sees only this package's exact manifest and allowlisted files."""
    expected = set(pkg["files"])
    try:
        with zipfile.ZipFile(path) as archive:
            seen = set()
            actual = set()
            expanded = 0
            for member in archive.infolist():
                raw = member.filename.rstrip("/") if member.is_dir() else member.filename
                require(safe_relative(raw), f"Unsafe ZIP member {member.filename!r}.")
                require(raw.casefold() not in seen, f"Duplicate ZIP member: {raw}")
                seen.add(raw.casefold())
                mode = member.external_attr >> 16
                require(not stat.S_ISLNK(mode), f"ZIP contains symlink: {raw}")
                expanded += member.file_size
                require(expanded <= MAX_EXPANDED, "Expanded archive is too large.")
                if member.is_dir():
                    require(any(name.startswith(raw + "/") for name in expected), f"Unexpected ZIP directory: {raw}")
                else:
                    actual.add(raw)
            require(actual == expected | {"template.pros"}, "Release archive contains unexpected or missing files.")
            # PROS deserializes this manifest through jsonpickle, so prohibit unexpected types.
            manifest = json.loads(archive.read("template.pros"))
            require(isinstance(manifest, dict) and set(manifest) == {"py/object", "py/state"}
                    and manifest.get("py/object") == "pros.conductor.templates.external_template.ExternalTemplate",
                    "Unexpected PROS manifest object type.")
            meta = unwrap(manifest, "template")
            require(set(meta) == {"name", "version", "target", "supported_kernels", "metadata", "system_files", "user_files"}
                    and meta.get("metadata") == {}, "Unexpected manifest metadata.")
            require(meta.get("name") == pkg["template"] and meta.get("version") == pkg["version"]
                    and meta.get("target") == "v5", "Wrong template identity in release archive.")
            require(meta.get("supported_kernels") == ">=4.2.1,<4.3.0", "Unexpected template kernel compatibility.")
            system_files, user_files = meta.get("system_files"), meta.get("user_files", [])
            require(isinstance(system_files, list) and all(isinstance(p, str) for p in system_files)
                    and set(system_files) == expected and len(system_files) == len(expected)
                    and user_files == [], "Unexpected PROS system/user file list.")
            return {name: hashlib.sha256(archive.read(name)).hexdigest() for name in expected}
    except (OSError, ValueError, zipfile.BadZipFile, KeyError) as exc:
        raise MarketplaceError(f"Invalid extension archive: {exc}") from exc


def run_pros(project, *args):
    # No shell, no user-supplied templates, flags, or URLs. Use the installed CLI.
    executable = shutil.which("pros")
    require(executable is not None, "PROS CLI not found on PATH. Run from the PROS integrated terminal or install PROS CLI first.")
    require(Path(executable).suffix.lower() not in {".cmd", ".bat"},
            "A native PROS executable is required (not a shell/batch wrapper).")
    try:
        subprocess.run([executable, "c", *args], cwd=project, check=True, shell=False)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise MarketplaceError(f"PROS command failed: {exc}") from exc


def unchanged(before, after, except_name):
    return ({k: v for k, v in before.items() if k != except_name} ==
            {k: v for k, v in after.items() if k != except_name})


def install(project, pkg):
    before = project_templates(project)
    check_requirements(pkg, before)
    name, version = pkg["template"], pkg["version"]
    if name in before:
        require(before[name]["version"] == version, "A different extension version is installed. Remove it explicitly using the matching marketplace version first.")
        check_paths(project, pkg, before, installing=False)
        require(all((project / f).is_file() for f in pkg["files"]),
                "Extension is registered but files are missing. Remove and reinstall explicitly.")
        print(f"{pkg['id']} {version} is already installed.")
        return
    check_paths(project, pkg, before, installing=True)
    with tempfile.TemporaryDirectory(prefix="pluslib-extension-") as directory:
        archive = Path(directory) / f"{name}@{version}.zip"
        download(pkg, archive)
        expected_hashes = inspect_archive(archive, pkg)
        # Recheck local state before changing it. Never download a second archive via PROS.
        require(project_templates(project) == before, "Project templates changed during download. Try again.")
        check_paths(project, pkg, before, installing=True)
        run_pros(project, "fetch", str(archive))
        require(project_templates(project) == before, "Project templates changed during fetch. Try again.")
        check_paths(project, pkg, before, installing=True)
        run_pros(project, "apply", f"{name}@{version}", "--no-download", "--no-upgrade")
    after = project_templates(project)
    require(name in after and after[name]["version"] == version and unchanged(before, after, name),
            "PROS did not report a clean isolated install; inspect project.pros before retrying.")
    check_paths(project, pkg, after, installing=False)
    require(all((project / f).is_file() for f in pkg["files"]), "PROS did not install all package files.")
    for rel, expected in expected_hashes.items():
        require(hashlib.sha256((project / rel).read_bytes()).hexdigest() == expected,
                f"Installed file mismatch: {rel}. Inspect the PROS cache and project before retrying.")
    print(f"Installed {pkg['id']} {version}. Include \"{pkg['header']}\" only where you want to use it.")
    print("Run pros make after updating your robot code.")


def remove(project, pkg):
    before = project_templates(project)
    name = pkg["template"]
    if name not in before:
        print(f"{pkg['id']} is not installed.")
        return
    # Permit removal even when the core has already been uninstalled, so users can clean up.
    check_paths(project, pkg, before, installing=False)
    run_pros(project, "uninstall", f"{name}@{pkg['version']}", "--no-remove-empty-dirs")
    after = project_templates(project)
    require(name not in after and unchanged(before, after, name),
            "PROS did not report a clean isolated removal; inspect project.pros before retrying.")
    require(not any((project / f).exists() or (project / f).is_symlink() for f in pkg["files"]),
            "PROS removed the registry entry but left package files. Back up any edits and inspect the remaining files.")
    print(f"Removed {pkg['id']}. PlusLib and other templates are unchanged.")
    print("Remove any uses/includes of that extension before rebuilding.")


def show_list(packages, project=None, installed_only=False):
    entries = project_templates(project) if project is not None else {}
    count = 0
    for pkg in packages.values():
        installed = entries.get(pkg["template"])
        if installed_only and not installed:
            continue
        state = (f"installed {installed['version']}" if installed else
                 "not installed" if project is not None else "")
        status = f" ({state})" if state else ""
        availability = "" if pkg["sha256"] else " [release pending]"
        print(f"{pkg['id']:<22} {pkg['version']}{status}{availability}  {pkg['name']}")
        count += 1
    if count == 0:
        print("No marketplace extensions installed." if installed_only else "No extensions available.")


def show_info(pkg):
    print(f"{pkg['name']} ({pkg['id']}) v{pkg['version']}")
    print(pkg["description"])
    print(f"PROS template: {pkg['template']}@{pkg['version']}")
    print("Vanilla LemLib: 0.5.6")
    print(f"Legacy PlusLib versions: {', '.join(pkg['pluslib_versions'])}")
    print(f"PROS kernels: {', '.join(pkg['kernel_versions'])}")
    print(f"Header: {pkg['header']}")
    print(f"Release asset: {pkg['url']}")
    print(f"SHA-256: {pkg['sha256'] or 'release pending'}")


def main(argv=None):
    from . import native, helpers
    try:
        packages = load_catalog()
        p = argparse.ArgumentParser(prog="pluslib", description="Install opt-in native robot features; never uploads to hardware.")
        p.add_argument("--version", action="version", version="0.4.0")
        sub = p.add_subparsers(dest="command", required=True)
        for command in ("list", "installed", "status", "info", "install", "remove", "recover"):
            op = sub.add_parser(command)
            if command in {"info", "install", "remove"}:
                op.add_argument("package", choices=sorted(set(packages) | set(native.IDS)))
            if command != "info":
                op.add_argument("--project", metavar="PATH", help="Existing V5 PROS project; defaults to current directory")
            if command in {"install", "remove"}:
                op.add_argument("--dry-run", action="store_true", help="Validate and preview; write nothing")
        args = p.parse_args(argv)
        pid = getattr(args, "package", None)
        if args.command == "info":
            if pid in native.IDS:
                print(f"{pid} (v0.4.0): {native.IDS[pid]}")
                print("Requires LemLib 0.5.6 and PROS 4.2.1/4.2.2. Installs a matched native archive + headers; rebuild all consumers.")
            else:
                show_info(packages[pid])
            return 0
        project = find_project(args.project, required=args.command != "list")
        if args.command == "recover":
            if native.inspect(project, helpers.JOURNAL).exists():
                helpers.run(project, packages)
            else:
                native.transaction(project, recover=True)
            return 0
        if project:
            require(not native.inspect(project, helpers.JOURNAL).exists(), "Interrupted helper transaction. Run 'pluslib recover'.")
            require(not native.inspect(project, native.PENDING).exists(), "Interrupted native transaction. Run 'pluslib recover'.")
        if args.command in ("list", "installed", "status"):
            t = project_templates(project) if project else {}
            active = set()
            if "LemLib" in t:
                k, _ = native.kernel_for(project)
                key = native.read_state(project, k)
                if args.command == "status" or key != native.BASE:
                    active = native.transaction(project)
            elif project and native.inspect(project, native.STATE).exists():
                raise MarketplaceError("Native state exists without its matching LemLib installation. Restore the original template.")
            for n, desc in native.IDS.items():
                if n in active or args.command == "list":
                    print(f"{n:<22} 0.4.0 " + ("[installed] " if n in active else "") + desc)
            if args.command == "status":
                print("Native profile: " + (native.profile(active) if "LemLib" in t else "not a supported vanilla LemLib project"))
            if not (active and args.command != "list" and not any(g["template"] in t for g in packages.values())):
                show_list(packages, project, args.command != "list")
        elif pid in native.IDS:
            native.transaction(project, pid, remove=args.command == "remove", dry=args.dry_run)
        else:
            helpers.run(project, packages, packages[pid], remove=args.command == "remove", dry=args.dry_run)
        return 0
    except (MarketplaceError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Cancelled. Inspect project status before retrying.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
