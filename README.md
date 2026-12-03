# yiya-13-auto-cut · 中文口播一键粗剪 skill

给 Claude Code 用的 Agent Skill：交一条中文口播视频，它先听完整条，提出「主线一句话＋开头钩子」请你点头，再自动去掉说了好几遍的句子（只留最后一遍）、单独成段的语气词、过长的停顿（压短，不删光）；跑题的话只标出来，由你决定删不删。出粗剪成片、「剪掉的部分」合集（每段标着第几条、原片第几秒），以及一份可以逐条撤销的报告。

本 skill 是课程《一万种人生·自媒体篇》第 13 课「剪辑发布」的配套工具。文中的 `L数字` 是课程讲稿的行号，讲稿原文不在本仓库里。

## 特点
- **不悄悄剪错**：拿不准的重说、排比、有意义的短句不默认删，交给模型看意思、由你确认。
- **先验声、后出片**：出画面前先只渲声音、重新听写一遍；该留的句子不见了，或者还有重说，就停下来。
- **口型实测**：剪点按整帧对齐；出片后抽点测量声画偏移，超过 40 毫秒不交付。
- **原片只读**：剪前剪后都核对原片指纹（sha256），输出版本号只增不覆盖；每一版按什么决定剪的都留档。
- **越用越准**：说「第 N 条别删」会恢复这一条，同时记进保留词表，下一条视频不再删它。
- **全本机**：用 macOS 自带的苹果语音识别，不需要任何账号、API 或付费服务，素材不出本机。
- 没有电脑的话，可以走手机剪映「剪口播」的操作单路线。

## 需要
- macOS（苹果中文识别需要 macOS 26；更早的系统可以换用 whisper 模型）
- `brew install ffmpeg auto-editor`
- Python 3.10+（只用标准库）

## 安装
```bash
git clone <本仓库地址> ~/.claude/skills/yiya-13-auto-cut
```
然后在 Claude Code 里说「帮我剪一下这条 <视频路径>」。

## 脚本
```bash
python3 -I scripts/autocut.py transcribe <视频> --out <工作目录>
python3 -I scripts/autocut.py analyze <工作目录>
python3 -I scripts/autocut.py render <工作目录>      # 需要先由模型或你写好 decisions.json
python3 -I scripts/autocut.py check <工作目录>
python3 -I scripts/autocut.py undo <工作目录> 3
python3 -I scripts/test_autocut.py                   # 34 条测试
```

## 局限（照实说）
- 只在合成语音的样片上测过，真人口播、方言、带背景音乐的素材都没验证。
- 一句话内部不停顿的快速重说、句子中间的口头禅处理不了。
- 剪点靠识别器给的字时间：识别把字尾时间报早了，可能会吃掉半个字。所以回听不能省。

## 致谢（只借思路，未搬代码）
ronaldtsecf/reel-auto-cut（MIT）、QQTangBa/cangshu-koubo-video-skills（Apache-2.0）、browser-use/video-use（MIT）、joeseesun/qiaomu-cut-skill（MIT），以及 ChatCut 的公开教程。详见 `references/cut-rules.md` §5。

## 许可
MIT，见 `LICENSE`。只覆盖本仓库的代码和文档；课程讲稿不在本仓库里，也不在许可范围内。
