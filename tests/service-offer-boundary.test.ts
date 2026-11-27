import assert from 'node:assert/strict'
import { test } from 'node:test'
import { seoPages } from '../data/seo-pages'
import { services } from '../data/services'

test('legacy constructions URL offers supported flat signs, cutting and printing only', () => {
  const page = seoPages.find(p => p.slug === 'reklamnye-konstruktsii-ufa')
  assert.ok(page, 'preserve the existing indexed URL')
  assert.ok(page.keywords, 'the corrected offer must provide explicit SEO keywords')
  const offer = [page.title, page.h1, page.description, page.bodyText, ...page.keywords].join(' ')
  assert.doesNotMatch(offer, /лайтбокс|световые короба|стенды|рекламные конструкции|под ключ/iu)
  assert.match(page.h1, /плоские вывески/iu)
  assert.match(offer, /акрил/iu)
  assert.match(offer, /ПВХ/u)
  assert.match(offer, /резк/iu)
  assert.match(offer, /УФ-печат/iu)
})

test('CNC entry uses supported flat-sign label and retains the legacy destination', () => {
  const service = services.find(s => s.slug === 'frezernaya-rezka-chpu')
  assert.ok(service)
  assert.ok(service.useCases.includes('Плоские вывески'))
  assert.equal(service.useCaseLinks?.['Плоские вывески'], '/reklamnye-konstruktsii-ufa')
  assert.ok(!service.useCases.includes('Рекламные конструкции'))
  assert.doesNotMatch(service.seoDescription + service.bodyText, /рекламные конструкции/iu)
})
