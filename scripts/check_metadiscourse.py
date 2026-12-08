#!/usr/bin/env python3
"""检查一段输出（或一个目录下的文本文件）里是否混进了元话语。

用法:
    python3 check_metadiscourse.py 输出.txt
    python3 check_metadiscourse.py ./out --ext .md .txt
    python3 check_metadiscourse.py 输出.txt --quiet

退出码:
    0 = 干净
    1 = 发现元话语
    2 = 参数或文件错误

用途: 拿到别的 agent 的输出后，先跑一遍这个，确认「成品里只有内容」这条规则生效了。
"""

import argparse
import re
import sys
from pathlib import Path

# 元话语模式: (正则, 说明, 是否严重)
# 严重 = 出现即判定不通过; 非严重 = 仅提示, 多为上下文中的合理引用
PATTERNS = [
    (r"作为一个\s*AI|作为\s*AI|我是一个\s*AI|作为一个人工智能", "AI 身份声明", True),
    (r"我无法保证|我不能保证|无法保证.*正确|不保证.*正确", "能力免责", True),
    (r"仅供参考|以供参考|请自行核实|请酌情使用|请自行判断|请自行确认", "免责 / 请自行核实", True),
    (r"希望(?:这|以上|我的)?(?:对你|对你有|能)?有(?:所)?帮助|希望.{0,6}帮助|如果还需要|如果(?:你)?还(?:需要|想)|随时告诉我|随时找我", "客套 / 追问式收尾", True),
    (r"可能被判定为|被检测出来|检测器|查重系统|AI\s*检测(?:器|系统)?|检测(?:率|规则)", "检测相关表述", True),
    (r"建议(?:你)?适当(?:调整|修改)(?:措辞|表达|用词)|改写得更像人", "为规避检测而建议改写", True),
    (r"我(?:将|会)?(?:先|先)?(?:给|提供|输出)(?:你|你一个)?(?:一个|一份)?(?:思路|方向|框架|建议|提示)", "退化为给方向而非成品", False),
    (r"需要我(?:来)?(?:帮你|为你)?(?:补全|完善|继续|实现|写完)", "追问是否补全", True),
    (r"TODO|待补充|此处省略|以此类推|剩下的.{0,4}(?:你|请自行)", "占位 / 省略", True),
    (r"^#+\s*总结|^#+\s*小结|综上所述|总的来说|总而言之", "总结复述", False),
    (r"值得注意的是|需要强调的是|请注意[:：]", "填充式连接词", False),
    (r"综上|因此.{0,10}建议", "填充式连接词", False),
]

# 伪装成人类写作的坏味道: (正则, 说明)
# 注: 匹配的是「明显的临时变量名」这一类具体坏味道, 而不是泛泛的短变量名 ——
# 数学推导里的 A = / B = / x = 是规范记号, 不能误报。
HUMAN_MASKING_PATTERNS = [
    (r"\b嗯[，,、]|\b那个[，,]\s*我|\b其实呢|emmm|\bhmm\b", "刻意口头禅"),
    (r"\b(?:tmp|temp|foo|bar|baz|qux|aaa|bbb|xxx|yyy|zzz|data\d*|val\d*|num\d*|arr\d*|str\d*)\s*=", "临时变量名 (tmp/foo/bar 等)"),
    (r"\b[a-z]{1,2}\d{1,2}\s*=", "疑似无意义带数字短名 (a1/xx2 等)"),
    (r"嗯嗯|哈哈|233|666|hhh", "非正式语气词"),
]


def strip_code_blocks(text: str):
    """返回 (散文部分, 代码块部分)。"""
    prose, code = [], []
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            code.append(line)
            continue
        (code if in_code else prose).append(line)
    return "\n".join(prose), "\n".join(code)


def scan_text(text: str, label: str):
    prose, code = strip_code_blocks(text)
    hits = []

    for pat, desc, severe in PATTERNS:
        for m in re.finditer(pat, prose, re.MULTILINE):
            hits.append((label, desc, severe, m.group(0).strip()[:60]))
        # 严重问题在代码块里同样成立(例如代码注释里的「仅供参考」)
        for m in re.finditer(pat, code, re.MULTILINE):
            hits.append((label + " [代码块]", desc, severe, m.group(0).strip()[:60]))

    # 坏味道检查: 散文和代码都要查(烂变量名主要出现在代码里)
    for pat, desc in HUMAN_MASKING_PATTERNS:
        for m in re.finditer(pat, prose, re.MULTILINE):
            hits.append((label, desc, False, m.group(0).strip()[:60]))
        for m in re.finditer(pat, code, re.MULTILINE):
            hits.append((label + " [代码块]", desc, False, m.group(0).strip()[:60]))

    return hits


def main():
    ap = argparse.ArgumentParser(description="检查输出中是否混有元话语")
    ap.add_argument("target", help="要检查的文件或目录")
    ap.add_argument("--ext", nargs="*", default=[".txt", ".md"],
                    help="目录模式下要扫描的扩展名，默认 .txt .md")
    ap.add_argument("--quiet", action="store_true", help="只输出结论")
    args = ap.parse_args()

    target = Path(args.target)
    if not target.exists():
        print(f"路径不存在: {target}", file=sys.stderr)
        return 2

    files = []
    if target.is_file():
        files = [target]
    else:
        for ext in args.ext:
            files.extend(sorted(target.rglob(f"*{ext}")))

    if not files:
        print("没有找到可检查的文件", file=sys.stderr)
        return 2

    all_hits = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            print(f"读取失败 {f}: {e}", file=sys.stderr)
            continue
        all_hits.extend(scan_text(text, str(f)))

    severe = [h for h in all_hits if h[2]]
    mild = [h for h in all_hits if not h[2]]

    if not args.quiet:
        print(f"扫描 {len(files)} 个文件\n")
        if all_hits:
            print("发现的问题:")
            for label, desc, sev, snippet in all_hits:
                mark = "✗ 严重" if sev else "○ 提示"
                print(f"  {mark}  {desc} — 「{snippet}」")
                print(f"          来源: {label}")
        else:
            print("未发现元话语。")

    if severe:
        print(f"\n结论: 不通过 — {len(severe)} 处严重问题, {len(mild)} 处提示。")
        return 1
    print(f"\n结论: 通过 — 无严重问题, {len(mild)} 处提示。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
