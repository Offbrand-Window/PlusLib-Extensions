#!/usr/bin/env python3
"""Install and link both optional libraries in fresh V5 projects; no firmware upload."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent


def run(pros, *args, cwd=None, env):
    command = [pros, *map(str, args)]
    print("+", *command, flush=True)
    subprocess.run(command, check=True, cwd=cwd, env=env)


def installed(project):
    return json.loads((project / "project.pros").read_text())["py/state"]["templates"]


def verify_template(project, archive):
    with zipfile.ZipFile(archive) as z:
        state = json.loads(z.read("template.pros"))["py/state"]
        template = installed(project)[state["name"]]
        assert template["version"] == state["version"]
        for file in state["system_files"]:
            assert (project / file).read_bytes() == z.read(file), file


def link(project, pros, env):
    run(pros, "make", "clean", cwd=project, env=env)
    run(pros, "make", cwd=project, env=env)
    outputs = list((project / "bin").glob("*.elf"))
    assert any(p.stat().st_size > 0 for p in outputs), "Missing linked ELF output"
    print("LINK PASS:", project.name, [p.name for p in outputs], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pros", default="pros")
    parser.add_argument("--kernel-zip", action="append", required=True, type=Path,
                        help="Official kernel@4.2.1.zip or kernel@4.2.2.zip; repeatable")
    parser.add_argument("--auto-grab", required=True, type=Path)
    parser.add_argument("--lift", required=True, type=Path)
    parser.add_argument("--core", type=Path, help="Optional PlusLib template ZIP to test separately")
    args = parser.parse_args()
    pros = shutil.which(args.pros)
    if not pros:
        parser.error("PROS CLI not found")
    with tempfile.TemporaryDirectory(prefix="pluslib-extension-smoke-") as tmp:
        root = Path(tmp)
        env = dict(os.environ, HOME=str(root / "home"), XDG_CONFIG_HOME=str(root / "config"),
                   XDG_DATA_HOME=str(root / "data"))
        (root / "home").mkdir()
        run(pros, "--use-analytics=False", env=env)
        archives = [p.resolve() for p in [*args.kernel_zip, args.auto_grab, args.lift] +
                    ([args.core] if args.core else [])]
        for archive in archives:
            run(pros, "c", "fetch", archive, env=env)
        for kernel in args.kernel_zip:
            version = kernel.stem.split("@")[-1]
            project = root / ("robot-" + version)
            run(pros, "c", "new-project", project, "v5", version, "--no-default-libs", env=env)
            for package, archive in (("PlusLibExtAutoGrab", args.auto_grab),
                                     ("PlusLibExtLiftCalibration", args.lift)):
                run(pros, "c", "apply", f"{package}@0.1.0", cwd=project, env=env)
                verify_template(project, archive)
            shutil.copyfile(HERE / "main.cpp", project / "src/main.cpp")
            link(project, pros, env)
            if args.core:
                core_version = args.core.stem.split("@")[-1]
                run(pros, "c", "apply", f"PlusLib@{core_version}", cwd=project, env=env)
                verify_template(project, args.core)
                verify_template(project, args.auto_grab)
                verify_template(project, args.lift)
                link(project, pros, env)
            # Removing either package must leave the other package/core unchanged.
            run(pros, "c", "uninstall", "PlusLibExtAutoGrab", cwd=project, env=env)
            assert "PlusLibExtAutoGrab" not in installed(project)
            assert not (project / "include/pluslib_extensions/auto_grab.hpp").exists()
            verify_template(project, args.lift)
            if args.core:
                verify_template(project, args.core)
            run(pros, "c", "uninstall", "PlusLibExtLiftCalibration", cwd=project, env=env)
            assert "PlusLibExtLiftCalibration" not in installed(project)
            assert not (project / "include/pluslib_extensions/lift_calibration.hpp").exists()
            if args.core:
                verify_template(project, args.core)
    print("PROS install/link/uninstall smoke tests passed")


if __name__ == "__main__":
    main()
