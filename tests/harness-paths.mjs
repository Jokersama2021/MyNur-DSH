// node --test tests/harness-paths.mjs (no DSH host or Python installation needed)
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { apply } from '../index.js'

const windows = process.platform === 'win32'
const python = windows ? 'C:\\开发 工具\\python.exe' : '/开发 工具/python3'
const outputRoot = windows ? 'D:/我的 作品 (2)' : '/我的 作品 (2)'

function register(config, env = {}) {
  const saved = process.env
  process.env = { MYNUR_HARNESS_PYTHON: python, MYNUR_HARNESS_OUTPUT: outputRoot, ...env }
  const registrations = []
  try {
    apply({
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

test('allow a fully qualified Windows interpreter on a share', { skip: !windows }, () => {
  const command = '\\\\server\\share\\python.exe'
  assert.equal(register({ python: command }).command, command)
})

test('use the platform fallback when PATH has no launcher', () => {
  const server = register({}, { MYNUR_HARNESS_PYTHON: '', PATH: '' })
  assert.equal(server.command, windows ? 'python.exe' : 'python3')
  assert.equal(server.args[0], '-I')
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
  test('reject invalid ' + setting + ' before registration without revealing the path', () => {
    const invalid = ['private/path']
    if (windows) {
      invalid.push('C:private', '\\private', '/private')
      if (setting === 'outputRoot') invalid.push('\\\\server\\private\\dir', '//server/private/dir')
    }
    for (const path of invalid) {
      for (const run of [
        () => register({ [setting]: path }),
        () => register({}, { [variable]: path }),
      ]) {
        assert.throws(run, error => error.message.includes(setting) && !error.message.includes('private'))
      }
    }
  })
}
