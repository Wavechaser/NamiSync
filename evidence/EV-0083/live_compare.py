"""Observe live and retained results separately from timing. Run without -O."""
import json, hashlib, os, subprocess, sys
from pathlib import Path
here=Path(__file__).resolve().parent
if not __debug__: raise RuntimeError('enable assertions')
if len(sys.argv)==2:
    report={}
    for case in ('executed','noauto','checked'):
        pair=[]
        for product in ('initial','o31'):
            out=subprocess.check_output([sys.executable,'-B',__file__,sys.argv[1],product,case],
                                        env=os.environ|{'PYTHONHASHSEED':'7'},text=True)
            pair.append(json.loads(out.splitlines()[-1]))
        assert pair[0]==pair[1], pair
        report[case]=pair[0]
    print(json.dumps(report,indent=1))
    sys.exit()
_,prefix,product,case=sys.argv
mode='executed' if case=='noauto' else case
sys.argv=[str(here/'measure.py'),product,'small',mode,f'{prefix}-{case}-{product}']
captures=[]
def observe(tid,after):
    task_state=reg._tasks[tid]
    v=(reg._inventory_views if inv else reg._plan_views)[tid]
    window=reg.get_inventory_window if inv else reg.get_plan_window
    seen={}
    details=0
    for offset in (0,256):
        w=window(tid,expected_revision=v.view_revision,offset=offset,limit=256)
        if inv:
            check=task_state.ordinary_integrity
            items={x['row_id']:x for x in w['integrity']['items']}
            revision,gap=check.revision,check.gap
        else:
            revision=task_state.execution_revision
            gap=(task_state.execution_gap_minimum,task_state.execution_gap_maximum)
        for i,row in enumerate(w['rows']):
            node=v.projection.node_for_id(row['node_id'])
            path=node.rel_path_key
            if inv:
                key=row['row_id']
                if key not in check.items: continue
                assert check.row_paths[key]==path
                assert items[key]==dict(check.items[key],row_id=key)
                facts=check.items[key]
                if i in (1,2,len(w['rows'])-1):
                    d=reg.get_inventory_detail(tid,expected_revision=v.view_revision,node_id=node.node_id)
                    assert d['disposition']=='current' and d['integrity']['items']==[items[key]]
                    details+=1
            else:
                key=row['operation_id']
                assert v.projection.operation_node_id_by_id[key]==node.node_id
                facts=dict(operation=task_state.execution_operation_results[key],
                           automatic_verification=task_state.execution_integrity_results.get(key))
                assert all(row['execution'][k]==val for k,val in facts.items())
                if after and i in (0,1,len(w['rows'])-1):
                    d=reg.get_execution_detail(tid,key,expected_execution_revision=revision)
                    assert d['disposition']=='current'
                    for k,val in facts.items():
                        if val is None: assert d[k] is None
                        else:
                            assert d[k].item_id==key
                            assert all(getattr(d[k],f)==x for f,x in val.items())
                    details+=1
            assert path not in seen
            seen[path]=facts
    assert len(seen)==(300 if inv else 303)
    assert not gap if inv else gap==(None,None)
    automatic=0 if inv else sum(x['automatic_verification'] is not None for x in seen.values())
    assert automatic==(300 if case=='executed' else 0)
    captures.append(dict(paths=len(seen),automatic=automatic,revision=revision,gap=gap,details=details,
                         sha256=hashlib.sha256(json.dumps(seen,sort_keys=True).encode()).hexdigest()))
driver=(here/'measure.py').read_text()
if case=='noauto':
    driver=driver.replace("verify_after_execute=mode=='executed'",'verify_after_execute=False')
line='            reg.release_terminal_session(start.task_id, start.session_id, rev)'
assert driver.count(line)==1
driver=driver.replace(line,"""            witness=start.task_id in (reg._inventory_views if inv else reg._plan_views)
            if witness: observe(start.task_id,False)
"""+line+"""
            if witness: observe(start.task_id,True)""")
exec(compile(driver,str(here/'measure.py'),'exec'))
assert len(captures)==2 and captures[0]['sha256']==captures[1]['sha256']
print(json.dumps(captures))
