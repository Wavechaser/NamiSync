"""Compare all published fields, positions and windows on the same mixed plan."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import os, sys
base = Path(__file__).resolve().parent
root = base/sys.argv[1]
os.environ['LOCALAPPDATA']=str(base)
sys.path[:0]=[str(root),str(root/'tests')]
from _db_fixtures import file_stat, operation, plan, _file
from namisync.core.models import DirRecord, EntryKind, MetadataSnapshot, UnsupportedRecord, UnsupportedReason, ScanWarning, ScanWarningCode
from namisync.core.planning import OperationKind as K, BlockedReason
from namisync.core.preflight import Verdict
from namisync.interfaces.web.plan_review import PlanReviewState
from namisync.workflows.models import PlanRequest, PlanArtifact
from namisync.workflows.plan_projection import build_plan_projection, apply_plan_projection_selection
from namisync.core.pathing import normalize_relative_path as key
from namisync.workflows.selection import derive_execution_selection
mark=MetadataSnapshot(0x400000,None)
def folder(p):
    return DirRecord(p,key(p),11,mark,None)
def file(p):
    return replace(_file(p,1),metadata=mark)
copied=operation(K.COPY,source_path='Cloud',target_path='Cloud',source=file_stat())
unchanged=operation(K.NOOP,source_path='same',target_path='same',source=file_stat(),target=file_stat())
blocked=replace(operation(K.NOOP,source_path='blocked',target_path='blocked'),blocked_reason=BlockedReason.UNSUPPORTED)
moves=tuple(operation(K.MOVE,source_path='New\\'+p,target_path='New\\'+p,prior_target_path='Prior\\Old\\'+p,target=file_stat()) for p in ('a','b'))
value=plan((copied,unchanged,blocked,*moves))
source=SimpleNamespace(files=(file('Cloud'),file('ignored.tmp')),directories=(folder('NEW'),),
     unsupported=(UnsupportedRecord('blocked',key('blocked'),UnsupportedReason.PLACEHOLDER,EntryKind.FILE,0x400000,13),),
     warnings=(ScanWarning(ScanWarningCode.ACCESS_DENIED,'Denied','read failed'),))
target=SimpleNamespace(files=(file('extra'),file('Prior\\Old\\a')),directories=(folder('Prior'),folder('Prior\\Old')),
     warnings=(ScanWarning(ScanWarningCode.DISAPPEARED,'Moved','gone'),),unsupported=())
request=PlanRequest('1'*32,value.source_root.path,value.target_root.path)
artifact=getattr(PlanArtifact,'from_scans',PlanArtifact)(request,source,target,value,Verdict(True,(),SimpleNamespace()))
view=build_plan_projection(request.request_id,artifact)
print(value.fingerprint)
for excluded in ((),(copied.op_id,),tuple(m.op_id for m in moves),()):
    decision=derive_execution_selection(value,user_deselected=frozenset(excluded))
    view=apply_plan_projection_selection(view,selected_operation_ids=decision.selection,
        exclusion_reasons={x.op_id:x.reason for x in decision.exclusions})
    state=PlanReviewState('task-'+'1'*32,request.request_id,view,0,'source','target')
    print(repr(view))
    print(repr(state.summary()))
    print(repr(state.window(expected_revision=0,offset=0,limit=256)))
