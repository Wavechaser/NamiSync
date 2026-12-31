"""Record the populated field and mapping families separately from timing."""
from pathlib import Path
import sys,types,dataclasses,collections,gc,enum,json,datetime,os
here=Path(__file__).resolve().parent
source,mode,tag=sys.argv[1:]
def classify(reg):
    fields=collections.defaultdict(set)
    maps=collections.defaultdict(set)
    outside=set()
    todo=[(reg,'registry')]
    seen=set()
    while todo:
        obj,path=todo.pop()
        t=type(obj)
        if isinstance(obj,(type,enum.Enum)) or t in (int,float,bytes,str,bytearray,bool,type(None),datetime.datetime,datetime.timedelta):
            continue
        if t in (dict,types.MappingProxyType):
            if not obj: maps[path].add('empty')
            for k,v in obj.items():
                key=str(k) if t is dict and isinstance(k,str) and k.isidentifier() and len(k)<28 and not k.startswith('task') else f'<{type(k).__name__}>'
                maps[path].add(key+'->'+type(v).__name__)
        if id(obj) in seen: continue
        seen.add(id(obj))
        if t not in (tuple,list,dict,set,frozenset,types.MappingProxyType,collections.deque,types.SimpleNamespace,types.MethodType) and not t.__module__.startswith('namisync'):
            outside.add(t.__module__+'.'+t.__name__)
            continue
        if dataclasses.is_dataclass(obj):
            for f in dataclasses.fields(obj):
                v=getattr(obj,f.name)
                fields[t.__name__].add(f.name+('?' if v is None else '[]' if isinstance(v,(tuple,dict,list,set,frozenset)) and not v else ''))
                todo.append((v,t.__name__+'.'+f.name))
        elif t.__module__.startswith('namisync') and hasattr(obj,'__dict__'):
            for k,v in vars(obj).items():
                todo.append((v,t.__name__+'.'+k))
        elif t in (dict,types.MappingProxyType):
            for k,v in obj.items():
                todo.append((v,path+'[]'))
                todo.append((k,path+'.key'))
        else:
            todo.extend((v,path) for v in gc.get_referents(obj))
    report={'fields':{k:sorted(v) for k,v in fields.items()},'maps':{k:sorted(v) for k,v in maps.items()},'outside':sorted(outside)}
    (here/(tag+'.json')).write_text(json.dumps(report,sort_keys=True))
driver=here/'measure.py'
sys.argv=[str(driver),source,'small',mode,tag]
text=driver.read_text().replace('    reg.begin_close()','    classify(reg)\n    reg.begin_close()')
exec(compile(text,str(driver),'exec'))
