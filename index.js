import { existsSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { delimiter, isAbsolute, join, parse } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'mynur-games'
export const inject = ['mcpManager']

function fullyQualified(value) {
  // On Windows isAbsolute also accepts paths rooted on the current drive.
  return typeof value === 'string' && isAbsolute(value) &&
    (process.platform !== 'win32' || parse(value).root.length > 1)
}

function absolute(value, setting) {
  if (!fullyQualified(value)) {
    throw new Error(`MyNur: ${setting} must be a fully qualified absolute path.`)
  }
  if (setting === 'outputRoot' && process.platform === 'win32' && !/^[A-Za-z]:[\\/]/.test(value)) {
    throw new Error('MyNur: outputRoot must be a local absolute path with a drive letter.')
  }
  return value
}

function interpreter(python) {
  if (python !== undefined) return [absolute(python, 'python')]
  if (process.platform !== 'win32') return ['python3']
  // Prefer the Windows launcher to the Store's python.exe alias.
  const launcher = (process.env.PATH || '').split(delimiter)
    .filter(fullyQualified).map(dir => join(dir, 'py.exe')).find(file => existsSync(file))
  return launcher ? [launcher, '-3'] : ['python.exe']
}

export function apply(ctx, config = {}) {
  // Only omitted settings inherit defaults. Never redirect an invalid project path.
  const {
    python = process.env.MYNUR_HARNESS_PYTHON || undefined,
    outputRoot = process.env.MYNUR_HARNESS_OUTPUT || join(homedir(), 'MyNur', 'Projects'),
  } = config
  const [command, ...prefix] = interpreter(python)
  const output = absolute(outputRoot, 'outputRoot')
  const server = fileURLToPath(new URL('./server.py', import.meta.url))
  // DSH expands templates in both command and args, even for local stdio.
  const paths = { python: command, 'plugin installation': server, outputRoot: output }
  for (const [setting, path] of Object.entries(paths)) {
    if (/\$\{[^}]*\}/.test(path)) {
      throw new Error(`MyNur: DSH treats \${…} as a template. Choose a path without this pattern for ${setting}.`)
    }
  }
  // The manager owns the subprocess and removes its tools on plugin disposal.
  ctx.mcpManager.register('mynur', {
    transport: 'stdio',
    command,
    args: [...prefix, '-I', '-B', '-X', 'utf8', server, '--output-root', output],
  })

  // Older or minimal profiles can still use all tools without a skills service.
  ctx.inject(['skills'], scope => {
    let content
    try {
      const bytes = readFileSync(new URL('./docs/mynur-develop.md', import.meta.url))
      content = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
      if (!content.trim()) throw new Error('Empty guide')
    } catch {
      const error = new Error('MyNur: Cannot read the bundled mynur-develop guide. Reinstall the complete plugin.')
      // Hosts may print the stack, which includes the local installation directory.
      error.stack = error.message
      throw error
    }
    scope.skills.register({
      name: 'mynur-develop',
      description: '用 MyNur 制作信号游戏、SSVEP 控制应用，演练打标、按轮验证和本地 LSL 接入。Build MyNur games and SSVEP projects.',
      source: 'bundled',
      content,
    })
  })
}
