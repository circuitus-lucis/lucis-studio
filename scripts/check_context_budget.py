#!/usr/bin/env python3
"""check_context_budget：Lucis Studio 常駐啟動上下文預算自動守門員。

確保專案不管擴充多少引擎、分線與外部開源工具，每次對話「預先載入」的系統上下文永遠維持 O(1) 常數上限，不發生過載：
  1. CLAUDE.md：硬上限 <= 80 行 且 <= 9,000 bytes（提醒線 70 行）
  2. 自動發現層（.claude/skills/*/SKILL.md + .agents/skills/*/SKILL.md）：
     - 頂層 Skill 數 <= 12 個（外部多包 Skill 必須收斂至 docs/vendor-skills/ 按需載入）
     - 所有頂層 Skill 的 YAML frontmatter 索引總量 <= 4,500 bytes
  3. 每個自建 SKILL.md 本體 <= 120 行（過長應拆進 docs/ 或 references/ 按需讀取）
  4. scripts/engines/*.py 每支引擎皆須登記於 docs/CAPABILITIES.tsv（單行能力索引）

用法：
  python3 -I scripts/check_context_budget.py
"""
import csv, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MAX_CLAUDE_LINES = 80
WARN_CLAUDE_LINES = 70
MAX_CLAUDE_BYTES = 9000
MAX_TOP_SKILLS = 12
MAX_FRONTMATTER_BYTES = 4500
MAX_SKILL_LINES = 120


def extract_frontmatter(text: str) -> str:
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    return m.group(1) if m else ""


def main():
    errors, warns = [], []

    # 1. CLAUDE.md 常駐憲法預算
    claude = ROOT / "CLAUDE.md"
    c_bytes = claude.read_bytes()
    c_lines = len(c_bytes.decode("utf-8").splitlines())
    if c_lines > MAX_CLAUDE_LINES:
        errors.append(f"CLAUDE.md 行數超標：{c_lines} > {MAX_CLAUDE_LINES}（請將細節下沉至 docs/ 或 _profiles/）")
    elif c_lines > WARN_CLAUDE_LINES:
        warns.append(f"CLAUDE.md 接近上限：{c_lines}/{MAX_CLAUDE_LINES} 行")
    if len(c_bytes) > MAX_CLAUDE_BYTES:
        errors.append(f"CLAUDE.md 位元組超標：{len(c_bytes)} > {MAX_CLAUDE_BYTES} bytes")

    # 2. 自動發現頂層 Skills 預算（.claude/skills + .agents/skills）
    top_skills = []
    for base in (ROOT / ".claude" / "skills", ROOT / ".agents" / "skills"):
        if base.is_dir():
            for sk in sorted(base.glob("*/SKILL.md")):
                top_skills.append(sk)

    fm_bytes = 0
    for sk in top_skills:
        txt = sk.read_text(encoding="utf-8")
        fm = extract_frontmatter(txt)
        fm_bytes += len(fm.encode("utf-8"))
        n_lines = len(txt.splitlines())
        if n_lines > MAX_SKILL_LINES:
            warns.append(f"{sk.relative_to(ROOT)} 有 {n_lines} 行（建議 <= {MAX_SKILL_LINES} 行，細節改放 docs/ 按需讀）")

    if len(top_skills) > MAX_TOP_SKILLS:
        errors.append(
            f"頂層自動發現 Skill 過多：{len(top_skills)} > {MAX_TOP_SKILLS} 個"
            "（外部套件 Skill 請移入 docs/vendor-skills/ 由總管 Skill 按需載入）"
        )
    if fm_bytes > MAX_FRONTMATTER_BYTES:
        errors.append(f"頂層 Skill frontmatter 索引總量超標：{fm_bytes} > {MAX_FRONTMATTER_BYTES} bytes")

    # 3. 檢查 scripts/engines/*.py 是否都已登記在 docs/CAPABILITIES.tsv
    cap_path = ROOT / "docs" / "CAPABILITIES.tsv"
    registered_scripts = set()
    if not cap_path.exists():
        errors.append("缺少 docs/CAPABILITIES.tsv 單行能力索引")
    else:
        with cap_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                if row.get("script"):
                    registered_scripts.add(row["script"].strip())
        eng_dir = ROOT / "scripts" / "engines"
        if eng_dir.is_dir():
            for py in sorted(eng_dir.glob("*.py")):
                if py.name.startswith("_"):
                    continue
                rel = py.relative_to(ROOT).as_posix()
                if rel not in registered_scripts:
                    errors.append(f"引擎 {rel} 尚未登記於 docs/CAPABILITIES.tsv")

    # 4. 報告輸出
    vendor_dir = ROOT / "docs" / "vendor-skills"
    vendor_packs = sorted(d.name for d in vendor_dir.iterdir() if d.is_dir()) if vendor_dir.is_dir() else []

    print("=== Lucis Studio 常駐啟動上下文預算檢查 ===")
    print(f"  CLAUDE.md            : {c_lines:>3}/{MAX_CLAUDE_LINES} 行  |  {len(c_bytes):>5}/{MAX_CLAUDE_BYTES} bytes")
    print(f"  頂層自動發現 Skills  : {len(top_skills):>3}/{MAX_TOP_SKILLS} 個  |  frontmatter {fm_bytes:>4}/{MAX_FRONTMATTER_BYTES} bytes")
    print(f"  按需外部知識庫       : {len(vendor_packs)} 包（{', '.join(vendor_packs) or '無'}，啟動成本 0 bytes）")
    print(f"  能力索引覆蓋         : {len(registered_scripts)} 項（docs/CAPABILITIES.tsv）")

    for w in warns:
        print(f"  [WARN]  {w}")
    for e in errors:
        print(f"  [ERROR] {e}")

    if errors:
        sys.exit(1)
    print("  狀態：PASS（常駐上下文健康）")


if __name__ == "__main__":
    main()
