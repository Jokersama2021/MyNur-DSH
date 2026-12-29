// node tests/harness-smoke.mjs [npm project containing @deepseek-ai/dsh] [installed plugin directory] [unpacked MCP directory]
import assert from 'node:assert/strict'
import { mkdtemp, readdir, readFile, rm } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'

const host = createRequire(resolve(process.argv[2] ?? '.', 'package.json'))
const entry = host.resolve(resolve(process.argv[3] ?? join(import.meta.dirname, '..')))
const mcp = process.argv[4]
if (mcp !== undefined) assert.ok(mcp.trim(), 'Supply the unpacked MCP directory or omit the third argument')
const { Context } = host('@deepseek-ai/cordis')
const { NativeToolRegistry } = host('@deepseek-ai/dsh-tools/pipeline')
const prefix = 'mcp__mynur__'
const comparison = { scenario: 'all', preview: { threshold: 0.85 } }
const strictReader = { scenario: 'all', preview: { min_score: 1 } }
const rehearsal = 'rehearse_experiment'
const names = [
  'create_project', 'create_ssvep_project', 'list_templates', 'rehearse_experiment',
  'simulate_project', 'simulate_ssvep_project', 'validate_project', 'validate_ssvep_project',
]

async function checkReaderPreview(call, reader, original) {
  const result = await call('simulate_ssvep_project', { ...reader, ...strictReader })
  const { preview, ...actual } = result
  assert.deepEqual(actual, original)
  assert.equal(actual.assessment.passed, true)
  assert.equal(preview.min_score, 1)
  assert.equal(preview.min_margin, actual.parameters.min_margin)
  assert.equal(preview.assessment.passed, false)
  return result
}

