#!/usr/bin/env bash
# 给 DSH 检出打上「支持中文技能名」的补丁。
#
# 为什么需要它：内核原本只认 ASCII 的 kebab-case 技能名
# （/^[a-z0-9]+(?:-[a-z0-9]+)*$/），教学专家的名字是「教学-教学设计」这种，
# 装了插件也认不出来。补丁把技能名的语法放宽成「连字符分隔的字母与数字段」
# （/^[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*$/u），ASCII 名照旧，中文名也能用。
#
# 用法：
#   ./scripts/apply-core-patch.sh [DSH 检出目录]
#   DSH 检出目录默认取 ../deepseek-harness，也可以用环境变量 DSH_REPO 覆盖。
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
patch="$here/../patches/dsh-chinese-skill-names.patch"
repo="${1:-${DSH_REPO:-$here/../../deepseek-harness}}"

if [ ! -d "$repo/.git" ]; then
  echo "找不到 DSH 检出：$repo" >&2
  echo "用法：$0 [DSH 检出目录]" >&2
  exit 2
fi

if git -C "$repo" apply --check "$patch" 2>/dev/null; then
  git -C "$repo" apply "$patch"
  echo "已打上补丁：中文技能名支持（$repo）"
  echo "提示：改动在 packages/skill 与 packages/client/ui-skill，宿主需要重新构建/重启才生效。"
  exit 0
fi

if git -C "$repo" apply --reverse --check "$patch" 2>/dev/null; then
  echo "这个检出已经打过补丁了，不用重复打：$repo"
  exit 0
fi

echo "补丁打不上：$repo 的代码和补丁的基线不一样。" >&2
echo "补丁基线：deepseek-harness @ 687f282e86" >&2
echo "可以先 git -C \"$repo\" diff 看看本地有没有别的改动，再手动合。" >&2
exit 1
