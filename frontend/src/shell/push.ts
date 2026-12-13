// Turning Web Push on and off for this browser. Permission is asked only from a tap (iPhone
// requires it, and it's kinder everywhere). The service worker shows the pushes (src/sw.ts).
import { api, unwrap } from '../api/client.ts'
import { isOpenUrlMessage } from '../lib/pushMessage.ts'

export type PushSupport = 'supported' | 'unsupported' | 'needs-install'

/** iPhone/iPad, including iPads that report themselves as a Mac. */
export function isIos(userAgent: string, maxTouchPoints: number): boolean {
  return /iPhone|iPad|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)
}

/** On iPhone, push works only in the app opened from the Home Screen (iOS 16.4+). */
export function pushSupport(): PushSupport {
  const standalone =
    globalThis.matchMedia?.('(display-mode: standalone)').matches === true ||
    (navigator as Navigator & { standalone?: boolean }).standalone === true
  if (isIos(navigator.userAgent, navigator.maxTouchPoints) && !standalone) return 'needs-install'
  const capable = 'serviceWorker' in navigator && 'PushManager' in globalThis && 'Notification' in globalThis
  return capable ? 'supported' : 'unsupported'
}

/** The VAPID public key (base64url) as the bytes `pushManager.subscribe` wants. */
export function base64UrlToBytes(value: string): Uint8Array<ArrayBuffer> {
  const base64 = (value + '='.repeat((4 - (value.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const binary = atob(base64)
  const bytes = new Uint8Array(new ArrayBuffer(binary.length))
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
  return bytes
}

/** Was this subscription made with the server's current key? New keys need a new one. */
export function sameKey(current: ArrayBuffer | null, wanted: Uint8Array): boolean {
  if (!current || current.byteLength !== wanted.byteLength) return false
  const bytes = new Uint8Array(current)
  return bytes.every((byte, i) => byte === wanted[i])
}

export class PushSetupError extends Error {}

async function registration(): Promise<ServiceWorkerRegistration> {
  const found = await navigator.serviceWorker.getRegistration()
  if (!found) {
    // `pnpm dev` runs without the service worker; the production build has it.
    throw new PushSetupError('Push needs the installed app (no service worker is running here).')
  }
  return found
}

/** This browser's subscription, if push is on here. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (pushSupport() !== 'supported') return null
  const found = await navigator.serviceWorker.getRegistration()
  return (await found?.pushManager.getSubscription()) ?? null
}

/** Ask for permission, subscribe with the server's key, and register with the API. */
export async function enablePush(): Promise<void> {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new PushSetupError(
      'Notifications are blocked for this app. Allow them in the browser or phone settings, then try again.',
    )
  }
  const { public_key } = await unwrap(api.GET('/api/push/vapid-public-key'))
  const key = base64UrlToBytes(public_key)
  const { pushManager } = await registration()
  let subscription = await pushManager.getSubscription()
  if (subscription && !sameKey(subscription.options.applicationServerKey, key)) {
    await subscription.unsubscribe()
    subscription = null
  }
  subscription ??= await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
  const json = subscription.toJSON()
  if (!json.endpoint || !json.keys?.p256dh || !json.keys.auth) {
    throw new PushSetupError('The browser returned an incomplete push subscription.')
  }
  await unwrap(
    api.POST('/api/push/subscriptions', {
      body: { endpoint: json.endpoint, keys: { p256dh: json.keys.p256dh, auth: json.keys.auth } },
    }),
  )
}

/** Stop pushes to this browser. */
export async function disablePush(): Promise<void> {
  const subscription = await currentSubscription()
  if (!subscription) return
  await unwrap(api.DELETE('/api/push/subscriptions', { body: { endpoint: subscription.endpoint } }))
  await subscription.unsubscribe()
}

/** A tapped push asks this window to open a screen (src/sw.ts). Returns the unsubscriber. */
export function onOpenUrl(open: (url: string) => void): () => void {
  const container = globalThis.navigator?.serviceWorker
  if (!container) return () => {}
  const listener = (event: MessageEvent) => {
    if (isOpenUrlMessage(event.data)) open(event.data.url)
  }
  container.addEventListener('message', listener)
  return () => container.removeEventListener('message', listener)
}
