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
  // none of the secrets, in any of these ways to write them
  const SAID = ['proxy http://jane:S3cret!pass@proxy.corp.example:8080 refused', 'http://jane:S3cret@proxy:3128', 'https://__token__:S3cret@nexus.example/simple/', 'https://relay.example/v1?key=S3cret12', 'x-api-key: S3cret0123',
    'Authorization: Basic S3cretFuZTpz', 'ANTHROPIC_AUTH_TOKEN=S3cret34ef56', 'key sess-S3cret0123456789', "no such file: 'Doe 2025 - SECRET title.pdf'", 'cannot open Doe 2025 - SECRET title.pdf',
    'D:\\\\Papers\\\\\\u0053ECRET \\u79d8.pdf', 'E:\\Papers\\2025 - SECRET title\\Doe 2025.pdf', '/data/storage/ABCD2345/A SECRET title.epub: no text', 'C:\\Users\\Jane Doe\\x', '/c/Users/Jane Doe/x', '/mnt/c/Users/Jane Doe/x',
    'cut at C:\\Users\\Jane D', 'projects\\C--Users-Jane-Doe-Zotero\\a.jsonl', 'C:\\Users\\x\\OneDrive - SECRET University\\y', 'user Jane.D@corp has no licence',
    'cannot open Doe, J. and Roe, K. - 2025 - SECRET title (draft).pdf', "Error: 'SECRET title: a subtitle, part 2.pdf' is damaged", "Failed to open file '/mnt/papers/SECRET: a study.pdf'", 'failed for SECRET; title.pdf',
    '/run/media/Jane/disk/x', '/Volumes/Jane Doe/x', '\\\\server\\Jane.D\\x', 'x-api-key S3cret0123', '--api-key S3cret0123'];
  facts.kept = SAID.map(s => [s, h.runner.redacted(s)]).filter(([, out]) => /S3cret|SECRET|Jane|Doe/.test(out));
  const errors = [
    'HTTP 401 Cookie: locale=en; sessionid=PRIVATE_13579; sid=faketokenABC',
    'Set-Cookie: locale=en; sessionid=PRIVATE_13579; Path=/',
    'bad key: "two words PRIVATE_13579"',
    '{"api_key":"escaped \\"quote\\" PRIVATE_13579","code":401}',
    '{\\"api_key\\":\\"PRIVATE_13579\\"}',
    'api-key: invalid-PRIVATE_13579',
    'https://test.invalid/v1?lang=en&sig=PRIVATE_13579#access_token=faketokenABC',
    'https://test.invalid/v1?X-Amz-Signature=PRIVATE_13579',
    'Authorization: Token PRIVATE_13579',
    'Auth failure --token PRIVATE_ALPHA',
    'Rejecting --api-key "PRIVATE with spaces"',
    'x-api-key PRIVATE_ALPHA',
    'bearer PRIVATE_ALPHA',
    'Token PRIVATE_ALPHA',
    'AUTHORIZATION: Basic cGFzcw==',
    'Error: bearer privateletters',
    'Set-Cookie: lang=zh; sid=PRIVATE_13579\r\nHTTP 401',
  ];
  facts.sensitive = errors.map(s => h.runner.redacted(s));
  const dir = 'D:/Teams/PRIVATE_13579', pref = 'extensions.scholium.';
  const check = harness({ prefs: { [pref + 'configs']: JSON.stringify({ claude: [{ id: '1', name: 'PRIVATE LAB', dir }] }),
                                   [pref + 'claudeConfig']: '1' }, codex: { exitOn: 'initialize', stderr: errors[0] + '\n' } });
  check.runner.start('x');
  const diagnostics = await check.runner.setupCheck();
  facts.local = diagnostics.find(l => l.id === 'claude').text;
  facts.setup = await check.runner.setupReport(diagnostics);
  check.runner.setPref('configs', '{}');   // the old result is still on screen after removing the broken configuration
  facts.shared = await check.runner.problemReport(diagnostics);
  check.runner.stop();
  // text that takes a careless pattern for ever: runs of slashes, a path escaped twice, long words
  facts.slow = ['a comment ' + '/'.repeat(5000), 'OSError: E:' + '\\\\\\\\folder'.repeat(300), 'x'.repeat(200000), ("'a " + '/b ').repeat(2000), 'key '.repeat(2000), '://'.repeat(2000), "'".repeat(8000),
    'token="' + 'a\\"'.repeat(3000), 'Cookie: locale=en; '.repeat(500), 'https://example.invalid/?' + 'sig=xxx&'.repeat(1000)]
    .map(s => { const t = Date.now(); h.runner.redacted(s); return Date.now() - t; });
  // Each configured folder used to rescan every suffix of the same run of separators.
  const dirs = Array.from({ length: 40 }, (_, i) => ({ id: String(i), name: 'Lab ' + i, dir: '/team/' + i }));
  const many = harness({ prefs: { [pref + 'configs']: JSON.stringify({ claude: dirs }) } });
  const started = Date.now();
  facts.longPath = many.runner.redacted('Failed: ' + '/'.repeat(7800) + 'team/39/log.txt');
  facts.slow.push(Date.now() - started);
  facts.linked = h.runner.redacted("no such file: 'E:\\Papers\\Reviews for ICML\\Doe and Roe - 2024 - A SECRET Title.pdf'", ['A SECRET Title', 'Doe and Roe - 2024 - A SECRET Title.pdf']);
  facts.keys = ['Incorrect API key provided: sk-proj-ab*******xyz9.', 'API key provided: 0123456789abcdefABCD', 'gsk_abcdefghijk1234', 'hf_abcdefghij12', 'glpat-abcdefgh12', 'AKIAABCDEFGHIJKLMNOP', 'Zotero key P9NiFoyLeZu2bZNvvuQPDWsd'].map(s => h.runner.redacted(s));
  facts.model = h.runner.redacted('model claude-haiku-5-5-20261001 is not available');
  facts.named = h.runner.redacted('no text in A SECRET Title of Mine, page 2', ['A SECRET Title of Mine', 'short', null]);
  facts.names = h.runner.paperNames(h.att1);
  facts.reasons = ['invalid token: expired', 'API key is missing', 'token: not valid', 'Split the .pdf into parts'].map(s => h.runner.redacted(s));
  facts.useful = ['OSError: [WinError 5] access denied: ' + home + '/a b/c.txt', 'input tokens: 200, exit code 3', 'npm error 404 https://registry.npmjs.org/x'].map(s => h.runner.redacted(s));
  const put = (name, text, age = 0) => { h.log.writes[DIR + name] = text; h.log.mtimes[DIR + name] = now - age; };
  put('annotate-codex-1.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 5000, agent: 'codex' }) + line({ type: 'scholium', subtype: 'prompt', text: 'A SECRET QUESTION' })
    + line({ type: 'scholium', subtype: 'prefailed', step: 'extract', exit: 1, late: false, said: 'OSError: ' + home + '/a.txt' })
    + line({ type: 'result', is_error: false, result: 'AN ANSWER' }));
  put('chat-2.jsonl', line({ type: 'scholium', subtype: 'run', at: now - 9000, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'TRIED AGAIN' })
    + line({ type: 'scholium', subtype: 'retry', wait: 10, n: 1, of: 3 }) + line({ type: 'scholium', subtype: 'run', at: now - 8500, agent: 'claude' }) + line({ type: 'result', is_error: true, result: 'API Error: 500' })
    + line({ type: 'scholium', subtype: 'run', at: now - 8000, agent: 'claude' }) + line({ type: 'scholium', subtype: 'end', outcome: 'cancelled', text: 'stopped' })
    + line({ type: 'scholium', subtype: 'run', at: now - 7000, agent: 'claude' }) + line({ type: 'scholium', subtype: 'end', outcome: 'failed', text: 'exit code 1' })
    // an answer, then a failure that an earlier version explained with the answer's last line
    + line({ type: 'scholium', subtype: 'run', at: now - 6000, agent: 'claude' }) + line({ type: 'result', is_error: false, result: 'So.\nTHE SECRET CONCLUSION' }) + line({ type: 'scholium', subtype: 'end', outcome: 'failed', text: 'THE SECRET CONCLUSION' }));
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
  els['scholium-check-report'].fire('command'); els['scholium-check-report'].fire('command'); await settle(40);   // twice at once: one report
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
    assert facts["kept"] == []
    assert facts["useful"] == ["OSError: [WinError 5] access denied: ~/a b/c.txt", "input tokens: 200, exit code 3", "npm error 404 https://registry.npmjs.org/x"]
    assert facts["longPath"] == "Failed: <config>/log.txt"
    assert max(facts["slow"]) < 400, facts["slow"]
    assert facts["linked"] == "no such file: '<PDF>'" and all(k.endswith("<key>") for k in facts["keys"]), facts["keys"]
    assert "claude-haiku-5-5-20261001" in facts["model"]
    assert facts["named"] == "no text in <title>, page 2" and "Paper ITEM1" in facts["names"]
    assert facts["reasons"] == ["invalid token: expired", "API key is missing", "token: not valid", "Split the .pdf into parts"]
    assert r[9:] == ["mail <mail> now", "key <key>", "Authorization: Bearer <key>", "an ordinary sentence: 3 of 5"]


