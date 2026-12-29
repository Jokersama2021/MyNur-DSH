// node tests/harness-smoke.mjs [npm project containing @deepseek-ai/dsh] [installed plugin directory]
import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'

const host = createRequire(resolve(process.argv[2] ?? '.', 'package.json'))
const entry = host.resolve(resolve(process.argv[3] ?? join(import.meta.dirname, '..')))
const { Context } = host('@deepseek-ai/cordis')
const { NativeToolRegistry } = host('@deepseek-ai/dsh-tools/pipeline')
const prefix = 'mcp__mynur__'
const names = [
  'create_project', 'create_ssvep_project', 'list_templates', 'rehearse_experiment',
  'simulate_project', 'simulate_ssvep_project', 'validate_project', 'validate_ssvep_project',
]

test('DeepSeek Harness loads, runs and removes the MyNur stdio tools', { timeout: 30_000 }, async t => {
  const ctx = new Context()
  const output = await mkdtemp(resolve(tmpdir(), 'MyNur 星港 '))
  const previous = process.env.MYNUR_HARNESS_OUTPUT
  process.env.MYNUR_HARNESS_OUTPUT = output
  t.after(() => ctx.fiber.dispose())
  t.after(async () => {
    if (previous === undefined) delete process.env.MYNUR_HARNESS_OUTPUT
    else process.env.MYNUR_HARNESS_OUTPUT = previous
    await rm(output, { recursive: true, force: true })
  })

  for (const service of ['session-data-persisted', 'session-projection', 'system-prompt', 'tools']) {
    await ctx.plugin(host(`@deepseek-ai/dsh-${service}`).default).await()
  }
  ctx.tools.setRoot(new NativeToolRegistry())
  await ctx.plugin(host('@deepseek-ai/dsh-mcp-manager').default, {}).await()
  const tools = () => ctx.tools.getAll().map(tool => tool.name).sort()
  assert.deepEqual(ctx.mcpManager.list(), [])
  assert.deepEqual(tools(), [])
  const plugin = ctx.plugin(await import(pathToFileURL(entry)))
  await plugin.await()
  await t.waitFor(() => {
    const [server] = ctx.mcpManager.list()
    assert.equal(server?.name, 'mynur')
    assert.equal(server.configured, true)
    assert.equal(server.status.state, 'connected', JSON.stringify(server.status))
    assert.equal(server.status.toolCount, names.length)
  }, { timeout: 10_000 })
  assert.deepEqual(tools(), names.map(name => prefix + name))
  t.diagnostic(`dsh-mcp-manager ${host('@deepseek-ai/dsh-mcp-manager/package.json').version} loaded ${tools().join(', ')}`)

  let id = 0
  async function call(name, args = {}, expectedError) {
    const { results } = await ctx.tools.execute({
      calls: [{ type: 'tool-call', id: String(++id), name: prefix + name, arguments: JSON.stringify(args) }],
      signal: t.signal,
    })
    const { result } = results[0]
    assert.equal(result.isError, !!expectedError, `${name}: ${result.error?.message ?? 'unexpected success'}`)
    if (expectedError) return assert.equal(result.error.info.code, expectedError)
    assert.equal(result.value.structuredContent?.ok, true, name)
    const text = result.content.find(block => block.type === 'text' && block.text.trim())?.text
    assert.ok(text, name)
    if (name === 'simulate_project') assert.deepEqual(JSON.parse(text), result.value.structuredContent)
    return result.value.structuredContent
  }

  const { templates } = await call('list_templates')
  for (const [template_id, project_id, title] of [['lighthouse', 'harbor', '星港灯塔'], ['racer', 'track', '星港赛道']]) {
    const config = { title, goal: 5, palette: 'aurora', threshold: 0.6 }
    assert.ok(templates.some(template => template.template_id === template_id), template_id)
    const args = { project_id, template_id, config }
    const created = await call('create_project', args)
    const page = join(output, project_id, 'index.html')
    assert.equal(resolve(output, created.entry), page)
    const html = await readFile(page, 'utf8')
    assert.ok(html.includes(title))
    assert.equal((await call('validate_project', { project_id })).valid, true)
    const mixed = await call('simulate_project', { project_id })
    const { frames, stars, completed, completed_at } = mixed
    assert.equal(mixed.scenario, 'mixed')
    assert.ok(Array.isArray(frames) && frames.length > 0)
    const all = await call('simulate_project', { project_id, scenario: 'all' })
    assert.equal(all.scenario, 'all')
    assert.ok(!('frames' in all))
    for (const key of ['source', 'window_s', 'step_s', 'duration_s', 'threshold', 'goal']) {
      assert.ok(key in all)
      assert.equal(all[key], mixed[key], key)
    }
    assert.deepEqual(Object.keys(all.results).sort(), ['dropout', 'mixed', 'poor_quality', 'steady'])
    for (const summary of Object.values(all.results)) {
      assert.deepEqual(Object.keys(summary).sort(), ['completed', 'completed_at', 'stars'])
    }
    assert.deepEqual(all.results.mixed, { stars, completed, completed_at })
    await call('create_project', { ...args, config: { ...config, title: '另一项目' } }, 'MCP_TOOL_ERROR')
    assert.equal(await readFile(page, 'utf8'), html, `Duplicate creation modified ${project_id}`)
    t.diagnostic(`${template_id} validated, simulated ${frames.length} frames and rejected duplicate creation`)
  }

  const reader = { project_id: 'reading' }
  const created = await call('create_ssvep_project', { ...reader, preset: 'reader' })
  assert.equal(created.entry, 'reading/main.py')
  assert.equal((await call('validate_ssvep_project', reader)).valid, true)
  const demo = await call('simulate_ssvep_project', reader)
  assert.equal(demo.device_checked, false)
  assert.deepEqual(demo.actions.map(a => a.command), ['previous', 'next'])
  const { assessment } = await call('simulate_ssvep_project', { ...reader, scenario: 'all' })
  assert.equal(assessment.passed, true)
  assert.deepEqual(assessment.scenarios.dropout.commands, ['previous', 'next'])
  assert.deepEqual(assessment.scenarios.idle.commands, [])
  assert.deepEqual(assessment.scenarios.ambiguous.commands, [])
  const marked = await call('rehearse_experiment', reader)
  assert.equal(marked.origin, 'synthetic')
  assert.equal(marked.fit, true)
  const plain = await call('rehearse_experiment', { ...reader, markers: false })
  assert.equal(plain.fit, false)
  assert.equal(plain.validation, null)
  await call('create_ssvep_project', reader, 'MCP_TOOL_ERROR')
  t.diagnostic('Reader created, checked and exercised on synthetic input, with and without markers')

  await plugin.dispose()
  assert.deepEqual(ctx.mcpManager.list(), [])
  assert.deepEqual(tools(), [])
  await call('list_templates', {}, 'UNKNOWN_TOOL')
})
