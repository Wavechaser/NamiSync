"""Replay the preserved B13b probes from the repository root, without the old worktree."""
import ast
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path.cwd()
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "tests/interfaces/web"), str(ROOT / "tests")]
from _frontend_test_support import _node_executable, run_node_probe

ASSETS = "namisync/interfaces/web/assets"


def run(folder, source, *args):
    probe = folder / "probe.mjs"
    original = source.splitlines()[2]
    source = source.replace(original, f'const T = "{folder.as_posix()}/tests/assets/";')
    probe.write_text(source, encoding="utf-8")
    result = run_node_probe([_node_executable(), probe, folder / ASSETS, *args], timeout=20)
    print(result.stdout, end="")
    if result.returncode:
        raise RuntimeError(result.stderr)


def edits():
    # Read only the literal edits. Never run the old worktree/scratch management.
    tree = ast.parse((HERE / "mutate.py").read_text(encoding="utf-8"))
    values = {s.targets[0].id: s.value for s in tree.body
              if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name)}

    class Substitute(ast.NodeTransformer):
        def visit_Name(self, node):
            if node.id != "SAVE_SETTLE":
                raise ValueError(node.id)
            return values[node.id]

    return ast.literal_eval(Substitute().visit(values["MUTATIONS"]))


(ROOT / "build").mkdir(exist_ok=True)
review = (HERE / "review_probe.mjs").read_text(encoding="utf-8")
demo = (HERE / "mutant_demo.mjs").read_text(encoding="utf-8")
for revision in ("1c957044", "52417c47"):
    print(revision)
    with tempfile.TemporaryDirectory(dir="build") as scratch:
        folder = Path(scratch).resolve()
        archive = subprocess.check_output([
            "git", "archive", "--format=zip", revision, ASSETS,
            "tests/assets/asset_modules.mjs", "tests/assets/fake_dom.mjs",
        ])
        with zipfile.ZipFile(io.BytesIO(archive)) as files:
            files.extractall(folder)
        if revision == "52417c47":
            # Only the unchanged Setup scenarios. Settings no longer hosts presets.
            run(folder, review.split("// R2:")[0] + "// R4:" +
                review.split("// R4:")[1].split("// R5:")[0] + 'console.log(results.join("\\n"));')
            continue
        run(folder, review)
        path = folder / ASSETS / "presets.js"
        original = path.read_text(encoding="utf-8")
        for case, replacements in edits().items():
            key = case.split()[0]
            changed = original
            for old, new in replacements:
                if changed.count(old) != 1:
                    raise ValueError(case)
                changed = changed.replace(old, new)
            if key in {"F1", "F2", "F3", "F7"}:
                path.write_text(changed, encoding="utf-8")
                run(folder, demo, key)
