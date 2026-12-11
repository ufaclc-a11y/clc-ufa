import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import vm from 'node:vm'
import ts from 'typescript'
import nodemailer, { type SendMailOptions } from 'nodemailer'

const root = fileURLToPath(new URL('../', import.meta.url))
type Route = { POST(request: Request): Promise<Response> }

// Execute actual route/helper sources. Only final SMTP, request response adapter,
// and rate-limit storage are replaced. streamTransport builds real MIME offline.
function fixture() {
  const sent: SendMailOptions[] = []
  const envelopes: { from: string | false; to: string[] }[] = []
  const buffers: boolean[][] = []
  const messages: Buffer[] = []
  const transport = nodemailer.createTransport({ streamTransport: true, buffer: true })
  const fakeMailer = {
    createTransport: () => ({
      verify: async () => true,
      async sendMail(data: SendMailOptions) {
        buffers.push((data.attachments ?? []).map(a => Buffer.isBuffer(a.content)))
        const info = await transport.sendMail(data)
        assert.ok(Buffer.isBuffer(info.message))
        messages.push(info.message)
        sent.push(data)
        envelopes.push(info.envelope)
        return { ...info, accepted: info.envelope.to }
      },
    }),
  }
  const modules = new Map<string, { exports: Record<string, unknown> }>()
  function load(file: string): Record<string, unknown> {
    const path = resolve(root, file)
    const cached = modules.get(path)
    if (cached) return cached.exports
    const compiledModule = { exports: {} as Record<string, unknown> }
    modules.set(path, compiledModule)
    const source = ts.transpileModule(readFileSync(path, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
    }).outputText
    function requireModule(name: string): unknown {
      if (name === 'nodemailer') return fakeMailer
      if (name === 'next/server') return {
        NextResponse: { json: (body: unknown, init?: ResponseInit) => new Response(JSON.stringify(body), init) },
      }
      if (name === '@/lib/rate-limit') return {
        rateLimit: () => ({ ok: true }), clientIp: () => 'synthetic',
      }
      const relative = name.startsWith('@/') ? name.slice(2)
        : name.startsWith('.') ? resolve(dirname(path), name) : null
      if (relative && existsSync(resolve(root, relative + '.ts'))) return load(relative + '.ts')
      throw new Error(`Unexpected import in offline route test: ${name}`)
    }
    vm.runInNewContext(source, {
      module: compiledModule, exports: compiledModule.exports, require: requireModule,
      process: { env: { SMTP_USER: 'sender@example.invalid', SMTP_PASS: 'synthetic', SMTP_TO: 'manager@example.invalid' } },
      Request, Response, File, FormData, Buffer, URL,
      console: { error: () => {} },
    }, { filename: path })
    return compiledModule.exports
  }
  async function post(body: unknown, route = 'send-email') {
    return (load(`app/api/${route}/route.ts`) as unknown as Route).POST(new Request('http://localhost/api/offline-test', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }))
  }
  return { post, load, sent, envelopes, buffers, messages }
}

test('JSON and multipart inquiry fields share the same length bound', async () => {
  const f = fixture()
  const fields = { name: 'A'.repeat(2501), contact: 'B'.repeat(2501), comment: 'C'.repeat(2501) }
  const response = await f.post(fields)
  assert.equal(response.status, 200)
  assert.equal(f.sent.length, 1)
  assert.equal(f.sent[0].subject, `Заявка с сайта от ${'A'.repeat(2000)}`)
  assert.ok(typeof f.sent[0].html === 'string')
  assert.ok(f.sent[0].html.includes('B'.repeat(2000)))
  assert.ok(!f.sent[0].html.includes('B'.repeat(2001)))
  assert.ok(!f.sent[0].html.includes('C'.repeat(2001)))

  const multipart = new FormData()
  for (const [key, value] of Object.entries(fields)) multipart.set(key, value)
  const other = fixture()
  const route = other.load('app/api/send-email/route.ts') as unknown as Route
  const formResponse = await route.POST(new Request('http://localhost/api/offline-test', { method: 'POST', body: multipart }))
  assert.equal(formResponse.status, 200)
  assert.equal(other.sent[0].subject, f.sent[0].subject)
  assert.equal(other.sent[0].html, f.sent[0].html)
})

test('accepted form mail includes the known 2GIS campaign from the tagged landing', async () => {
  const f = fixture()
  const route = f.load('app/api/send-email/route.ts') as unknown as Route
  const form = new FormData()
  form.set('contact', 'synthetic')
  const response = await route.POST(new Request('https://clc-ufa.ru/api/send-email', {
    method: 'POST', body: form,
    headers: { Referer: 'https://clc-ufa.ru/?utm_source=2gis&utm_medium=paid&utm_campaign=clc_2gis_606860293_03&utm_content=search_website_button&text=never-copy-this' },
  }))
  assert.deepEqual(await response.json(), { ok: true, submitted: true })
  assert.match(String(f.sent[0].html), /clc_2gis_606860293_03/)
  assert.doesNotMatch(String(f.sent[0].html), /never-copy-this/)
})

