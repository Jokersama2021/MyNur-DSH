// node --test tests/harness-paths.mjs (no DSH host or Python installation needed)
import assert from 'node:assert/strict'
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { pathToFileURL } from 'node:url'
import { apply } from '../index.js'

const windows = process.platform === 'win32'
const tools = mkdtempSync(join(tmpdir(), 'MyNur 开发 工具 (2) '))
after(() => rmSync(tools, { recursive: true }))
const python = join(tools, windows ? 'custom-wrapper.exe' : 'custom-wrapper')
writeFileSync(python, '')
const outputRoot = windows ? 'D:/我的 作品 (2)' : '/我的 作品 (2)'

// Hosts may show the full stack, including the plugin installation path.
const pluginError = hint => error => error instanceof Error &&
  error.stack === error.message && error.message.includes(hint) &&
  !/private|SAMPLE|index\.m?js|file:\/\/|[\r\n]/i.test(error.message)

function register(config, env = {}, applyPlugin = apply) {
  const saved = process.env
  process.env = { MYNUR_HARNESS_PYTHON: python, MYNUR_HARNESS_OUTPUT: outputRoot, ...env }
  const registrations = []
  try {
    applyPlugin({
      mcpManager: { register: (_, options) => registrations.push(options) },
      inject() {},
    }, config)
    assert.equal(registrations.length, 1)
    return registrations[0]
  } catch (error) {
    assert.equal(registrations.length, 0)
    throw error
  } finally {
    process.env = saved
  }
}

test('preserve paths as single arguments and prefer config over environment', () => {
  for (const server of [
    register({}),
    register({ python, outputRoot }, { MYNUR_HARNESS_PYTHON: 'bad', MYNUR_HARNESS_OUTPUT: 'bad' }),
  ]) {
    assert.equal(server.command, python)
    assert.deepEqual(server.args.slice(-2), ['--output-root', outputRoot])
  }
})

test('preserve literal punctuation outside complete DSH placeholders', () => {
  const dir = join(tools, "中文 #1 & A's (2) $ {SAMPLE} ${unfinished")
  mkdirSync(dir)
  const command = join(dir, windows ? 'python.cmd' : 'python')
  writeFileSync(command, '')
  const server = register({ python: command, outputRoot: dir })
  assert.equal(server.command, command)
  assert.equal(server.args.at(-1), dir)
})

test('explain outputRoot precedence without echoing the project path', () => {
  assert.throws(() => register({ outputRoot: 'private/path' }), error =>
    pluginError('父目录')(error) &&
    /先.*outputRoot.*未设.*MYNUR_HARNESS_OUTPUT/.test(error.message) &&
    ['绝对路径', '重启 DSH'].every(word => error.message.includes(word)))
})

test('explain how to correct a Python path without echoing it', () => {
  for (const value of ['python -3', tools, join(tools, 'private-missing.exe')]) {
    assert.throws(() => register({ python: value }), error =>
      pluginError('MYNUR_HARNESS_PYTHON')(error) &&
      ['Python 3.10+', '绝对路径', '目录', '附加参数', '重启 DSH'].every(word => error.message.includes(word)))
  }
})

test('reject a missing local interpreter before registration without exposing its path', () => {
  const missing = join(tools, 'private-missing.exe')
  for (const run of [
    () => register({ python: missing }),
    () => register({}, { MYNUR_HARNESS_PYTHON: missing }),
  ]) {
    assert.throws(run, pluginError('MYNUR_HARNESS_PYTHON'))
  }
  assert.throws(() => register({ python: join(tools, '${private}.exe') }),
    pluginError('template'))
})

test('reject a directory as the explicit interpreter', () => {
  for (const name of ['private-folder.exe', 'private-folder']) {
    const dir = join(tools, name)
    mkdirSync(dir)
    assert.throws(() => register({ python: dir }), pluginError('MYNUR_HARNESS_PYTHON'))
  }
})

test('allow Windows sibling wrappers without treating PATHEXT entries as paths', { skip: !windows }, () => {
  const command = join(tools, 'python3.12')
  writeFileSync(command + '.cmd', '')
  assert.equal(register({ python: command }, { PATHEXT: '.EXE;.CMD' }).command, command)
  mkdirSync(command)
  assert.equal(register({ python: command }, { PATHEXT: '.CMD' }).command, command)
  writeFileSync(join(command, '.cmd'), '')
  assert.throws(() => register({ python: command + '\\' }, { PATHEXT: '.CMD' }), pluginError('MYNUR_HARNESS_PYTHON'))
  writeFileSync(command + '.other.cmd', '')
  writeFileSync(join(command, 'other.cmd'), '')
  assert.throws(() => register({ python: command }, { PATHEXT: '.\\other.cmd;.other.cmd' }), pluginError('MYNUR_HARNESS_PYTHON'))
})

test('leave extensionless Windows commands to the launcher', { skip: !windows }, () => {
  const command = python.slice(0, -4)
  assert.equal(register({ python: command }).command, command)
})