async function checkSharedProjects(output, game, trial, call) {
  // Reuse the plugin's Python selection (including py.exe -3) and replace only the server.
  const { apply } = await import(pathToFileURL(entry))
  let server
  apply({
    mcpManager: { register: (_, options) => { server = options } },
    inject() {},
  }, { outputRoot: output })
  const index = server.args.indexOf(join(dirname(entry), 'server.py'))
  assert.notEqual(index, -1)
  server.args[index] = resolve(mcp, 'server.py')

  // Call the unpacked server directly, outside the DSH tool registry.
  const sdk = createRequire(host.resolve('@deepseek-ai/dsh-mcp-manager'))
  const { Client } = sdk('@modelcontextprotocol/client')
  const { StdioClientTransport } = sdk('@modelcontextprotocol/client/stdio')
  const client = new Client({ name: 'mynur-smoke', version: '1' })
  const reader = { project_id: 'book' }
  const all = { ...reader, scenario: 'all' }
  const snapshot = async project => {
    const files = await readdir(join(output, project.project_id), { recursive: true, withFileTypes: true })
    const data = new Map()
    for (const file of files.filter(f => f.isFile())) {
      const path = join(file.parentPath, file.name)
      data.set(path, await readFile(path))
    }
    return data
  }
  try {
    const original = await snapshot(game)
    await client.connect(new StdioClientTransport({ command: server.command, args: server.args }))
    const direct = async (name, args, hostClient = client) => {
      const result = await hostClient.callTool({ name, arguments: args })
      assert.equal(result.structuredContent?.ok, true, name)
      return result.structuredContent
    }
    const project_id = game.project_id
    const checkedGame = await call('validate_project', { project_id })
    assert.equal(checkedGame.valid, true)
    assert.equal(checkedGame.project_id, project_id)
    assert.equal(checkedGame.template_id, game.template_id)
    assert.deepEqual(checkedGame.config, game.config)
    assert.equal(checkedGame.entry, `${project_id}/index.html`)
    assert.deepEqual(await direct('validate_project', { project_id }), checkedGame)
    assert.deepEqual(await direct('simulate_project', { project_id, scenario: 'all' }), game)
    assert.deepEqual(await direct('simulate_project', { project_id, ...comparison }), trial)
    await direct('create_ssvep_project', { ...reader, preset: 'reader', config: { min_margin: 0.2 } })
    const before = await snapshot(reader)
    const checked = await call('validate_ssvep_project', reader)
    assert.equal(checked.valid, true)
    assert.equal(checked.controller, 'reader')
    const demo = await call('simulate_ssvep_project', all)
    assert.equal(demo.controller_executed, false)
    assert.equal(demo.device_checked, false)
    assert.deepEqual(demo, await direct('simulate_ssvep_project', all))
    const strict = await checkReaderPreview(call, reader, demo)
    assert.equal(strict.preview.min_margin, 0.2)
    assert.deepEqual(strict, await direct('simulate_ssvep_project', { ...reader, ...strictReader }))
    const experiment = { ...reader, preview: strictReader.preview }
    const report = await call(rehearsal, experiment)
    assert.equal(report.preview.min_margin, 0.2)
    assert.deepEqual(report, await direct(rehearsal, experiment))
    assert.deepEqual(await snapshot(reader), before)
    // Matching IDs, relative entries, titles and scores need not mean the same game.
    assert.equal(server.args.at(-1), output)
    const other = new Client({ name: 'mynur-other', version: '1' })
    try {
      const args = [...server.args.slice(0, -1), join(output, 'other')]
      await other.connect(new StdioClientTransport({ command: server.command, args }))
      const config = { ...game.config, palette: 'sunset' }
      await direct('create_project', { project_id, template_id: 'racer', config }, other)
      const second = await direct('validate_project', { project_id }, other)
      assert.deepEqual(second, { ...checkedGame, template_id: 'racer', config })
      assert.deepEqual(await direct('simulate_project', { project_id, ...comparison }, other),
        { ...trial, template_id: 'racer', config })
      assert.deepEqual(await call('validate_project', { project_id }), checkedGame)
    } finally {
      await other.close()
    }
    assert.deepEqual(await snapshot(game), original)
  } finally {
    await client.close()
  }
}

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
  for (const name of ['simulate_ssvep_project', rehearsal]) {
    const schema = ctx.tools.getAll().find(tool => tool.name === prefix + name).parameters
    const preview = schema.properties.preview
    assert.ok(!schema.required.includes('preview') && !('default' in preview))
    assert.deepEqual(preview.required ?? [], [])
    assert.equal(preview.additionalProperties, false)
    assert.deepEqual(Object.keys(preview.properties).sort(), ['min_margin', 'min_score'])
    for (const rule of Object.values(preview.properties)) {
      assert.equal(rule.type, 'number')
      assert.equal(rule.exclusiveMinimum, 0)
      assert.equal(rule.maximum, 1)
      assert.ok(!('default' in rule))
    }
  }
  t.diagnostic(`dsh-mcp-manager ${host('@deepseek-ai/dsh-mcp-manager/package.json').version} loaded ${tools().join(', ')}`)

  let id = 0
  async function call(name, args = {}, expectedError) {
    const { results } = await ctx.tools.execute({
      calls: [{ type: 'tool-call', id: String(++id), name: prefix + name, arguments: JSON.stringify(args) }],
      signal: t.signal,
    })
    const { result } = results[0]
    assert.equal(result.isError, !!expectedError, `${name}: ${result.error?.message ?? 'unexpected success'}`)
    if (typeof expectedError === 'function') return expectedError(result.error)
    if (expectedError) return assert.equal(result.error.info.code, expectedError)
    assert.equal(result.value.structuredContent?.ok, true, name)
    const text = result.content.find(block => block.type === 'text' && block.text.trim())?.text
    assert.ok(text, name)
    if (name === 'validate_project' || name === 'simulate_project' || name === rehearsal) assert.deepEqual(JSON.parse(text), result.value.structuredContent)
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
    assert.ok(!('preview' in mixed) && !('preview' in all))
    assert.equal(all.template_id, template_id)
    assert.deepEqual(all.config, config)
    const trial = await call('simulate_project', { project_id, ...comparison })
    const win = { stars: 5, completed: true, completed_at: 25 }
    const results = {
      mixed: { stars: 4, completed: false, completed_at: null }, steady: win, poor_quality: win, dropout: win,
    }
    assert.deepEqual(trial, { ...all, preview: { threshold: 0.85, goal: 5, results } })
    const shorter = await call('simulate_project', { project_id, preview: { goal: 3 } })
    assert.deepEqual(shorter, { ...mixed, preview: {
      threshold: 0.6, goal: 3, stars: 3, completed: true, completed_at: 7,
    } })
    assert.equal(await readFile(page, 'utf8'), html, `Preview modified ${project_id}`)
    if (mcp && project_id === 'harbor') {
      await checkSharedProjects(output, all, trial, call)
      t.diagnostic('DSH and MCP verified shared projects and distinguished same-ID games in different roots')
    }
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
  assert.ok(!('preview' in demo))
  assert.deepEqual(demo.actions.map(a => a.command), ['previous', 'next'])
  assert.deepEqual(await call('simulate_ssvep_project', { ...reader, preview: {} }), demo)
  const { preview: single, ...original } = await call('simulate_ssvep_project', { ...reader, preview: { min_margin: 1 } })
  assert.deepEqual(original, demo)
  assert.equal(single.min_score, demo.parameters.min_score)
  assert.equal(single.min_margin, 1)
  assert.equal(single.steps, demo.steps)
  assert.ok(single.states.uncertain > 0)
  assert.deepEqual(single.actions, [])
  const summary = await call('simulate_ssvep_project', { ...reader, scenario: 'all' })
  const { assessment } = await checkReaderPreview(call, reader, summary)
  assert.deepEqual(assessment.scenarios.dropout.commands, ['previous', 'next'])
  assert.deepEqual(assessment.scenarios.idle.commands, [])
  assert.deepEqual(assessment.scenarios.ambiguous.commands, [])
  const unmarked = { ...reader, markers: false }
  const plain = await call(rehearsal, unmarked)
  assert.equal(plain.fit, false)
  assert.equal(plain.validation, null)
  assert.deepEqual(await call(rehearsal, { ...unmarked, preview: {} }), plain)
  await call(rehearsal, { ...unmarked, preview: strictReader.preview }, error => {
    // A host may reject the combination before it reaches the MCP server.
    if (error.info.code !== 'INVALID_ARGS') assert.equal(JSON.parse(error.message).error.code, 'invalid_preview')
  })
  const marked = await call(rehearsal, reader)
  assert.equal(marked.origin, 'synthetic')
  assert.equal(marked.fit, true)
  const { preview, ...actual } = await call(rehearsal, { ...reader, preview: strictReader.preview })
  assert.deepEqual(actual, marked)
  assert.equal(actual.validation.passed, true)
  assert.equal(preview.validation.passed, false)
  assert.equal(preview.min_score, 1)
  assert.equal(preview.min_margin, marked.parameters.min_margin)
  assert.equal(preview.fit, false)
  for (const report of [actual, preview]) {
    assert.equal(report.model_saved, false)
    assert.ok(report.mapping_diagnostic.total > 0)
    const v = report.validation
    assert.deepEqual(v.classes, ['previous', 'next'])
    assert.ok(v.min_accuracy > 0 && v.min_recall > 0)
    assert.equal(v.abstentions_by_class.reduce((a, b) => a + b, 0), v.abstentions)
  }
  await call('create_ssvep_project', reader, 'MCP_TOOL_ERROR')
  t.diagnostic('Reader created, checked and exercised on synthetic input, with and without markers')

  await plugin.dispose()
  assert.deepEqual(ctx.mcpManager.list(), [])
  assert.deepEqual(tools(), [])
  await call('list_templates', {}, 'UNKNOWN_TOOL')
})
