"""Do not build or distribute a wheel missing its native profiles or license notices."""
from pathlib import Path
import hashlib
import itertools
import json
from setuptools import setup
from setuptools.command.build_py import build_py

class VerifiedBuild(build_py):
    def run(self):
        data = Path(__file__).resolve().parent / "pluslib_extensions_cli" / "native_data"
        required = set()
        ids = ("custom-motions", "gain-scheduling", "wall-localization")
        keys = {"+".join(c) or "stock" for i in range(4) for c in itertools.combinations(ids,i)}
        try:
            for kernel in ("4.2.1","4.2.2"):
                x = json.loads((data / (kernel + ".json")).read_text())
                if set(x) != keys:
                    raise ValueError("Incomplete native profile matrix.")
                for profile, entries in x.items():
                    for path in set(entries) | set(x["stock"]):
                        a,b=entries.get(path), x["stock"].get(path)
                        if a != b:
                            required.update(v for v in (a,b) if v is not None)
            files={p.name for p in (data/"blobs").iterdir()}
            if files != required or any(hashlib.sha256((data/"blobs"/k).read_bytes()).hexdigest() != k for k in required):
                raise ValueError("Native payload contents do not match the complete build matrix.")
        except (OSError,ValueError,TypeError,KeyError) as e:
            raise RuntimeError("Run the documented native matrix build and scripts/pack_native.py for both kernels before building the v0.4 wheel.") from e
        super().run()
        packed = Path(self.build_lib) / "pluslib_extensions_cli" / "native_data" / "blobs"
        if {p.name for p in packed.iterdir()} != required:
            raise RuntimeError("Stale build output. Build from a clean scratch checkout.")

setup(cmdclass={"build_py": VerifiedBuild})
