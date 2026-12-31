"""Run with fixed hash seed and compare the printed digests across products."""
from pathlib import Path
import contextlib,io,runpy,hashlib,sys
base=Path(__file__).resolve().parent
with contextlib.redirect_stdout(io.StringIO()):
    r=runpy.run_path(str(base/'projection.py'))
from namisync.workflows import PlanSortColumn, SortDirection
from namisync.workflows.selection import derive_execution_selection
state=r['state']
value=r['value']
h=hashlib.sha256()
def capture():
    h.update(repr((state.projection,state.summary(),state.window(expected_revision=state.view_revision,offset=0,limit=256),
                   tuple(state.current_order.ordered_source_positions),tuple(state.current_order.order_rank_by_source_position),
                   tuple(state.current_sequence.visible_source_positions))).encode())
def revisions():
    return dict(expected_view_revision=state.view_revision,expected_selection_revision=state.selection_revision)
def change(ids):
    assert ids
    decision=derive_execution_selection(value,user_deselected=frozenset(ids))
    state.replace_selection(selected_operation_ids=decision.selection,exclusion_reasons={x.op_id:x.reason for x in decision.exclusions},
        selection_revision=state.selection_revision+1,requires_destructive_confirmation=False,irreversible_update_count=0,
        destructive_operation_count=0,irreversible_operation_count=0,destructive_operation_counts=dict(update=0,move_update=0,trash=0,delete=0),
        required_bytes='0')
    capture()
def sort(filters):
    state.update(expected_revision=state.view_revision,search_query='',filters=frozenset(filters),
        sort_column=PlanSortColumn.FILENAME,sort_direction=SortDirection.DESCENDING,collapse_node_id=None,collapsed=None)
    capture()
sort([])
folder=next(n for n in state.projection.nodes if n.display=='New')
change(state.selection_scope(**revisions(),node_id=folder.node_id))
for op,gesture in zip(r['moves'],('replace','extend')):
    state.mutate_highlight(expected_view_revision=state.view_revision,expected_highlight_revision=state.highlight_revision,
                           gesture=gesture,node_id=state.projection.operation_node_id_by_id[op.op_id])
scope=state.highlighted_selection_scope(**revisions(),expected_highlight_revision=state.highlight_revision)
assert set(scope)=={op.op_id for op in r['moves']}
change(scope)
sort(['copy'])
change(state.selection_scope(**revisions()))
sort([])
change(state.selection_scope(**revisions()))
print(h.hexdigest())
