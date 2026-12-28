#!/usr/bin/env python3
"""Check native motion/geometry, wall fusion, fixed/scheduled PID + PlusTune parity on host."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
LEMLIB = "3388145e0d90ee3c7c17d7267a30ef64367df4cb"
PLUSTUNE = "ca2507aacc482d53c93567bc55346a2d5a19e672"


def run(*args, cwd=None, env=None):
    subprocess.run(list(map(str,args)), cwd=cwd, env=env, check=True)


def revision(repo, want):
    actual = subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip()
    if actual != want:
        raise ValueError(f"Expected {repo.name} at {want}, found {actual}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--upstream", required=True, type=Path)
    p.add_argument("--plustune", required=True, type=Path)
    args=p.parse_args()
    revision(args.upstream, LEMLIB)
    revision(args.plustune, PLUSTUNE)
    env=dict(os.environ,SANITIZE="1")
    with tempfile.TemporaryDirectory(prefix="pluslib-native-regressions-") as scratch:
        s=Path(scratch)
        z=s/"vanilla.zip"
        run("git","-C",args.upstream,"archive","--format=zip","-o",z,LEMLIB)
        motion=s/"motion"
        wall=s/"wall"
        with zipfile.ZipFile(z) as arch:
            arch.extractall(motion)
            arch.extractall(wall)
        run("git","apply",ROOT/"features/wall-localization.patch",cwd=wall)
        run(sys.executable, ROOT/"tests/wall/run_wall.py",wall,env=env)
        run("git","apply",ROOT/"features/custom-motions.patch",cwd=motion)
        shutil.copytree(ROOT/"tests/motion/tests",motion/"tests",dirs_exist_ok=True)
        for path in ("host/run.py","scheduler/run.py"):
            run(sys.executable,motion/"tests"/path,cwd=motion,env=env)
        run(os.environ.get("CXX","c++"),"-std=c++17","-O2",motion/"tests/pursuit_geometry.cpp","-o",s/"geometry")
        run(s/"geometry")
        run("git","apply",ROOT/"features/gain-scheduling-after-motion.patch",cwd=motion)
        run(sys.executable,motion/"tests/host/run.py",cwd=motion,env=env)
        run(sys.executable, ROOT/"tests/plustune/check_pid.py", motion,args.plustune.resolve(),env=env)


if __name__ == "__main__":
    main()
