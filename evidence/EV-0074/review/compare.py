from common import *
from namisync.core.pathing import fold_validated_path
from namisync.workflows.comparison import ComparisonSnapshot, ComparisonSide, ComparisonRow
from namisync.workflows.node_tree import NodeTreeKind, NodeTreeMember, build_node_tree
from namisync.interfaces.web.comparison_review import ComparisonReview

def members():
    for i in range(150):
        folder = f"d{i:03d}"
        yield NodeTreeMember(folder, folder, fold_validated_path(folder), True)
        for n in range(i * 999, (i+1)*999):
            path = f"{folder}\\f{n:06d}.bin"
            yield NodeTreeMember(path, path, fold_validated_path(path))

def rows(tree):
    yield ComparisonRow(None, None, "same", 99_900)
    for node in tree.nodes[1:]:
        path = node.rel_path
        if node.is_container:
            side = ComparisonSide(path, "folder", None, 1, 0)
            yield ComparisonRow(side, side, "same", 666)
        else:
            n = int(path[-10:-4])
            side = ComparisonSide(path, "file", n%17, 1, 0)
            yield ComparisonRow(None if n%3 == 2 else side, None if n%3 == 1 else side,
                                ("same", "only-a", "only-b")[n%3], 0)

def fixture():
    tree = build_node_tree(tree_kind=NodeTreeKind.COMPARISON, scope_identity="1"*32, members=members())
    assert len(tree.nodes)==150001 and tree.nodes[-1].rel_path.endswith("f149849.bin")
    return ComparisonSnapshot(tree, tuple(rows(tree)), 1, True, False)

def measure(snapshot):
    actions = [
        ("open", 150000, "", (), False),
        ("search", 2, "F149848", (), False),
        ("only_a", 50100, "", ("only-a",), False),
        ("clear", 150000, "", (), False),
        ("sort", 150000, "", (), True),
        ("filtered", 2, "F149848", ("only-a",), True),
    ]
    nodes = snapshot.tree.nodes
    gc.collect()
    for i,(name,count,search,filters,sort) in enumerate(actions):
        if i==0:
            view = timed(name, ComparisonReview, snapshot)
            summary = view.summary()
        else:
            summary = timed(name, view.update, expected_revision=i-1, search_query=search,
                    filters=frozenset(filters), sort_column="a-size" if sort else "filename",
                    sort_direction="descending" if sort else "ascending", collapse_node_id=None,
                    collapsed=None, focus_node_id=None)
        assert view.revision==i and summary["total"]==count
        windows = [view.window(expected_revision=i,offset=offset,limit=4,anchor_node_id=anchor.node_id)
                   for offset,anchor in ((0,nodes[-1]),(count//2,nodes[count//2]),(max(0,count-4),nodes[-2]))]
        detail = view.detail(expected_revision=i,node_id=nodes[-2].node_id)
        assert detail["status"]=="only-a" and windows[-1]["anchor_visible_index"] is not None
        inspect_view("compare-"+name,view.order,view.visible,summary,windows,detail)
    report["total_ns"]=sum(report["samples"].values())
    finish("compare")
if __name__=="__main__":
    measure(fixture())
