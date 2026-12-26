<div align="center">

<img src="plugin/scholium/content/icon96.svg" width="88" alt="">

# zotero-scholium（注疏）

**在 Zotero 里用 Claude Code 或 Codex 批注论文、解读图表、对比多篇研究。**

在 PDF 旁查看高亮译文和页边批注，点击对话或阅读笔记中的页码就能回到原文。<br>
批注和笔记都保存在 Zotero 文库中，可以编辑、检索和同步。

[![CI](https://github.com/weilr/zotero-scholium/actions/workflows/ci.yml/badge.svg)](https://github.com/weilr/zotero-scholium/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/weilr/zotero-scholium?color=blue)](https://github.com/weilr/zotero-scholium/releases/latest)
[![Zotero 7–10](https://img.shields.io/badge/zotero-7%20%7C%208%20%7C%209%20%7C%2010-cc2936.svg)](https://www.zotero.org/)

[English](README.md) | 中文

[批注](#批注) · [Scholium 区块](#scholium-区块) · [快速上手](#快速上手) · [工作原理](#工作原理) · [命令行](docs/cli.zh-CN.md) · [插件](plugin/README.md) · [更新日志](CHANGELOG.md)

</div>

**[0.2.5 更新](CHANGELOG.md#025-2026-12-26)** · 一次最多对比 8 篇论文，框选 PDF 区域就能提问。长论文的高亮会随批注进度陆续出现。Zotero 插件已内置技能。

<img src="docs/images/hero.webp" alt="在 Zotero 里一键批注：在 Scholium 区块的批注页输入附加要求，点批注，代理工作时高亮陆续出现在页面上，结果卡片给出在 Zotero 里数出的数目，随后论文上是红、绿、黄三色高亮、紫色下划线、蓝色页边批注和便签，侧栏里是译文" width="100%">

<sub>用 Claude Code（Opus 5.5）对 <i>Direct Preference Optimization</i>（CC BY 4.0）运行一次，所用个人配置见下表；动图经过加速，实际用时三分半。下面的对话和个人配置来自同一次运行，其余示例来自之前用同一份配置的一次运行。</sub>

## 批注

<table>
<tr>
<td width="32%"><b>按含义分色高亮</b><br>红色是撑起全文的论点，绿色是方法，黄色是其余要点。用哪些颜色、各代表什么，由个人配置决定。</td>
<td><img src="docs/images/f-highlights.webp" alt="一段带黄、红、绿三色高亮的正文"></td>
</tr>
<tr>
<td><b>每条高亮附译文</b><br>高亮的评论就是这句话的译文，侧栏里原句和译文上下对照。论文本身是你的语言时，高亮不加评论。</td>
<td><img src="docs/images/f-translations.webp" alt="侧栏里的两张高亮卡片，各有英文原句和中文译文"></td>
</tr>
<tr>
<td><b>页边批注</b><br>段落旁一两句话：读到这里的反应、疑问，或和其他章节的联系。不压正文、不压图表，彼此也不重叠。</td>
<td><img src="docs/images/f-margin.webp" alt="段落旁的蓝色页边批注"></td>
</tr>
<tr>
<td><b>标题上方的总结</b><br>首页顶部三四句话，概括全文。</td>
<td><img src="docs/images/f-summary.webp" alt="论文标题上方的四行蓝色总结"></td>
</tr>
<tr>
<td><b>下划线和便签</b><br>个人配置要求时，给定义加下划线，在每张图旁贴一张便签，说明该看什么。</td>
<td><img src="docs/images/f-marks.webp" alt="紫色下划线标出的定义及旁边的页边批注，图 1 旁的便签及其在侧栏中的内容，在原页上扫入"></td>
</tr>
<tr>
<td><b>阅读笔记</b><br>条目下的子笔记：论文做了什么、关键数字、哪些可信哪些存疑、悬而未决的问题。取自论文的内容带页码链接，公式会渲染。</td>
<td><img src="docs/images/f-note.webp" alt="Zotero 笔记编辑器中的阅读笔记，从概述一路滚动到方法、结果和待解问题，公式已渲染"></td>
</tr>
<tr>
<td><b>个人配置</b><br>从文库里已有的注释归纳你的标注习惯，再加上你自己的规则。每次运行都照它来，可以在 Zotero 里直接编辑。</td>
<td><img src="docs/images/f-profile.webp" alt="个人配置编辑器：左边是 Markdown 规则，右边是预览"></td>
</tr>
<tr>
<td><b>显示或隐藏</b><br>阅读器工具栏里的眼睛按钮，在所有阅读器中隐藏或重新显示本工具的注释。</td>
<td><img src="docs/images/f-toggle.webp" alt="点两下眼睛按钮：页面和侧栏里的注释先消失，再出现"></td>
</tr>
</table>

每次写入前都先检查：没对上的句子、套话、重叠的高亮会挡住写入，改好再写；多出术语或数字的译文会列出来；放不下的页边批注会换到另一侧页边，或改成便签。技能遵循 [Agent Skills](https://agentskills.io/) 规范，Claude Code、Codex、Cursor 等代理都能用。

## Scholium 区块

插件在 Zotero 的条目窗格里加了一个 **Scholium** 区块，文库里和阅读器的 PDF 旁边都有。它在你的电脑上调用已安装的 Claude Code 或 Codex，处理当前显示的论文。

<img src="docs/images/f-pane.webp" alt="选中第 2 页的一段，右键选「问 Scholium」：这段引文出现在对话页输入框上方，问题发出后，回答以页码芯片引用原句，芯片的卡片带「定位」，点后在第 4 页找到该句" width="100%">

**批注页**

- 点 **批注这篇**，可以附加要求，比如「只批注第 3–5 页」。论文较长时，智能体还在写，前面的高亮就已经出现在 PDF 里。完成后的卡片给出 Zotero 里实际的数目：高亮（其中核心几条）、页边批注、便签、阅读笔记，以及轮数和 token 数。
- 要修改某条批注，直接在同一会话里说「把第 5 页的译文改短」。你在其他批注和阅读笔记中手动做的修改会保留。如果新要求和你的修改有冲突，Scholium 会先请你确认。
- **重新批注** 会先删除这篇论文的 Scholium 批注，并把 Scholium 阅读笔记移到回收站，再重新批注；⋯ 菜单里的 **删除批注** 只删除、不重新批注。两种情况下你自己的批注和笔记都不动。
- 群组文库里的论文也能批注（需要你在群组里有编辑权限），群组的所有成员都能看到这些批注。

**对话页**

- **问原文或图表。** 在阅读器中选中文字，或用 Zotero 的「选择区域」工具框出图片，右键选择 **问 Scholium**。已有的高亮和下划线也能直接右键提问。还可以直接问「图 3 的阴影区域表示什么？」Scholium 找到对应图表后会从 PDF 裁出原图供智能体查看。
- **对比多篇论文。** 在条目列表选中 2–8 篇论文或 PDF，右键选择 **问 Scholium（N 篇）**，第一篇论文下会打开新对话。试着问「这些研究分别用了哪些数据集？哪些结果互相矛盾？」点输入框上方的 ✕，后续提问就会排除对应论文。
- **核对出处。** 将鼠标悬停在页码（`p.4`）上查看原句，点击可跳转到 PDF。对比多篇论文时，页码链接指向第一篇，其他论文标明标题和页码。
- **找回对话。** 点 **＋** 新建对话，点时钟按钮可跨论文搜索标题、问题和回答。多段对话可以同时进行，重新打开时会回到上次阅读的位置。Claude Code 和 Codex 可以接着回答同一段对话。
- **修改或重新提问。** 点 ✎ 编辑问题，新任务开始时会替换这一轮及后面的对话。点最后一条回答下方的 ↻，用当前模型重新回答。点 **撤销** 可以恢复原对话。
- **存为笔记。** 点回答下方的笔记按钮保存这一组问答，或在 ⋯ 菜单中选择 **存为笔记** 保存整段对话。笔记会保留页码链接，图片可读取且有写入权限时也会嵌入笔记。
- 输入框上方的常用问题，点一下就发送。
- 智能体回答时发的消息进入队列，可以拖动排序。使用 Codex 时，如果选中的论文没变，还能用新消息引导正在进行的回答。更换论文后，新问题会排队等待。

**运行**

- 标签页下方的芯片选择智能体、配置、模型和推理强度。
- 发送按钮旁的圆环显示对话占了多少上下文窗口；`/compact` 压缩上下文。
- 某个智能体用量到达上限时，只暂停它的任务，到重置时间后自动继续，也可以马上改用另一个智能体或配置。
- 点 **■** 停止当前任务，已经显示的批注会保留在 PDF 里。退出 Zotero 时，排队消息会回到各自对话的输入框，未发送的文字在本地最多保存 60 天。
- 任务意外中断后可以点 **重试**。如果涉及写入，建议先核对 Zotero 里已经完成的修改。
- Zotero 设置里有一页 Scholium：发送快捷键、跟进处理方式、上下文圆环，以及 Claude Code 和 Codex 的路径。页面底部的 **报告问题** 会复制环境检查结果和最近的错误，并打开 GitHub 的反馈页。
- 插件跟随 Zotero 的界面语言：英文、简体中文、繁体中文、日文、韩文、德文、法文、西班牙文、俄文或葡萄牙文，智能体的译文、批注和回答也用这种语言。

全部细节见 [plugin/README.md](plugin/README.md)（英文）。

## 快速上手

需要 Zotero 7 及以上，以及 [uv](https://docs.astral.sh/uv/)（推荐：首次使用时自动准备 Python 和 PyMuPDF，一条命令即可安装），或 Python 3.9+ 和 PyMuPDF（`pip install pymupdf`）：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh                                     # macOS、Linux（或 brew install uv）
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # Windows
```

国内下载慢时，可把环境变量 `UV_DEFAULT_INDEX` 设为镜像，例如 `https://pypi.tuna.tsinghua.edu.cn/simple`。

### 在 Zotero 里一键批注

1. 安装 [Claude Code](https://claude.com/claude-code) 或 [Codex](https://github.com/openai/codex) 并登录。
2. 下载 [`scholium.xpi`](https://github.com/weilr/zotero-scholium/releases/latest/download/scholium.xpi)，在 Zotero 中安装：工具 → 插件 → ⚙ → 从文件安装插件。
3. 选中一篇论文，打开 **Scholium** 区块，在 **批注** 页点 **批注这篇**。想提问时，在 **对话** 页写问题发送。

第一次运行时，插件会询问是否打开 Zotero 的本地 API。插件自带技能，不用另外安装到代理里。缺了什么，Zotero 设置 → Scholium → **环境检查** 会列出来，并给出解决办法。

### 在代理对话里使用

想在 Zotero 之外、直接在代理的对话里标注时，才需要安装技能：

```bash
npx skills add weilr/zotero-scholium -g -y
```

`npx` 随 Node.js 安装；Claude Code 也可以用 `/plugin` 安装（见下方）。再打开 Zotero 的本地 API（设置 → 高级 →「允许此计算机上的其他应用程序与 Zotero 通讯」），然后直接说：

```
给我 Zotero 里的《Direct Preference Optimization》做标注
把《Direct Preference Optimization》的核心论点高亮并翻译，加上页边批注
为《Direct Preference Optimization》写一篇阅读笔记
```

批注写入后会自己出现在打开的 PDF 里；装了插件时，阅读器工具栏的眼睛按钮显示或隐藏它们。没装插件时，Zotero 10 首次写入会询问是否允许，选「始终允许」。

<details>
<summary>其他安装方式、更新，以及从 Scholium Bridge 升级</summary>

**Claude Code 插件**，由 `/plugin` 负责更新：

```
/plugin marketplace add weilr/zotero-scholium
/plugin install zotero-scholium@zotero-scholium
```

**手动安装：** 将 [`skills/zotero-scholium/`](skills/zotero-scholium/) 复制到代理的技能目录：Claude Code 为 `~/.claude/skills/`，Codex 为 `~/.codex/skills/`，其他代理为 `~/.agents/skills/`。该目录自成一体。

**更新：** `npx skills update zotero-scholium`，或 `/plugin update zotero-scholium@zotero-scholium`。插件通过 Zotero 的插件更新机制自动更新，自带的技能随它一起更新。

**从 Scholium Bridge（0.1.9 及更早）升级：** Scholium Bridge 不会自行更新到 Scholium。按第 2 步安装 Scholium：它会移除 Scholium Bridge，并保留原有的设置和对话；Scholium Bridge 里正在进行的任务会停下，排队的消息不保留。

</details>

## 工作原理

```mermaid
flowchart LR
    A["Zotero 中的 PDF"] -->|extract| B["编号句子"]
    B --> C["代理读一遍，写配置：<br/>句子编号、译文、页边批注、阅读笔记"]
    C -->|写入| D["检查：未匹配、风格、<br/>译文、布局"]
    D -->|未通过：修正| C
    D -->|通过| E["Zotero 本地 API<br/>或随附插件"]
    E --> F["原生注释<br/>与子笔记"]
```

代理只需挑句子编号、写内容。原文在页面上的准确位置、页边批注放在段落旁哪块空白，都由工具算出；最后通过随附插件写入，没装插件时用 Zotero 10 的本地 API。

在 Scholium 区块里，插件在你的电脑上启动 Claude Code（`claude -p`）或 Codex（`codex app-server`），用的是你平时登录它们的账号；插件不读取、也不保存它们的凭据。之后代理照同一个技能工作。

详见 [docs/design.md](docs/design.md)（数据模型、写入通道、重复运行）和 [references/configuration.md](skills/zotero-scholium/references/configuration.md)（全部选项与报告字段），两者均为英文。

## 参与贡献

欢迎提交问题报告和合并请求，开发说明见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE)

## 致谢

- [Zotero](https://www.zotero.org/)：其本地 API 使无插件写入成为可能。
- [PyMuPDF](https://pymupdf.readthedocs.io/)：用于文本提取与页面几何分析。
- 截图中的论文是 Rafailov 等人的 *Direct Preference Optimization: Your Language Model is Secretly a Reward Model*（NeurIPS 2023，[arXiv:2305.18290](https://arxiv.org/abs/2305.18290)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)）。
