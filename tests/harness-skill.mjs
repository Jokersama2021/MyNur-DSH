// node tests/harness-skill.mjs [host npm project] [installed plugin directory]
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'

const host = createRequire(resolve(process.argv[2] ?? '.', 'package.json'))
const { Context } = host('@deepseek-ai/cordis')
const { NativeToolRegistry } = host('@deepseek-ai/dsh-tools/pipeline')
const target = resolve(process.argv[3] ?? resolve(import.meta.dirname, '..'))
const plugin = await import(pathToFileURL(resolve(target, 'index.js')))
const guide = await readFile(resolve(target, 'docs/mynur-develop.md'), 'utf8')
const name = 'mynur-develop'
const expected = [
  'create_project', 'create_ssvep_project', 'list_templates', 'rehearse_experiment',
  'simulate_project', 'simulate_ssvep_project', 'validate_project', 'validate_ssvep_project',
]
  .map(key => 'mcp__mynur__' + key)
const version = id => host('@deepseek-ai/' + id + '/package.json').version
console.log({ node: process.version, cordis: version('cordis'), skills: version('dsh-skill'), manager: version('dsh-mcp-manager') })

for (const order of ['absent', 'before', 'after']) {
  test('skills service ' + order + ' MyNur', { timeout: 20000 }, async t => {
    const ctx = new Context()
    t.after(() => ctx.fiber.dispose())
    async function mount(id, options = {}) {
      const service = host('@deepseek-ai/dsh-' + id)
      const binding = ctx.plugin(service.default ?? service, options)
      await binding.await()
      return binding
    }
    for (const id of ['session-data-persisted', 'session-projection', 'system-prompt', 'tools']) {
      await mount(id)
    }
    ctx.tools.setRoot(new NativeToolRegistry())
    await mount('mcp-manager')
    const tools = () => ctx.tools.getAll().map(t => t.name).filter(k => k.startsWith('mcp__mynur__')).sort()
    async function call(tool, args) {
      const { results } = await ctx.tools.execute({
        calls: [{ id: 'local-' + tool, type: 'tool-call', name: tool, arguments: JSON.stringify(args) }],
        signal: t.signal,
      })
      return results[0].result
    }
    async function checkMcp() {
      await t.waitFor(() => {
        assert.equal(ctx.mcpManager.list().length, 1)
        assert.equal(ctx.mcpManager.list()[0]?.status.state, 'connected')
        assert.deepEqual(tools(), expected)
      }, { timeout: 6000 })
      const reply = await call('mcp__mynur__list_templates', {})
      assert.equal(reply.isError, false)
      assert.deepEqual(reply.value.structuredContent.templates.map(s => s.template_id), ['lighthouse', 'racer'])
    }
    const presetView = { scope: {} }
    let registry
    if (order === 'before') {
      registry = await mount('skill')
      assert.deepEqual(await ctx.skills.list(), [])
    }
    const binding = ctx.plugin(plugin, { outputRoot: resolve('tmp/output') })
    await binding.await()
    await checkMcp()
    t.diagnostic('stdio tools available and list_templates returned both games')
    if (order !== 'before') assert.equal(ctx.get('skills'), undefined)
    if (order === 'after') registry = await mount('skill')
    if (registry) {
      const verify = async () => {
        await t.waitFor(async () => {
          const entries = await ctx.skills.list()
          assert.deepEqual(entries.map(s => s.name), [name])
        })
        const snapshot = await ctx.skills.snapshot(presetView)
        assert.equal(snapshot.complete, true)
        assert.deepEqual(snapshot.skills.map(s => s.name), [name])
        const detail = await ctx.skills.get(name, presetView)
        assert.equal(detail.provider, 'runtime')
        assert.ok(detail.description)
        assert.deepEqual(detail.invocation, { userInvocable: true, modelInvocable: true })
        assert.equal(detail.content, guide)
        assert.equal(detail.source, 'bundled')
        await checkMcp()
      }
      await verify()
      if (order === 'after') {
        await registry.dispose()
        assert.equal(ctx.get('skills'), undefined)
        await checkMcp()
        registry = await mount('skill')
        await verify()
      }
      for (const id of ['agent', 'fs-local', 'working-directory', 'tool-skill']) await mount(id)
      const result = await call('skill', { name })
      assert.equal(result.isError, false, result.error?.message)
      assert.equal(result.value.content, guide)
      t.diagnostic('registry and native skill tool returned the exact Markdown, ' + guide.length + ' chars')
    }
    await binding.dispose()
    assert.deepEqual(tools(), [])
    assert.deepEqual(ctx.mcpManager.list(), [])
    if (registry) {
      assert.deepEqual(await ctx.skills.list(), [])
      assert.equal(await ctx.skills.get(name, presetView), undefined)
      const result = await call('skill', { name })
      assert.equal(result.isError, true)
      assert.equal(result.error.info.code, 'SKILL_NOT_FOUND')
      t.diagnostic('removed registered skill, preset view and stdio tools')
    } else {
      await mount('skill')
      assert.deepEqual(await ctx.skills.list(), [])
    }
  })
}
