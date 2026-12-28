#!/usr/bin/env python3
"""Run against a patched LemLib v0.5.6 source tree: python3 run_wall.py /path/to/tree."""
import os, subprocess, sys, tempfile
from pathlib import Path
here = Path(__file__).resolve().parent
root = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='pluslib-wall-test-') as temp:
    d = Path(temp)
    for name in ('pros/rtos.hpp', 'pros/rtos.h', 'pros/misc.hpp', 'pros/misc.h', 'pros/imu.hpp',
                 'pros/motors.h', 'pros/motors.hpp','pros/motor_group.hpp','pros/adi.hpp','pros/rotation.hpp',
                 'lemlib/logger/logger.hpp'):
        f = d/name
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_text('#pragma once\n#include "pros_mock.hpp"\n')
    fmt = d/'fmt/core.h'
    fmt.parent.mkdir()
    fmt.write_text('#pragma once\n#include <string>\nnamespace fmt {template<class...T> std::string format(T&&...){return {};}}\n')
    files = [root/'src/lemlib'/n for n in ('pose.cpp','pid.cpp','util.cpp','timer.cpp','exitcondition.cpp','chassis/chassis.cpp','chassis/odom.cpp')]
    exe=d/'wall-tests'
    cmd = [os.environ.get('CXX','c++'), '-std=c++23','-pthread','-O1','-g','-fsanitize=address,undefined',
           '-fno-omit-frame-pointer', '-I'+str(d),'-I'+str(here),'-Iinclude','-Iinclude/lemlib',
           '-include',str(here/'pros_mock.hpp'),*files,here/'distance_checks.cpp','-o',exe]
    subprocess.run(cmd,cwd=root,check=True)
    subprocess.run([exe],cwd=root,check=True,timeout=30)
