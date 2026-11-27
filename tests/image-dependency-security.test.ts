import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// Security floors, not exact release pins: later stable releases remain valid.
// Next: GHSA-7qx7-33qx-rqx2; sharp: CVE-2026-96889 and libheif advisories.
const floors: Record<string, readonly number[]> = {
  next: [16, 4, 5],
  sharp: [0, 35, 5],
}

test('image processing dependencies do not regress below patched stable releases', () => {
  const lock = JSON.parse(readFileSync(new URL('../package-lock.json', import.meta.url), 'utf8')) as {
    packages: Record<string, { version?: string }>
  }

  for (const [name, minimum] of Object.entries(floors)) {
    assert.ok(lock.packages[`node_modules/${name}`], `${name} must be locked`)
    for (const [path, entry] of Object.entries(lock.packages)) {
      if (!path.endsWith(`/node_modules/${name}`) && path !== `node_modules/${name}`) continue
      const version = entry.version ?? ''
      assert.match(version, /^\d+\.\d+\.\d+$/, `${path}: require a stable version`)
      const parts = version.split('.').map(Number)
      const firstDifference = parts.findIndex((part, index) => part !== minimum[index])
      assert.ok(
        firstDifference === -1 || parts[firstDifference] > minimum[firstDifference],
        `${path}@${version} must be >= ${minimum.join('.')}`,
      )
    }
  }
})
