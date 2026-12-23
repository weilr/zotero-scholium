"""Questions and answers: the Markdown of answers."""
import re

import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
const facts = {};
const scenario = async (name, fn) => {
  try { facts[name] = await fn(); }
  catch (e) { facts[name] = { threw: String(e && e.stack || e).split('\n').slice(0, 4).join(' | ') }; }
};
const P = 'extensions.scholium.', B = 'D:/work/b';
const OUT = '/data/scholium/papers/ATT1', CONVS = OUT + '/conversations/';
const init = s => ev({ type: 'system', subtype: 'init', apiKeySource: 'none', model: 'claude-opus-5-5', session_id: s });
const ok = (text, s) => [init(s), ev({ type: 'assistant', uuid: 'u-' + text, session_id: s, message: { content: [{ type: 'text', text }] } }),
                         ev({ type: 'result', subtype: 'success', is_error: false, result: text, session_id: s })];
const held = (text, s) => [init(s), 'HOLD', ...ok(text, s).slice(1)];
const limited = s => [init(s), ev({ type: 'rate_limit_event', rate_limit_info: { status: 'rejected', resetsAt: Math.floor(Date.now() / 1000) + 7200 } }),
                      ev({ type: 'result', subtype: 'success', is_error: true, result: "You've hit your limit", session_id: s })];
const cache = (text, sentences = [{ id: 1, page: 2, text: 'A.' }, { id: 2, page: 2, text: 'B.' }, { id: 3, page: 5, text: 'C.' }]) => ({
  [OUT + '/sentences.txt']: text, [OUT + '/sentences.json']: sentenceCache({ sentences, text_sha256: sha256(text) }) });
const start = async (extra = {}) => { const h = harness(extra); h.runner.start('x'); const p = await h.pane(h.item1); await settle(60); return { h, p }; };
const say = async (p, text, wait = 400) => { p.pane().input.type(text); p.pane().send.click(); await settle(wait); };
const find = (n, cls) => String(n.className || '').split(' ').includes(cls) ? n : (n.children || []).map(c => find(c, cls)).find(Boolean) || null;
const all = (n, cls) => (String(n.className || '').split(' ').includes(cls) ? [n] : []).concat(...(n.children || []).map(c => all(c, cls)));
const words = v => v.list.children.map(textOf);
const resumed = (h, i) => { const a = h.log.calls[i].opts.arguments, r = a.indexOf('--resume'); return r >= 0 ? a[r + 1] : null; };
const flag = (h, i, name) => { const a = h.log.calls[i].opts.arguments, r = a.indexOf(name); return r >= 0 ? a[r + 1] : null; };
(async () => {

  // ---- Markdown
  await scenario('markdown', async () => {
    const { h, p } = await start({});
    const out = n => { if (!n.tagName) return n.textContent; const t = n.tagName.toLowerCase(); if (t === 'math') return '{M}';
      const href = n.getAttribute && n.getAttribute('data-href'), kids = (n.children || []); return `<${t}${href ? ' ' + href : ''}>${kids.length ? kids.map(out).join('') : n.textContent}</${t}>`; };
    const md = t => h.runner.renderMarkdown(p.pane().doc, t).map(out).join('');
    const r = Object.fromEntries(MARKDOWN.map(t => [t, md(t)]));
    const at = Date.now();
    for (const t of ['**' + 'a $x$ *b* '.repeat(400), '* **a '.repeat(600), '*a **b '.repeat(600), '_a __b '.repeat(600), '[a](' + '(b'.repeat(2000), 'https://x.org/' + '(a'.repeat(2000), '*a **b '.repeat(4000)]) md(t);
    r.ms = Date.now() - at;
    h.runner.stop();
    return r;
  });
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""

DOI = "https://doi.org/10.1016/S0140-6736(20)30183-5"
MARKDOWN = {
    "**The estimate of $x^*$ is optimal**": "<p><strong>The estimate of {M} is optimal</strong></p>",
    "**`a*b` and \\(y^*\\)**": "<p><strong><code>a*b</code> and {M}</strong></p>",
    "***both***": "<p><strong><em>both</em></strong></p>",
    "*a **b***": "<p><em>a <strong>b</strong></em></p>",
    "**a *b***": "<p><strong>a <em>b</em></strong></p>",
    "__bold__, _it_, snake_case_name": "<p><strong>bold</strong>, <em>it</em>, snake_case_name</p>",
    "**“重点”**是": "<p><strong>“重点”</strong>是</p>",
    "**未闭合 和 *斜体*": "<p>**未闭合 和 <em>斜体</em></p>",
    "0.05*, 0.01**, 5*3*2, x**2 + y**2, 2 * 3 * 4": "<p>0.05*, 0.01**, 5*3*2, x**2 + y**2, 2 * 3 * 4</p>",
    f"[p]({DOI})": f"<p><span {DOI}>p</span></p>",
    f"{DOI}。": f"<p><span {DOI}>{DOI}</span>。</p>",
    "(see https://x.org/a)": "<p>(see <span https://x.org/a>https://x.org/a</span>)</p>",
    "https://x.org/abs/1(见图)": "<p><span https://x.org/abs/1>https://x.org/abs/1</span>(见图)</p>",
    '[a](http://x.org/b "title") c': "<p><span http://x.org/b>a</span> c</p>",
    "- one\n  ```py\n  a = 1\n\n  - b\n  ```\n- two": "<ul><li>one<pre><code>a = 1\n\n- b</code></pre></li><li>two</li></ul>",
    "- t\n\n  | a | b |\n  |---|---|\n  | 1 | 2 |": "<ul><li>t<table><thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table></li></ul>",
    "1. ```python\n   x = 1\n   ```\n2. b\n\n## End\n\ntext": "<ol><li><pre><code>x = 1</code></pre></li><li>b</li></ol><h2>End</h2><p>text</p>",
    "- a\n  ```x``` is code\n- b\n\nafter": "<ul><li>a\n``<code>x</code>`` is code</li><li>b</li></ul><p>after</p>",
    "在ImageNet**top-1**上和**top-5**都高，模型(MLP)**好**": "<p>在ImageNet<strong>top-1</strong>上和<strong>top-5</strong>都高，模型(MLP)<strong>好</strong></p>",
    "1. q\n   > quoted\n2. r": "<ol><li>q<blockquote><p>quoted</p></blockquote></li><li>r</li></ol>",
}


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    import json
    got = run_scenarios("const MARKDOWN = " + json.dumps(list(MARKDOWN)) + ";\n" + SCENARIOS, tmp_path_factory)
    assert not {k: v for k, v in got.items() if isinstance(v, dict) and "threw" in v}
    return got


def test_the_markdown_of_answers(facts):
    got = facts["markdown"]
    for text, html in MARKDOWN.items():
        assert got[text] == html, text
    assert got["ms"] < 5000, "marks without an end take no long time"


B = "D:/work/b"
