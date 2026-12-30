import test from 'node:test'
import assert from 'node:assert/strict'
import { allWorks, portfolioItems, portfolioCategories } from '../data/portfolio'

test('every photo lists all its categories, shortest label first', () => {
  const label = new Map(portfolioCategories.map(c => [c.id, c.label]))
  const expected = new Map<string, Set<string>>()
  for (const i of portfolioItems) expected.set(i.image, (expected.get(i.image) ?? new Set()).add(label.get(i.category)!))
  for (const i of portfolioItems) {
    assert.deepEqual(new Set(i.categoryLabels), expected.get(i.image), i.image)
    assert.equal(i.categoryLabels.length, expected.get(i.image)!.size, `${i.image}: повтор категории`)
    i.categoryLabels.forEach((l, n, all) => assert.ok(n === 0 || all[n - 1].length <= l.length, `${i.image}: ${all}`))
  }
  assert.ok(portfolioItems.some(i => i.categoryLabels.length > 3))
})

test('all works show each photo once, in the original order', () => {
  const images = allWorks.map(i => i.image)
  assert.deepEqual(images, [...new Set(portfolioItems.map(i => i.image))])
  assert.equal(portfolioCategories[0].count, images.length)
})
