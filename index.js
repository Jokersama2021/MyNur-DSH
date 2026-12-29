import { readFileSync, statSync } from 'node:fs'
import { homedir } from 'node:os'
import { delimiter, extname, isAbsolute, join, parse } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'mynur-games'
export const inject = ['mcpManager']

function pluginError(message) {
  const error = new Error(message)
  // Hosts can print the stack, including the local installation directory.
  error.stack = error.message
  return error
}

function fullyQualified(value) {
  // On Windows isAbsolute also accepts paths rooted on the current drive.
  return typeof value === 'string' && isAbsolute(value) &&
    (process.platform !== 'win32' || parse(value).root.length > 1)
}

const pythonHint = ' 请在 python 或 MYNUR_HARNESS_PYTHON 填写本机已有的 Python 3.10+ 解释器文件的绝对路径，不要填目录或附加参数。保存后重启 DSH。'

const outputHint = ' Use the parent of your projects and restart DSH. 请先检查 outputRoot，未设置时再查 MYNUR_HARNESS_OUTPUT。填入作品父目录的本地绝对路径，修改后重启 DSH。'

function absolute(value, setting) {
  if (!fullyQualified(value)) {
    throw pluginError(`MyNur: ${setting} must be a fully qualified absolute path.` +
      (setting === 'python' ? pythonHint : outputHint))
  }
  if (setting === 'outputRoot' && process.platform === 'win32' && !/^[A-Za-z]:[\\/]/.test(value)) {
    throw pluginError('MyNur: outputRoot must be a local absolute path with a drive letter.' + outputHint)
  }
  return value
}

function interpreter(python) {
  if (python !== undefined) return [absolute(python, 'python')]
  if (process.platform !== 'win32') return ['python3']
  // Prefer the Windows launcher to the Store's python.exe alias.
  const launcher = (process.env.PATH || '').split(delimiter)
    .filter(fullyQualified).map(dir => join(dir, 'py.exe')).find(file => {
      try {
        return statSync(file).isFile()
      } catch {
        return false
      }
    })
  return launcher ? [launcher, '-3'] : ['python.exe']
}

function possibleInterpreter(command, allowMissing = false) {
  try {
    return !statSync(command).isDirectory()
  } catch (cause) {
    return allowMissing || (cause.code !== 'ENOENT' && cause.code !== 'ENOTDIR')
  }
}

function checkInterpreter(command) {
  const windows = process.platform === 'win32'
  if (command.startsWith('//') || (windows && !/^[A-Za-z]:[\\/]/.test(command))) return
  // Let Windows resolve an extensionless name, unless it is a known directory.
  if (possibleInterpreter(command, windows && !extname(command))) return
  // A dotted command such as python3.12 can still resolve to a sibling wrapper.
  if (windows && !/[\\/]$/.test(command)) {
    const extensions = process.env.PATHEXT || '.COM;.EXE;.BAT;.CMD'
    if (extensions.split(';').some(ext => /^\.[a-z0-9]+$/i.test(ext) && possibleInterpreter(command + ext))) return
  }
  throw pluginError('MyNur: Choose an existing interpreter file for python or MYNUR_HARNESS_PYTHON and restart DSH.' + pythonHint)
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
      throw pluginError(`MyNur: DSH treats \${…} as a template. Choose a path without this pattern for ${setting}.` +
        (setting === 'outputRoot' ? outputHint : ''))
    }
  }
  if (python !== undefined) checkInterpreter(command)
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
      throw pluginError('MyNur: Cannot read the bundled mynur-develop guide. Reinstall the complete plugin.')
    }
    scope.skills.register({
      name: 'mynur-develop',
      description: '用 MyNur 制作信号游戏、SSVEP 控制应用，演练打标、按轮验证和本地 LSL 接入。Build MyNur games and SSVEP projects.',
      source: 'bundled',
      content,
    })
  })
}
