"""Report a problem on the settings page: the setup check, the versions and the last failures on the clipboard, without the
user's folders, mail addresses, keys and the papers' file names, and the bug report's form opened with the versions."""
import re
from pathlib import Path

import pytest

from plugin_harness import NODE, run_scenarios

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

SCENARIOS = r"""
(async () => {
  const facts = {};
  const now = Date.now(), line = o => JSON.stringify(o) + '\n', DIR = '/data/scholium/papers/ATT1/conversations/';
  const h = harness({});
  h.runner.start('x');
  h.runner.version = '0.3.0'; h.zotero.version = '10.0.11'; h.zotero.getOSVersion = async () => 'Windows 11 26200';
  const home = h.runner.home();
  facts.home = home;
  facts.redacted = Object.fromEntries([home + '/x/claude.exe', home.replace(/\//g, '\\\\') + '\\\\y', home + 'er/z', 'the folder is ' + home + '.', "/data/storage/K/O'Brien - 2024 - Parkinson's disease.pdf not found", 'C:\\\\Users\\\\JANEDO~1\\\\Temp',
    'github_pat_11ABCDEFG0abcdefghijkl', 'cr_0123456789abcdef0123456789abcdef', '/data/storage/K/Smith 等 - 2024 - Title.pdf not found',
    'mail me@example.org now', 'key sk-ant-abcdef123456', 'Authorization: Bearer abcdefghijklmnop', 'an ordinary sentence: 3 of 5'].map(s => [s, h.runner.redacted(s)]));
  const put = (name, text, age = 0) => { h.log.writes[DIR + name] = text; h.log.mtimes[DIR + name] = now - age; };
  put('annotate-codex-1.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 5000, agent: 'codex' }) + line({ type: 'scholium', subtype: 'prompt', text: 'A SECRET QUESTION' })
    + line({ type: 'scholium', subtype: 'prefailed', step: 'extract', exit: 1, late: false, said: 'OSError: ' + home + '/a.txt' })
    + line({ type: 'result', is_error: false, result: 'AN ANSWER' }));
  put('chat-2.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 9000, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'API Error: 500' })
    + line({ type: 'scholium', subtype: 'run', at: now - 8000, agent: 'claude' }) + line({ type: 'scholium', subtype: 'end', outcome: 'cancelled', text: 'stopped' })
    + line({ type: 'scholium', subtype: 'run', at: now - 7000, agent: 'claude' }) + line({ type: 'scholium', subtype: 'end', outcome: 'failed', text: 'exit code 1' }));
  put('chat-old.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 30 * 86400000, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'LONG AGO' }), 30 * 86400000);
  // a conversation of today with a failure of three months ago; a long error that ends in the paper's file name
  put('chat-mixed.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 90 * 86400000, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'MONTHS AGO' })
    + line({ type: 'scholium', subtype: 'run', at: now - 100000, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'z'.repeat(330) + ' ' + home + '/Zotero/storage/K/A SECRET TITLE that goes on and on for a while until it ends in the extension.pdf' }));
  const lines = [{ id: 'claude', state: 'ok', label: 'Claude Code', text: '2.1.0, ' + home + '/bin/claude.exe' }, { id: 'uv', state: 'bad', label: 'uv', text: 'missing' }];
  h.runner.children = async dir => (dir === '/data/scholium/papers' ? ['/data/scholium/papers/ATT1'] : dir + '/' === DIR ? Object.keys(h.log.writes).filter(p => p.startsWith(DIR)) : []);
  facts.text = await h.runner.reportProblem(lines);
  facts.copied = h.log.copied.slice(); facts.urls = h.log.urls.slice();
  // the button: a check first when none was run, then the report of its lines; pressed again, the lines there are
  const els = Object.fromEntries(['run', 'copy', 'report'].map(n => ['scholium-check-' + n, new El('button')]).concat([['scholium-check-lines', new El('vbox')]]));
  let onLoad = null, checks = 0, hold = null;
  const reports = [];
  const document = { getElementById: id => els[id] || null, createXULElement: tag => new El(tag), addEventListener: (t, f) => { if (t === 'load') onLoad = f; } };
  const api = { setupCheck: async say => { checks++; say(lines[0]); if (hold) await hold; }, copy: async () => {}, report: async l => { reports.push(l.map(x => x.id)); } };
  const path = require('node:path');
  vm.runInNewContext(fs.readFileSync(path.join(path.dirname(process.argv[2]), 'settings.js'), 'utf8'),
                     { window: {}, document, setTimeout, clearTimeout, Zotero: Object.assign({}, h.zotero, { Scholium: Object.assign({}, h.zotero.Scholium, api) }), ChromeUtils: { importESModule: () => ({}) } });
  onLoad({ target: { classList: { contains: c => c === 'scholium-settings' } } });
  els['scholium-check-report'].fire('command'); await settle(40);
  els['scholium-check-report'].fire('command'); await settle(40);
  facts.button = { checks, reports: reports.slice(), disabled: !!els['scholium-check-report'].disabled };
  let release; hold = new Promise(r => { release = r; });
  els['scholium-check-run'].fire('command'); await settle(40);
  facts.during = { disabled: !!els['scholium-check-report'].disabled };
  release(); await settle(40);
  facts.during.after = !!els['scholium-check-report'].disabled;
  h.runner.stop();
  process.stdout.write(JSON.stringify(facts));
})().catch(e => { process.stderr.write(String(e.stack || e)); process.exit(1); });
"""


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios(SCENARIOS, tmp_path_factory)


