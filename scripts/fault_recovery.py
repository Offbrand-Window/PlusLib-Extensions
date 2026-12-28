"""Inject recoverable filesystem interruption into an installed marketplace in disposable PROS projects."""
import argparse, pathlib, shutil, subprocess, tempfile
from unittest.mock import patch
from pluslib_extensions_cli import native
from matrix import files
def main():
    p=argparse.ArgumentParser();p.add_argument('--base',type=pathlib.Path,required=True);p.add_argument('--cli',type=pathlib.Path,required=True)
    a=p.parse_args()
    for mode in ('ordinary failure','process interruption'):
        with tempfile.TemporaryDirectory() as td:
            project=pathlib.Path(td)/'robot'
            shutil.copytree(a.base,project)
            before=files(project)
            real=native.write_atomic
            writes=[]
            def interrupted(path,data):
                real(path,data)
                if not writes and path.name=='LemLib.a':
                    writes.append(path)
                    if mode=='ordinary failure': raise OSError('injected write failure')
                    else: raise SystemExit(91)
            with patch.object(native,'write_atomic',interrupted):
                try: native.transaction(project,'custom-motions')
                except (OSError,SystemExit): pass
            assert writes
            if mode=='process interruption':
                assert (project/native.PENDING).is_file()
                denied=subprocess.run([a.cli,'install','wall-localization'],cwd=project,capture_output=True)
                assert denied.returncode!=0
                subprocess.run([a.cli,'recover'],cwd=project,check=True)
            assert files(project)==before,'stock and user files did not match before/after '+mode
            print(a.base.name, mode, 'exact restoration verified.')
if __name__=='__main__': main()
