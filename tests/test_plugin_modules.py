"""The runner is one object written over several files (Object.assign): a name used in two of them would silently replace the
first one's."""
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
