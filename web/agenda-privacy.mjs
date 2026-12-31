/** Portable, authenticated protection for visitor choices. No persisted key or provider. */
const codec = new TextEncoder();
const format = 'eventna.protected/1';
export const protectedFileLimit = 224 * 1024;

function base64(bytes) {
  let raw = '';
  for (let i = 0; i < bytes.length; i += 8192) {
    raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
  }
  return btoa(raw);
}

function decode(value, length) {
  if (typeof value !== 'string') throw new Error('AGENDA_LOCKED');
  const bytes = Uint8Array.from(atob(value), c => c.charCodeAt(0));
  if ((length && bytes.length !== length) || base64(bytes) !== value) throw new Error('AGENDA_LOCKED');
  return bytes;
}

export function requirePassphrase(value) {
  if (!globalThis.crypto?.subtle) throw new Error('AGENDA_CRYPTO_UNAVAILABLE');
  if (typeof value !== 'string' || [...value.trim()].length < 12 || value.length > 256) {
    throw new Error('AGENDA_SHORT_PASSWORD');
  }
}

export async function protectAgenda(scope, value) {
  requirePassphrase(value);
  const material = await crypto.subtle.importKey('raw', codec.encode(value), 'PBKDF2', false, ['deriveKey']);
  const context = [format, scope.origin, scope.event];
  const cache = new Map();
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const associatedData = purpose => codec.encode(JSON.stringify([...context, purpose]));
  async function key(bytes) {
    const id = base64(bytes);
    if (!cache.has(id)) {
      if (cache.size >= 32) cache.delete(cache.keys().next().value);
      cache.set(id, crypto.subtle.deriveKey(
        {name:'PBKDF2', salt:bytes, iterations:600000, hash:'SHA-256'}, material,
        {name:'AES-GCM', length:256}, false, ['encrypt', 'decrypt']));
    }
    return cache.get(id);
  }
  return {
    async folderName() {
      const digest = await crypto.subtle.digest('SHA-256', associatedData('folder'));
      const hex = Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2,'0')).join('');
      return 'Eventna-private-' + hex;
    },
    async seal(text, purpose) {
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const params = {name:'AES-GCM', iv, additionalData:associatedData(purpose)};
      const bytes = await crypto.subtle.encrypt(params, await key(salt), codec.encode(text));
      return JSON.stringify({format, salt:base64(salt), iv:base64(iv), data:base64(new Uint8Array(bytes))});
    },
    async open(raw, purpose) {
      try {
        if (typeof raw !== 'string' || raw.length > 352 * 1024) throw new Error();
        const packet = JSON.parse(raw);
        if (packet.format !== format || Object.keys(packet).length !== 4) throw new Error();
        const params = {name:'AES-GCM', iv:decode(packet.iv, 12), additionalData:associatedData(purpose)};
        const data = decode(packet.data);
        const clear = await crypto.subtle.decrypt(params, await key(decode(packet.salt, 16)), data);
        return new TextDecoder('utf-8', {fatal:true}).decode(clear);
      } catch {
        throw new Error('AGENDA_LOCKED');
      }
    }
  };
}

export function protectedCopy(raw) {
  return JSON.parse(raw)?.format === format;
}
