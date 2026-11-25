import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import ts from 'typescript'
import * as jsx from 'react/jsx-runtime'
import { business } from '../data/contacts'
import * as validation from '../lib/order-validation'

type Element = { type: unknown; props: Record<string, unknown> }

function fixture() {
  const states: unknown[] = []
  const refs: { current: unknown }[] = []
  let cursor = 0, refCursor = 0
  const opens: string[] = []
  const requests: FormData[] = []
  const hooks = {
    useState(initial: unknown) {
      const i = cursor++
      if (!(i in states)) states[i] = initial
      return [states[i], (v: unknown) => {
        states[i] = typeof v === 'function' ? v(states[i]) : v
      }]
    },
    useRef(initial: unknown) {
      const i = refCursor++
      return refs[i] ??= { current: initial }
    },
    useEffect() {},
    useCallback: (f: unknown) => f,
  }
  const compiledModule = { exports: {} as Record<string, (...args: unknown[]) => unknown> }
  const code = ts.transpileModule(fs.readFileSync('components/OrderForm.tsx', 'utf8') + '\nexport { buildMessage };', {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText
  vm.runInNewContext(code, {
    module: compiledModule, exports: compiledModule.exports,
    require(name: string) {
      if (name === 'react') return hooks
      if (name === 'react/jsx-runtime') return jsx
      if (name === 'next/link') return { default: 'a' }
      if (name === '@/data/contacts') return { business }
      if (name === '@/lib/order-validation') return validation
      if (name === '@/lib/analytics') return { trackGoal() {} }
      throw new Error(`Unexpected import ${name}`)
    },
    window: { open: (url: string) => opens.push(url), location: { pathname: '/' } }, FormData,
    fetch: async (_url: string, options: { body: FormData }) => {
      requests.push(options.body)
      return { ok: true, json: async () => ({ submitted: true }) }
    },
  })
  const render = () => { cursor = 0; refCursor = 0; return compiledModule.exports.OrderForm() as Element }
  function all(e: unknown): Element[] {
    if (Array.isArray(e)) return e.flatMap(all)
    if (!e || typeof e !== 'object' || !('props' in e)) return []
    const node = e as Element
    return [node, ...all(node.props.children)]
  }
  const find = (predicate: (e: Element) => boolean) => {
    const e = all(render()).find(predicate)
    assert.ok(e, 'Expected control is rendered')
    return e
  }
  const text = (e: unknown): string => {
    if (Array.isArray(e)) return e.map(text).join('')
    if (e && typeof e === 'object' && 'props' in e) return text((e as Element).props.children)
    return typeof e === 'string' ? e : ''
  }
  const chooseFiles = () => (find(e => e.props.id === 'order-files').props.onChange as (e: unknown) => void)({ target: { files: [new File(['sample'], 'макет.png', { type: 'image/png' })] } })
  const ready = () => {
    ;(find(e => e.type === 'input' && e.props.id === 'order-contact').props.onChange as (e: unknown) => void)({ target: { name: 'contact', value: '@example' } })
    ;(find(e => e.props.id === 'order-agreement').props.onChange as (e: unknown) => void)({ target: { checked: true } })
  }
  const click = async (label: string) => {
    const b = find(e => e.type === 'button' && text(e) === label)
    await (b.props.onClick as () => unknown)()
  }
  return { exports: compiledModule.exports, render, find, text, chooseFiles, ready, click, opens, requests }
}

test('messenger message explicitly states selected files have NOT been transmitted', () => {
  const f = fixture()
  const message = f.exports.buildMessage({ contact: '@example' }, [{ name: 'макет.png' }]) as string
  assert.ok(message.includes('⚠️ Файл не передан с сайта'))
  assert.ok(message.includes('Клиент выбрал: макет.png'))
  assert.ok(message.includes('Если вложение не поступило — запросите его у клиента.'))
  assert.ok(!message.includes('вышлю следующим сообщением'))
  assert.ok(!(f.exports.buildMessage({}, []) as string).includes('не передан'))
})

for (const channel of ['Telegram', 'Макс', 'WhatsApp']) {
  test(`${channel}: selected files require confirmation before opening; cancel retains draft`, async () => {
    const f = fixture()
    f.ready()
    f.chooseFiles()
    await f.click(channel)
    assert.equal(f.opens.length, 0, 'No external navigation before explicit confirmation')
    assert.equal(f.requests.length, 0, 'No file upload for messengers')
    assert.ok(f.text(f.render()).includes('Файл нужно отправить отдельно'))
    assert.ok(f.text(f.render()).includes('макет.png'))
    await f.click('Вернуться к заявке')
    assert.equal(f.opens.length, 0)
    await f.click(channel)
    await f.click(`Понятно, открыть ${channel}`)
    assert.equal(f.opens.length, 1)
    const msg = new URL(f.opens[0]).searchParams.get('text') ?? ''
    assert.ok(msg.includes('⚠️ Файл не передан с сайта'))
    assert.ok(msg.includes('макет.png'))
    assert.equal(f.requests.length, 0)
  })
}

test('no files: messenger opens directly without attachment warning', async () => {
  const f = fixture()
  f.ready()
  await f.click('Telegram')
  assert.equal(f.opens.length, 1)
  assert.ok(!f.text(f.render()).includes('Файл нужно отправить отдельно'))
})

test('email: selected files still travel via existing FormData, without messenger warning', async () => {
  const f = fixture()
  f.ready()
  f.chooseFiles()
  const form = f.find(e => e.type === 'form')
  ;(form.props.onSubmit as (e: unknown) => void)({ preventDefault() {} })
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(f.requests.length, 1)
  assert.equal((f.requests[0].get('files') as File).name, 'макет.png')
  assert.equal(f.opens.length, 0)
  assert.ok(!f.text(f.render()).includes('Файл нужно отправить отдельно'))
})