def test_the_report_has_the_versions_the_check_and_the_last_failures(facts):
    lines = facts["text"].split("\n")
    assert facts["copied"] == [facts["text"]]
    assert lines[:5] == ["Scholium 0.3.0 · Zotero 10.0.11 · Windows 11 26200", "✓ Claude Code: 2.1.0, ~/bin/claude.exe", "✗ uv: missing", "", "Last failures:"]
    assert [re.sub(r"^\d\d-\d\d \d\d:\d\d ", "", x) for x in lines[5:]] == [
        "annotate, codex: before the agent: extract, exit code 1: OSError: ~/a.txt", "chat, claude: failed", "chat, claude: failed: exit code 1", "chat, claude: API Error: 500",
        "chat, claude: " + "z" * 330 + " ~/Zotero/storage/K/<PDF>"]
    for word in ("SECRET", "TRIED AGAIN", "ANSWER", "LONG AGO", "MONTHS AGO", "stopped", facts["home"]):
        assert word not in facts["text"], word


def test_copied_diagnostics_keep_error_details_but_omit_credentials_and_configuration(facts):
    assert "PRIVATE LAB" in facts["local"] and "D:/Teams/" in facts["local"]
    for report in [*facts["sensitive"], facts["setup"], facts["shared"]]:
        assert not any(word in report for word in ("PRIVATE", "faketoken", "D:/Teams", "cGFzcw", "privateletters")), report
    assert "HTTP 401" in facts["setup"] and "HTTP 401" in facts["shared"]
    assert '"code":401' in facts["sensitive"][3]
    assert "https://test.invalid/v1" in facts["sensitive"][7]
    assert facts["sensitive"][-1].endswith("HTTP 401")


def test_the_form_is_opened_with_the_versions_alone(facts):
    assert facts["urls"] == ["https://github.com/weilr/zotero-scholium/issues/new?template=bug_report.yml&scholium=0.3.0&zotero=10.0.11&os=Windows%2011%2026200"]
    form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8")
    assert all(f"    id: {name}\n" in form for name in ("scholium", "zotero", "os", "setup")) and "Report a problem" in form


def test_the_button_waits_for_a_check_under_way(facts):
    assert facts["during"] == {"disabled": True, "after": False}


def test_the_button_runs_a_check_when_none_was_run(facts):
    assert facts["button"] == {"checks": 1, "reports": [["claude"], ["claude"]], "disabled": False}