test('reject DSH placeholders in the plugin installation path before registration', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'MyNur ${SAMPLE} '))
  t.after(() => rmSync(dir, { recursive: true }))
  const file = join(dir, 'index.mjs')
  copyFileSync(new URL('../index.js', import.meta.url), file)
  const plugin = await import(pathToFileURL(file))
  assert.throws(() => register({}, {}, plugin.apply), pluginError('plugin'))
  if (windows) {
    writeFileSync(join(dir, 'py.exe'), '')
    assert.throws(() => register({}, { MYNUR_HARNESS_PYTHON: '', PATH: dir }),
      pluginError('python'))
  }
})

test('allow a fully qualified Windows interpreter on a share', { skip: !windows }, () => {
  const command = '\\\\server\\share\\python.exe'
  assert.equal(register({ python: command }).command, command)
})

test('use the platform fallback for empty environment variables and no launcher', () => {
  const server = register({}, { MYNUR_HARNESS_PYTHON: '', MYNUR_HARNESS_OUTPUT: '', PATH: '' })
  assert.equal(server.command, windows ? 'python.exe' : 'python3')
  assert.equal(server.args[0], '-I')
  assert.equal(server.args.at(-1), join(homedir(), 'MyNur', 'Projects'))
})

test('skip directories named py.exe during Windows launcher discovery', { skip: !windows }, () => {
  const dirs = ['first', 'second'].map(name => join(tools, name))
  for (const dir of dirs) mkdirSync(join(dir, 'py.exe'), { recursive: true })
  const launcher = join(tools, 'py.exe')
  writeFileSync(launcher, '')
  const discover = paths => register({}, { MYNUR_HARNESS_PYTHON: '', PATH: paths.join(';') })
  const selected = discover([...dirs, tools])
  assert.equal(selected.command, launcher)
  assert.equal(selected.args[0], '-3')
  const fallback = discover(dirs)
  assert.equal(fallback.command, 'python.exe')
  assert.equal(fallback.args[0], '-I')
})

test('skip current-drive paths when looking for py.exe', { skip: !windows }, t => {
  const dir = mkdtempSync(join(tmpdir(), 'MyNur launcher '))
  t.after(() => rmSync(dir, { recursive: true }))
  const launcher = join(dir, 'py.exe')
  writeFileSync(launcher, '')
  const rooted = dir.slice(2)
  for (const first of [rooted, rooted.replaceAll('\\', '/')]) {
    const server = register({}, { MYNUR_HARNESS_PYTHON: '', PATH: [first, dir].join(';') })
    assert.equal(server.command, launcher)
    assert.equal(server.args[0], '-3')
  }
})

for (const [setting, variable] of [['python', 'MYNUR_HARNESS_PYTHON'], ['outputRoot', 'MYNUR_HARNESS_OUTPUT']]) {
  test('explicit invalid ' + setting + ' never falls back to the environment', () => {
    for (const value of ['', '   ', null, false, 0]) {
      assert.throws(() => register({ [setting]: value }), pluginError(setting))
    }
  })

  test('reject invalid ' + setting + ' before registration without revealing the path', () => {
    const invalid = ['private/path', join(outputRoot, '${private}'), join(outputRoot, 'private${}')]
    if (windows) {
      invalid.push('C:private', '\\private', '/private')
      if (setting === 'outputRoot') invalid.push('\\\\server\\private\\dir', '//server/private/dir')
    }
    for (const path of invalid) {
      for (const run of [
        () => register({ [setting]: path }),
        () => register({}, { [variable]: path }),
      ]) {
        assert.throws(run, pluginError(setting))
      }
    }
  })
}

test('a missing or unreadable skill guide is only reported when skills mount, without a local path', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'MyNur private-guide '))
  t.after(() => rmSync(dir, { recursive: true }))
  const file = join(dir, 'index.mjs')
  copyFileSync(new URL('../index.js', import.meta.url), file)
  const plugin = await import(pathToFileURL(file))
  const tools = []
  let mount
  plugin.apply({
    mcpManager: { register: name => tools.push(name) },
    inject: (_, callback) => { mount = callback },
  }, { python, outputRoot })
  assert.deepEqual(tools, ['mynur'])
  const docs = join(dir, 'docs')
  mkdirSync(docs)
  for (const bytes of [null, '', '  \n\t', Buffer.from([0xff])]) {
    if (bytes !== null) writeFileSync(join(docs, 'mynur-develop.md'), bytes)
    assert.throws(() => mount({ skills: { register: assert.fail } }), pluginError('Reinstall'))
  }
})

test('preserve host registration errors and their stacks', () => {
  const failure = new Error('registration failed')
  const stack = failure.stack
  const unchanged = error => error === failure && error.stack === stack
  assert.throws(() => apply({
    mcpManager: { register() { throw failure } },
  }, { python, outputRoot }), unchanged)
  assert.throws(() => apply({
    mcpManager: { register() {} },
    inject: (_, mount) => mount({ skills: { register() { throw failure } } }),
  }, { python, outputRoot }), unchanged)
})
