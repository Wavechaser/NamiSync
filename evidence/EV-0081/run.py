"""Freeze an exact commit plus a named overlay, then launch isolated children."""
import hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path
base = Path(__file__).resolve().parent
if sys.argv[1]=='freeze':
    _,_,name,ref,*files=sys.argv
    out=base/name
    out.mkdir()
    revision=subprocess.check_output(['git','rev-parse',ref],text=True).strip()
    archive=out/'input.zip'
    subprocess.run(['git','archive',revision,'--format=zip','-o',archive,'namisync','tests','tools'],check=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(out)
    hashes={}
    for f in files:
        shutil.copyfile(f,out/f)
        hashes[f]=hashlib.sha256((out/f).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    (out/'input.json').write_text(json.dumps([revision,hashes]))
else:
    _,fixture,tag,a,b,sequence,*modes=sys.argv
    for i,k in enumerate(sequence):
        for mode in modes:
            subprocess.run([sys.executable,'-B',base/'measure.py',a if k=='A' else b,fixture,mode,f'{tag}-{mode}-{k}{i+1}'],
                env=os.environ | {'PYTHONHASHSEED':'7'},check=True)
