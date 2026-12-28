#!/usr/bin/env python3
"""Rebuild PlusLib 0.4 native profiles from immutable, licensed upstream source.

Build input: upstream LemLib checkout, official release ZIP, PROS kernel template,
and the checked-in patches in features/. Output is an intermediate ZIP, consumed by
pack_native.py. It is not a template users should install with PROS Conductor.
"""
import argparse, hashlib, itertools, json, os, pathlib, shutil, subprocess, tempfile, zipfile
from pathlib import Path
SOURCE='3388145e0d90ee3c7c17d7267a30ef64367df4cb'
STOCK='396923f36e8bd0ba2b29dda786c3987026c1927ecfbaf036f3b01ef3faa1f472'
KERNEL_HASH={'4.2.1':'8c7c852eba35d289088f28db7205f06f10937bdc0297b57224dad788659db737',
             '4.2.2':'f019642af93dc3d164d1c3e67a2a7dc75c795ac6a4d550c9221c480e2e7f4899'}
FEATURES=['custom-motions','gain-scheduling','wall-localization']
def digest(data): return hashlib.sha256(data).hexdigest()
def run(*args,**kw): return subprocess.run(args,check=True,**kw)
def build(a, mask, out):
    selected=[s for i,s in enumerate(FEATURES) if mask & (1<<i)]
    name='+'.join(selected)
    with tempfile.TemporaryDirectory(dir=a.temp_root,prefix='profile-') as tmp:
        t=Path(tmp)
        # Only tracked files from the pinned commit, never uncommitted edits.
        run('git','-C',a.upstream,'archive','--format=zip','--output',str(t/'repo.zip'),SOURCE)
        with zipfile.ZipFile(t/'repo.zip') as z: z.extractall(t)
        for s in selected:
            patch='gain-scheduling-after-motion' if s=='gain-scheduling' and mask&1 else s
            run('git','apply','--whitespace=error',str(a.features/(patch+'.patch')),cwd=t)
        # Build against the chosen kernel's headers; leave the upstream library Makefile intact.
        version=(a.kernel_tree/'include/pros/version.h').read_text()
        if ('"'+a.kernel+'"') not in version: raise ValueError('wrong PROS kernel for '+a.kernel)
        shutil.rmtree(t/'include/pros')
        shutil.copytree(a.kernel_tree/'include/pros',t/'include/pros')
        shutil.copy2(a.kernel_tree/'include/api.h',t/'include/api.h')
        inc=t/'include/pluslib'; inc.mkdir(exist_ok=True)
        umbrella='#pragma once\n// Project credit: Bird’s Aren’t Real (RECF Team 3796B).\n#include "lemlib/api.hpp"\n'
        if mask&4: umbrella+='#include "pluslib/wall_localization.hpp"\n'
        for s in selected: umbrella+='#define PLUSLIB_HAS_'+s.replace('-','_').upper()+' 1\n'
        umbrella+='namespace pluslib = lemlib;\n'
        (inc/'api.hpp').write_text(umbrella,encoding='utf-8')
        # Absolute temporary directories and debug paths must not enter release binaries.
        flags='-g0 -ffile-prefix-map='+str(t.resolve())+'=.'
        env=dict(os.environ, SOURCE_DATE_EPOCH='0', LC_ALL='C', ZERO_AR_DATE='1')
        run('make','-j'+str(a.jobs),'library','EXTRA_CFLAGS='+flags,'EXTRA_CXXFLAGS='+flags,cwd=t,env=env)
        run('arm-none-eabi-ranlib','-D',str(t/'bin/LemLib.a'),env=env)
        with zipfile.ZipFile(a.stock) as z:
            files={n:z.read(n) for n in z.namelist() if n!='template.pros'}
            desc=json.loads(z.read('template.pros'))
        for n in [*files]:
            if n.startswith('include/'): files[n]=(t/n).read_bytes()
        for d in ['include/lemlib','include/pluslib']:
            for h in sorted((t/d).rglob('*.hpp')): files[str(h.relative_to(t).as_posix())]=h.read_bytes()
        files['firmware/LemLib.a']=(t/'bin/LemLib.a').read_bytes()
        desc['py/state'].update(version='0.5.6-pluslib.0.4.0.'+str(mask),supported_kernels='='+a.kernel,system_files=sorted(files))
        files['template.pros']=(json.dumps(desc,indent=2,sort_keys=True)+'\n').encode()
        final=out/(name+'.zip')
        with zipfile.ZipFile(final,'w') as z:
            for n,blob in sorted(files.items()):
                if str(t.resolve()).encode() in blob: raise ValueError('build path leaked into '+n)
                zi=zipfile.ZipInfo(n,(1980,1,1,0,0,0)); zi.create_system=3; zi.external_attr=0o100644<<16
                z.writestr(zi,blob,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        print(name, digest(final.read_bytes()),flush=True)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--upstream',type=Path,required=True)
    p.add_argument('--stock',type=Path,required=True)
    p.add_argument('--kernel-zip',type=Path,required=True)
    p.add_argument('--kernel',choices=['4.2.1','4.2.2'],required=True)
    p.add_argument('--features',type=Path,default=Path(__file__).resolve().parents[1]/'features')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--mask',type=int,choices=range(1,8),action='append')
    p.add_argument('--temp-root',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    a=p.parse_args()
    if digest(a.stock.read_bytes())!=STOCK: raise ValueError('stock release ZIP differs from official v0.5.6')
    a.features=a.features.resolve()
    out=a.out/a.kernel; out.mkdir(parents=True,exist_ok=True)
    if digest(a.kernel_zip.read_bytes())!=KERNEL_HASH[a.kernel]: raise ValueError('unexpected PROS kernel ZIP')
    if subprocess.check_output(['arm-none-eabi-g++','-dumpfullversion'],text=True).strip()!='14.3.1':
        raise ValueError('Release builds require Arm GNU Toolchain 14.3.Rel1 (GCC 14.3.1)')
    with tempfile.TemporaryDirectory(dir=a.temp_root,prefix='kernel-') as td:
        a.kernel_tree=Path(td)
        with zipfile.ZipFile(a.kernel_zip) as z:
            for name in z.namelist():
                if name=='include/api.h' or name.startswith('include/pros/'): z.extract(name,a.kernel_tree)
        for mask in a.mask or range(1,8): build(a,mask,out)
if __name__=='__main__': main()
