import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { blogPosts } from '../data/blog'
import { services } from '../data/services'
import { seoPages } from '../data/seo-pages'

test('sign-material article recommends milling PVC and explicitly excludes laser cutting it', () => {
  const article = blogPosts.find(p => p.slug === 'vyveski-dlya-biznesa-materialy')
  assert.ok(article, 'preserve the indexed article slug')
  const section = article.content.match(/## ПВХ[^\n]*\n([\s\S]*?)(?=\n## |$)/u)
  assert.ok(section, 'retain PVC as an offered sign material')
  assert.doesNotMatch(section[1], /Режется лазером или фрезой/u)
  assert.match(section[1], /Обрабатывается фрезой/u)
  assert.match(section[1], /ПВХ не режем лазером/u)
})

test('PVC remains available for CNC, UV printing and supported flat signs', () => {
  const cnc = services.find(s => s.slug === 'frezernaya-rezka-chpu')
  const uv = services.find(s => s.slug === 'uf-pechat')
  assert.ok(cnc?.materials.includes('ПВХ'))
  assert.ok(uv?.materials.includes('ПВХ'))
  const page = seoPages.find(p => p.slug === 'reklamnye-konstruktsii-ufa')
  assert.ok(page)
  assert.match(page.h1, /ПВХ/u)
  assert.match(page.h1, /Плоские вывески/u)
})

// Scope is the B2B laser card, not every legitimate PVC/CNC/UV mention.
test('B2B laser material list excludes PVC while retaining supported materials', () => {
  const source = readFileSync(new URL('../app/b2b/page.tsx', import.meta.url), 'utf8')
  const card = source.match(/title:\s*'Лазерная резка',\s*desc:\s*'([^']+)'/u)
  assert.ok(card, 'retain the actual B2B laser card')
  assert.doesNotMatch(card[1], /ПВХ|PVC/iu)
  for (const material of ['Фанера', 'акрил', 'МДФ', 'кожа', 'картон']) {
    assert.ok(card[1].includes(material), `preserve ${material}`)
  }
})
