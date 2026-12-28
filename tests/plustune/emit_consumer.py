"""Print a complete inert PROS test main.cpp for a DISPOSABLE project only.
No additional dependencies: uses byte-exact outputs of both real PlusTune exporters.
With --fixed-only, test fixed (unscheduled) exports without requiring the gain-scheduling extension.
"""
import argparse
from pathlib import Path
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--fixed-only',action='store_true')
fixed=ap.parse_args().fixed_only
files=sorted((Path(__file__).parent/'fixtures').glob('*-static.cpp' if fixed else '*.cpp'))
assert len(files)==(6 if fixed else 18)
print('#include "main.h"\n#include "pluslib/api.hpp"')
calls=[]
for i,f in enumerate(files):
    s=f.read_text(); h='#include "pluslib/api.hpp"'
    assert s.count(h)==1 and 'pluslib::PID tunedPID(' in s
    print(f'namespace fixture_{i} {{ // {f.name}\n'+s.replace(h,'')+'\n}')
    calls.append(f'probe = fixture_{i}::tunedPID.update(10.0f);')
print('volatile float probe;\nvoid initialize(){\n'+'\n'.join(calls)+'\n}\nvoid autonomous(){} void opcontrol(){} void disabled(){} void competition_initialize(){}')
