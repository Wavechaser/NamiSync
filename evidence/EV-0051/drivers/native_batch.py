import subprocess
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
for n, repeats in [(10000,3),(30000,3),(100000,1)]:
    command = [sys.executable,'-B',str(here/'native.py'),'--n',str(n),
        '--repeats',str(repeats),'--label',f'native-random-{n}']
    subprocess.run(command, check=True, timeout=900, cwd=here.parent.parent)
