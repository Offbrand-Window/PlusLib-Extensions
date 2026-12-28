"""Run actual PlusTune simulator parity and original PlusLib PID stress against a composed checkout."""
from pathlib import Path
import subprocess,sys,os,tempfile
root,plusmap=map(lambda p: Path(p).resolve(),sys.argv[1:])
subprocess.run([sys.executable,str(plusmap/'engine/cpp/tests/check_pluslib.py'),str(root)],check=True)
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    # Only sgn is needed; use exactly the stock helper implementation, not a model.
    sign=next(s for s in (root/'include/lemlib/util.hpp').read_text().splitlines() if 'constexpr T sgn(T value)' in s)
    (d/'util.hpp').write_text('#pragma once\nnamespace lemlib {\n'+sign+'\n}\n')
    subprocess.run([os.environ.get('CXX','c++'),'-std=c++20','-g','-O1','-fno-omit-frame-pointer','-fsanitize=address,undefined','-I'+str(d),'-I'+str(root/'include/lemlib'),'-I'+str(root/'include'),str(root/'src/lemlib/pid.cpp'),str(Path(__file__).parent/'pid_schedule_stress.cpp'),'-o',str(d/'stress')],check=True)
    subprocess.run([str(d/'stress')],check=True)
