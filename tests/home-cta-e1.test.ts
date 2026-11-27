import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const hero = readFileSync('components/HomeHero.tsx', 'utf8')

test('E1 primary CTA is a same-tab anchor to the existing calculation form', () => {
  const primary = hero.match(/<a className=\{styles\.primary\}([^>]*)>([\s\S]*?)<\/a>/)
  assert.ok(primary)
  assert.match(primary[1], /href="#calc"/)
  assert.doesNotMatch(primary[1], /target=|rel=/)
  assert.match(primary[2], /Получить расчёт/)
  const form = readFileSync('components/OrderForm.tsx', 'utf8')
  assert.match(form, /<form id="calc"/)
  assert.match(form, /scrollMarginTop: '6rem'/)
})

test('E1 preserves the product button and all five direct hero contact channels', () => {
  assert.match(hero, /className=\{styles.secondary\} href="\/products"/)
  assert.match(hero, /Посмотреть изделия/)
  for (const channel of ['telegram', 'whatsapp', 'vk', 'max']) {
    assert.ok(hero.includes(`className={styles.${channel}} href={business.${channel}} target="_blank" rel="noopener noreferrer"`), channel)
  }
  assert.ok(hero.includes('href={`mailto:${business.email}`}'))
})
