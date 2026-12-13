import { describe, expect, it } from 'vitest'

import { base64UrlToBytes, isIos, sameKey } from './push.ts'

describe('base64UrlToBytes', () => {
  it('decodes base64url without padding', () => {
    expect([...base64UrlToBytes('AQID_-8')]).toEqual([1, 2, 3, 255, 239])
  })
})

describe('sameKey', () => {
  const key = new Uint8Array([1, 2, 3])
  it('compares bytes', () => {
    expect(sameKey(new Uint8Array([1, 2, 3]).buffer, key)).toBe(true)
    expect(sameKey(new Uint8Array([1, 2, 4]).buffer, key)).toBe(false)
    expect(sameKey(new Uint8Array([1, 2]).buffer, key)).toBe(false)
    expect(sameKey(null, key)).toBe(false)
  })
})

describe('isIos', () => {
  it('spots iPhones and iPads that claim to be Macs', () => {
    expect(isIos('Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)', 5)).toBe(true)
    expect(isIos('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)', 5)).toBe(true)
    expect(isIos('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)', 0)).toBe(false)
    expect(isIos('Mozilla/5.0 (Linux; Android 16; Pixel 7)', 5)).toBe(false)
  })
})