test('untagged, foreign and ambiguous referrers do not add a campaign to form mail', async () => {
  const f = fixture()
  const route = f.load('app/api/send-email/route.ts') as unknown as Route
  const tags = '?utm_source=2gis&utm_medium=paid&utm_campaign=clc_2gis_606860293_03&utm_content=search_website_button'
  for (const referer of ['', 'not a URL', 'https://clc-ufa.ru/', `https://example.invalid/${tags}`, `https://clc-ufa.ru/${tags}&utm_source=other`]) {
    const form = new FormData()
    form.set('contact', 'synthetic')
    form.set('utm_campaign', 'clc_2gis_606860293_03')
    const response = await route.POST(new Request('https://clc-ufa.ru/api/send-email', {
      method: 'POST', body: form, headers: referer ? { Referer: referer } : {},
    }))
    assert.equal(response.status, 200)
    assert.doesNotMatch(String(f.sent.at(-1)?.html), /clc_2gis_606860293_03/)
  }
})

test('normal inquiry cannot change recipients or load attachment paths from JSON', async () => {
  const f = fixture()
  const response = await f.post({
    name: 'Synthetic', contact: 'customer@example.invalid', comment: '<script>unsafe</script>',
    to: 'other@example.invalid', cc: ['other@example.invalid'], bcc: 'other@example.invalid',
    replyTo: 'other@example.invalid', attachments: [{ path: '/synthetic/never-read', href: 'https://example.invalid/not-fetched' }],
  })
  assert.equal(response.status, 200)
  assert.equal(f.sent.length, 1)
  assert.equal(f.envelopes[0].from, 'sender@example.invalid')
  assert.deepEqual(f.envelopes[0].to, ['manager@example.invalid'])
  assert.equal(f.sent[0].cc, undefined)
  assert.equal(f.sent[0].replyTo, undefined)
  assert.equal(f.sent[0].attachments?.length, 0)
  assert.ok(typeof f.sent[0].html === 'string' && f.sent[0].html.includes('&lt;script&gt;'))
})

test('malformed JSON, missing contacts and spam never compose mail', async () => {
  const f = fixture()
  const route = f.load('app/api/send-email/route.ts') as unknown as Route
  const malformed = await route.POST(new Request('http://localhost/api/offline-test', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{broken',
  }))
  assert.equal(malformed.status, 400)
  assert.equal((await f.post({})).status, 400)
  assert.equal((await f.post({ contact: '   ' })).status, 400)
  const spam = await f.post({ company: 'synthetic-spam', contact: 'synthetic' })
  assert.deepEqual(await spam.json(), { ok: true, submitted: false })
  assert.equal(f.sent.length, 0)
})

test('ordinary multipart attachments remain buffered and invalid extensions rejected', async () => {
  const f = fixture()
  const route = f.load('app/api/send-email/route.ts') as unknown as Route
  for (const [filename, expected] of [['synthetic.pdf', 200], ['synthetic.exe', 400]] as const) {
    const form = new FormData()
    form.set('contact', 'synthetic')
    form.set('files', new File(['synthetic bytes'], filename))
    const response = await route.POST(new Request('http://localhost/api/offline-test', { method: 'POST', body: form }))
    assert.equal(response.status, expected)
  }
  assert.equal(f.sent.length, 1)
  assert.equal(f.buffers[0].length, 1)
  assert.equal(f.buffers[0][0], true)
  const mime = f.messages[0].toString('utf8')
  assert.match(mime, /Content-Type: multipart\/mixed;/)
  assert.match(mime, /filename=synthetic\.pdf/)
  assert.ok(mime.includes(Buffer.from('synthetic bytes').toString('base64')))
})

test('store order still composes real mail with fixed envelope and catalogue prices', async () => {
  const f = fixture()
  const catalogue = f.load('data/shop.ts').shopItems as { id: number; price: number }[]
  const item = catalogue.find(i => i.price > 0)
  assert.ok(item)
  const response = await f.post({
    name: 'Synthetic', contact: 'synthetic@example.invalid', delivery: 'pickup',
    lines: [{ id: item.id, qty: 1, price: 1 }], to: 'other@example.invalid',
  }, 'order')
  assert.equal(response.status, 200)
  const result = await response.json()
  assert.equal(result.total, item.price)
  assert.equal(f.sent.length, 1)
  assert.deepEqual(f.envelopes[0].to, ['manager@example.invalid'])
  assert.equal(f.envelopes[0].from, 'sender@example.invalid')
})

test('JSON inquiry fields reject non-string values before mail composition', async () => {
  for (const body of [null, [], 'invalid', { contact: { nested: true } }, { contact: 'valid', name: [] }, { contact: 'valid', company: 1 }]) {
    const f = fixture()
    const response = await f.post(body)
    assert.equal(response.status, 400)
    assert.equal(f.sent.length, 0)
  }
})