def test_a_text_for_others_names_no_folder_mail_key_or_paper(facts):
    home, r = facts["home"], list(facts["redacted"].values())
    assert r[0] == "~/x/claude.exe" and r[1].startswith("~") and home.split("/")[-1] not in r[1]
    assert r[2] == "~/z", "another user's folder"
    assert r[3:6] == ["the folder is ~.", "<Zotero data>/storage/K/<PDF> not found", "~\\\\Temp"] and r[6:8] == ["<key>", "<key>"]
    assert r[8] == "<Zotero data>/storage/K/<PDF> not found"
    assert r[9:] == ["mail <mail> now", "key <key>", "Authorization: Bearer <key>", "an ordinary sentence: 3 of 5"]


def test_the_report_has_the_versions_the_check_and_the_last_failures(facts):
    lines = facts["text"].split("\n")
    assert facts["copied"] == [facts["text"]]
    assert lines[:5] == ["Scholium 0.3.0 · Zotero 10.0.11 · Windows 11 26200", "✓ Claude Code: 2.1.0, ~/bin/claude.exe", "✗ uv: missing", "", "Last failures:"]
    assert [re.sub(r"^\d\d-\d\d \d\d:\d\d ", "", x) for x in lines[5:]] == [
        "annotate, codex: before the agent: extract, exit code 1: OSError: ~/a.txt", "chat, claude: failed: exit code 1", "chat, claude: API Error: 500",
        "chat, claude: " + "z" * 330 + " ~/Zotero/storage/K/<PDF>"]
    for word in ("SECRET", "ANSWER", "LONG AGO", "MONTHS AGO", "stopped", facts["home"]):
        assert word not in facts["text"], word


def test_the_form_is_opened_with_the_versions_alone(facts):
    assert facts["urls"] == ["https://github.com/weilr/zotero-scholium/issues/new?template=bug_report.yml&scholium=0.3.0&zotero=10.0.11&os=Windows%2011%2026200"]
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8")
    assert all(f"    id: {name}\n" in form for name in ("scholium", "zotero", "os", "setup")) and "Report a problem" in form


def test_the_button_waits_for_a_check_under_way(facts):
    assert facts["during"] == {"disabled": True, "after": False}


def test_the_button_runs_a_check_when_none_was_run(facts):
    assert facts["button"] == {"checks": 1, "reports": [["claude"], ["claude"]], "disabled": False}
