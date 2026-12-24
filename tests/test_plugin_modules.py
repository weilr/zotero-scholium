"""The runner is one object written over several files (Object.assign): a name used in two of them would silently replace the
first one's."""
import ast
import collections
import re

from plugin_harness import PLUGIN


def test_no_name_of_the_runner_is_given_twice():
    names = collections.defaultdict(list)
    for path in sorted((PLUGIN / "modules").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        if "Object.assign(ScholiumRunner" not in text and "ScholiumRunner = {" not in text:
            continue
        for m in re.finditer(r"^  (?:async )?(?:get )?([A-Za-z_]\w*)(?:\(|: )", text, re.M):
            names[m[1]].append(path.name)
    assert len(names) > 500, "the pattern still finds them"
    assert {k: v for k, v in names.items() if len(v) > 1} == {}


def test_no_name_of_the_script_is_given_twice():
    """The later one of two functions or constants of the same name would take the place of the first without a word."""
    tree = ast.parse((PLUGIN.parents[1] / "src" / "zotero_scholium" / "cli.py").read_text(encoding="utf-8"))
    names = collections.Counter()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names[node.name] += 1
        elif isinstance(node, ast.Assign):
            names.update(x.id for target in node.targets for x in ast.walk(target) if isinstance(x, ast.Name))
    assert [n for n, k in names.items() if k > 1] == []
