"""A follow-up's answer ends with "remaining warnings: none", which the prompt asks for so that the annotation's card can read
it: shown as an answer it says nothing and is left out. A warning that is left stays."""
import json

import pytest

from plugin_harness import NODE, run_scenarios

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is required for plugin tests")

ZH = {"已缩短第 1 页的译文，删掉 p.12 的一条；剩余警告：无": "已缩短第 1 页的译文，删掉 p.12 的一条。",
      "已缩短首页第一条高亮译文；末页的一条已删。剩余警告：无。": "已缩短首页第一条高亮译文；末页的一条已删。",
      "改了两条译文 [#12]，剩余警告：无\n": "改了两条译文 [#12]。",
      "第一段。\n\n改了一条译文。 剩餘警告：無": "第一段。\n\n改了一条译文。",
      "改了一条；剩余警告：p.3 的译文偏短": "改了一条；剩余警告：p.3 的译文偏短",
      "剩余警告：无": "剩余警告：无",
      "论文说“剩余警告：无”，意思是没有。": "论文说“剩余警告：无”，意思是没有。",
      "没有这句的回答。": "没有这句的回答。"}
EN = {"Shortened one translation; remaining warnings: none.": "Shortened one translation.", "Two notes moved. Remaining warnings: none": "Two notes moved.",
      "One note moved, remaining warnings: 1 long note": "One note moved, remaining warnings: 1 long note"}


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    return run_scenarios("""
    const zh = harness().runner, en = harness({ locale: 'en-US' }).runner;
    const doc = harness(); const facts = { zh: %s.map(t => zh.withoutNone(t)), en: %s.map(t => en.withoutNone(t)) };
    process.stdout.write(JSON.stringify(facts)); process.exit(0);
    """ % (json.dumps(list(ZH)), json.dumps(list(EN))), tmp_path_factory)


def test_no_warnings_left_is_not_said(facts):
    assert facts["zh"] == list(ZH.values()) and facts["en"] == list(EN.values())
