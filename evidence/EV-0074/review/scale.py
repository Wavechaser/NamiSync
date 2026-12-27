from common import *
from tools.performance import plan, inventory
from namisync.interfaces.web.inventory_review import InventoryReviewState
from namisync.workflows import PlanSortColumn, SortDirection

def measure(kind, case):
    is_plan = kind == "plan"
    prefix = f"{kind}-{case}"
    expected = inventory.CASES[case][0]
    if is_plan:
        artifact = plan.build_plan_fixture(information_heavy=case=="information-heavy")
        projection = plan.build_plan_projection(artifact.request.request_id, artifact)
        assert len(projection.nodes)==expected
        opener = lambda: plan.make_plan_review_state(artifact,projection=projection)
        query, criterion = "F099997", "copy"
    else:
        rows, warnings = inventory.fixture(case)
        projection = inventory.build_inventory_projection(1, rows, warnings)
        inventory.correctness(projection, rows, warnings, case)
        opener = lambda: InventoryReviewState("task-"+"1"*32, "f"*32,projection,r"C:\root",True,100000,0)
        query, criterion = "FILE099995", "verified"
    actions = [
        ("open", "", (), False),
        ("search", query, (), False),
        ("filter", "", (criterion,), False),
        ("clear", "", (), False),
        ("sort", "", (), True),
        ("filtered", query, (criterion,), True),
    ]
    if not is_plan:
        actions.insert(1,("select","",(),False))
    gc.collect()
    for i,(name,search,filters,sort) in enumerate(actions):
        key = f"{prefix}-{name}"
        if i==0:
            view = timed(key, opener)
            summary = view.summary()
        elif name=="select":
            summary = timed(key, view.set_selection,request_id=view.request_id,expected_revision=i-1,
                            node_id=projection.nodes[1].node_id,selected=True)
            assert summary["selected_file_count"]==5
        else:
            summary = timed(key, view.update, expected_revision=i-1,search_query=search,
                    filters=frozenset(filters), sort_column=PlanSortColumn.FILENAME if sort else PlanSortColumn.PATH,
                    sort_direction=SortDirection.DESCENDING if sort else SortDirection.ASCENDING,
                    collapse_node_id=None, collapsed=None)
        assert view.view_revision==i and summary["disposition"]==("applied" if is_plan and i else "current")
        count = summary["visible_row_count"]
        assert count>0, (key,count)
        if name in ("open","sort","clear"):
            assert count == (expected-1 if is_plan else expected), (key,count)
        windows = [view.window(expected_revision=i, offset=offset, limit=256)
                   for offset in (0, count//2, max(0,count-256))]
        if is_plan:
            anchors = [view.anchor(expected_revision=i,node_id=node.node_id)
                       for node in (projection.nodes[1],projection.nodes[60_000],projection.nodes[-1])]
            selection = view.selection_scope(expected_view_revision=i,expected_selection_revision=0)
            assert len(selection)==summary["scope_selectable_operation_count"]
        else:
            anchors = [view.row_anchor(expected_revision=i,row_id=row_id)
                       for row_id in ("1","50000","99996","100000")]
            selection = sorted(view.selected_row_ids)
        state = view._view
        check(key+"-scope",state.scope.selectable.tobytes()+state.scope.selected.tobytes())
        inspect_view(key,(state.order.ordered_source_positions,state.order.order_rank_by_source_position),
                     state.visible,summary,(windows,anchors),selection)
    finish(prefix)

measure(*sys.argv[2:])
