#!/usr/bin/env python3
"""CLI entry-point matrix using isolated projects; never connects to a robot."""
import argparse,hashlib,os,pathlib,shutil,subprocess,sys,tempfile
P=pathlib.Path
ids=['custom-motions','gain-scheduling','wall-localization']
def run(args,cwd,output=True):
    cp=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,text=True)
    if cp.returncode: raise RuntimeError(str(args)+'\n'+cp.stdout[-4000:]+cp.stderr[-4000:])
    return cp.stdout
def files(root):
    return {f.relative_to(root).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in root.rglob('*') if f.is_file() and f.relative_to(root).parts[0] not in ('bin','.d','compile_commands.json')}
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=P,required=True)
    p.add_argument('--cli',type=P,required=True)
    p.add_argument('--sample',type=P,required=True)
    p.add_argument('--plustune-emitter',type=P)
    p.add_argument('--temp-root',type=P)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(dir=a.temp_root) as tmp:
        robot=P(tmp)/'robot';shutil.copytree(a.base,robot)
        shutil.copy2(a.sample,robot/'src/main.cpp')
        (robot/'include/team-private.hpp').write_text('// preserved local edits\n')
        before=files(robot)
        base=robot/'include/lemlib/pose.hpp'
        saved=base.read_bytes();base.write_bytes(saved+b'\n// modified user header\n')
        snapshot=files(robot)
        trial=subprocess.run([a.cli,'install',ids[0]],cwd=robot,capture_output=True)
        assert trial.returncode!=0 and files(robot)==snapshot,'conflict mutated user files'
        base.write_bytes(saved)
        valid=run([a.cli,'install',ids[0],'--dry-run'],robot)
        assert files(robot)==before
        # A Gray-code cycle tests every combo from the same project and ends in stock.
        prior=0
        for m in [0,1,3,2,6,7,5,4,0]:
            if prior!=m:
                i=(prior^m).bit_length()-1
                run([a.cli,('install' if m&(1<<i) else 'remove'),ids[i]],robot)
            desired='+'.join(x for i,x in enumerate(ids) if m&(1<<i)) or 'stock'
            assert 'Native profile: '+desired in run([a.cli,'status'],robot)
            for f in ['src/main.cpp','include/team-private.hpp','include/main.h','project.pros','Makefile','common.mk','firmware/libpros.a']:
                assert hashlib.sha256((robot/f).read_bytes()).hexdigest()==before[f],f
            run(['pros','make','clean'],robot)
            run(['pros','make','--','-j4',f'EXTRA_CXXFLAGS=-DMARKET_TEST_MASK={m}'],robot)
            for f in ['hot.package.bin','cold.package.bin']: assert (robot/'bin'/f).stat().st_size>0
            print(a.base.name, 'link OK',desired,flush=True)
            if a.plustune_emitter and m in (1,7):
                mainfile=robot/'src/main.cpp'
                original=mainfile.read_bytes()
                try:
                    extra=('--fixed-only',) if m==1 else ()
                    src=subprocess.check_output([sys.executable,str(a.plustune_emitter.resolve()),*extra])
                    mainfile.write_bytes(src)
                    run(['pros','make','clean'],robot)
                    run(['pros','make','--','-j4'],robot)
                    assert (robot/'bin/hot.package.bin').stat().st_size>0
                    print(a.base.name,'real PlusTune C++ exports linked:',6 if extra else 18,flush=True)
                finally:
                    mainfile.write_bytes(original)
            prior=m
        after=files(robot)
        assert after==before,{k:(before.get(k),after.get(k)) for k in set(before)|set(after) if before.get(k)!=after.get(k)}
        print('Full stock round-trip verified, including all tracked inputs, kernel, source and native archive.',flush=True)
if __name__=='__main__': main()
