#!/usr/bin/env node
/**
 * 把 skills/ 里的教学技能装进 DSH 的用户级技能目录（默认 ~/.dsh/skills）。
 *
 * 技能是**用户数据**，不在 npm 包里（`files` 只放插件本体），所以单独装：
 *
 *   node scripts/install-skills.mjs                 # 装到 ~/.dsh/skills
 *   node scripts/install-skills.mjs --dest <目录>   # 装到别处
 *   node scripts/install-skills.mjs --dry-run       # 只看会装什么
 *
 * 已经存在的同名技能会被更新（SKILL.md、脚本、参考资料都覆盖成新版本），
 * 但**学情档案 xueqing.md 永远不覆盖**——那是用户的跨会话记忆。
 */
import { cp, mkdir, readFile, readdir, stat, writeFile } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const source = join(root, 'skills')

const args = process.argv.slice(2)
const dryRun = args.includes('--dry-run')
const destIndex = args.indexOf('--dest')
const dest = destIndex >= 0 && args[destIndex + 1] !== undefined
  ? args[destIndex + 1]
  : join(homedir(), '.dsh', 'skills')

/** 这些文件是用户的记忆，装技能时不动。 */
const KEEP = new Set(['xueqing.md', 'xueqing.bak.md'])

const entries = await readdir(source, { withFileTypes: true })
const skills = entries.filter((entry) => entry.isDirectory() && entry.name.startsWith('教学-'))
if (skills.length === 0) {
  console.error(`skills/ 里没有找到教学技能（${source}）`)
  process.exit(1)
}

if (!dryRun) await mkdir(dest, { recursive: true })

console.log(`目标目录：${dest}`)
for (const skill of skills.sort((a, b) => a.name.localeCompare(b.name, 'zh-Hans-CN'))) {
  const target = join(dest, skill.name)
  let exists = false
  try {
    exists = (await stat(target)).isDirectory()
  } catch {
    exists = false
  }
  if (dryRun) {
    console.log(`  ${exists ? '更新' : '安装'} ${skill.name}`)
    continue
  }
  // 整体覆盖：技能目录里的 xueqing.md 先备份出来，装完再放回去（用户的跨会话记忆）。
  const kept = new Map()
  for (const name of KEEP) {
    try {
      kept.set(name, await readFile(join(target, name)))
    } catch {
      // 没有就算了
    }
  }
  await cp(join(source, skill.name), target, { recursive: true, force: true })
  for (const [name, bytes] of kept) {
    await writeFile(join(target, name), bytes)
  }
  console.log(`  ${exists ? '已更新' : '已安装'} ${skill.name}`)
}

console.log(`\n共 ${String(skills.length)} 个技能${dryRun ? '（演练）' : ''}。`)
console.log('装完刷新 DSH 界面即可：快捷条上会出现这些教学专家。')
