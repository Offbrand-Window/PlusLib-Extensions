"""Verify PlusTune's real JS (and, on Mac, Swift) exports against an installed VEX project.
Usage: python3 check_exports.py /path/to/PlusTune /path/to/robot/include /path/to/arm-none-eabi-g++
Pass --out OUTPUT_DIRECTORY to retain emitted .cpp and compiled ARM .o objects.
"""
from pathlib import Path
import argparse,sys,subprocess,tempfile
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('tuner',type=Path);ap.add_argument('headers',type=Path);ap.add_argument('compiler');ap.add_argument('--out',type=Path)
args=ap.parse_args(); here=Path(__file__).resolve().parent
def run(*cmd):subprocess.run([str(x) for x in cmd],check=True)
def check(out):
    t=args.tuner.resolve(); out.mkdir(exist_ok=True,parents=True)
    run('node',here/'generate_exports.cjs',t/'portable/ui/app.js',out)
    if sys.platform=='darwin':
        swift=t/'app/Sources/PlusTune'
        run('swiftc',swift/'Models.swift',swift/'ResponseChart.swift',here/'generate_exports.swift','-o',out/'swift-export')
        run(out/'swift-export',out)
    paths=sorted(out.glob('*.cpp')); assert len(paths)==(18 if sys.platform=='darwin' else 9)
    for f in paths:
        # Generated snippets must continue to match the pinned, reviewed fixture set.
        baseline = here/'fixtures'/f.name
        assert f.read_bytes() == baseline.read_bytes(), f'export changed: {f.name}'
        run(args.compiler,'-std=gnu++23','-mthumb','-mcpu=cortex-a9','-mfpu=neon-fp16','-mfloat-abi=hard','-Wno-psabi','-I'+str(args.headers.resolve()),'-c',f,'-o',f.with_suffix('.o'))
    print(f'PASS: {len(paths)} real PlusTune C++ exports compiled to ARM objects')
if args.out:check(args.out.resolve())
else:
    with tempfile.TemporaryDirectory() as tmp:check(Path(tmp))
