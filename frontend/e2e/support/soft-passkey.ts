import type { BrowserContext } from "@playwright/test";

/**
 * A software passkey for the E2E browsers (fictional; test-only). Installed as an init script, it
 * stands in for the platform authenticator behind `navigator.credentials` in every browser
 * (Chromium, Firefox and WebKit alike), producing real WebAuthn responses: "none" attestation and
 * ECDSA P-256 assertions with a moving signature counter. Everything above the authenticator is
 * real: @simplewebauthn/browser, the proxy, the staff service, py_webauthn and the database's
 * attestation check. Keys live in the test browser context's localStorage.
 */
function installSoftPasskey() {
  const STORE = "__ub_soft_passkeys";
  const enc = new TextEncoder();
  const b64u = (bytes: Uint8Array) =>
    btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const unb64u = (value: string) => {
    const binary = atob(value.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((value.length + 3) % 4));
    return Uint8Array.from(binary, (c) => c.charCodeAt(0));
  };
  const bytes = (buffer: ArrayBuffer | ArrayBufferView) =>
    buffer instanceof ArrayBuffer ? new Uint8Array(buffer) : new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength);
  const concat = (...parts: Uint8Array[]) => {
    const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
    let offset = 0;
    for (const part of parts) {
      out.set(part, offset);
      offset += part.length;
    }
    return out;
  };
  const u32 = (n: number) => new Uint8Array([(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255]);

  // Minimal CBOR (maps, text and byte strings, small integers): all WebAuthn needs here.
  const head = (major: number, length: number) =>
    length < 24
      ? new Uint8Array([(major << 5) | length])
      : length < 256
        ? new Uint8Array([(major << 5) | 24, length])
        : new Uint8Array([(major << 5) | 25, length >> 8, length & 255]);
  const cbor = (value: unknown): Uint8Array => {
    if (typeof value === "number") return value >= 0 ? head(0, value) : head(1, -1 - value);
    if (typeof value === "string") {
      const data = enc.encode(value);
      return concat(head(3, data.length), data);
    }
    if (value instanceof Uint8Array) return concat(head(2, value.length), value);
    const entries = [...(value as Map<unknown, unknown>).entries()];
    return concat(head(5, entries.length), ...entries.flatMap(([k, v]) => [cbor(k), cbor(v)]));
  };
  const der = (raw: Uint8Array) => {
    const integer = (part: Uint8Array) => {
      let i = 0;
      while (i < part.length - 1 && part[i] === 0) i++;
      let trimmed = part.slice(i);
      if (trimmed[0]! & 0x80) trimmed = concat(new Uint8Array([0]), trimmed);
      return concat(new Uint8Array([0x02, trimmed.length]), trimmed);
    };
    const body = concat(integer(raw.slice(0, 32)), integer(raw.slice(32)));
    return concat(new Uint8Array([0x30, body.length]), body);
  };

  type Stored = { id: string; rpId: string; jwk: JsonWebKey; count: number };
  const load = (): Stored[] => JSON.parse(localStorage.getItem(STORE) ?? "[]") as Stored[];
  const save = (keys: Stored[]) => localStorage.setItem(STORE, JSON.stringify(keys));
  const sha256 = async (data: Uint8Array) => new Uint8Array(await crypto.subtle.digest("SHA-256", data as BufferSource));
  const clientData = (type: string, challenge: ArrayBuffer | ArrayBufferView) =>
    enc.encode(JSON.stringify({ type, challenge: b64u(bytes(challenge)), origin: location.origin, crossOrigin: false }));

  // Linux WebKit (Playwright's) ships without WebAuthn: provide the objects the library checks.
  if (!navigator.credentials) {
    Object.defineProperty(navigator, "credentials", { value: {}, configurable: true });
  }
  if (typeof window.PublicKeyCredential !== "function") {
    const stub = function PublicKeyCredential() {} as unknown as Record<string, unknown>;
    stub.isUserVerifyingPlatformAuthenticatorAvailable = async () => true;
    stub.isConditionalMediationAvailable = async () => false;
    Object.defineProperty(window, "PublicKeyCredential", { value: stub, configurable: true });
  }
  const credentials = navigator.credentials as CredentialsContainer & Record<string, unknown>;
  credentials.create = async (options?: CredentialCreationOptions) => {
    const publicKey = options!.publicKey!;
    const rpId = publicKey.rp.id ?? location.hostname;
    const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
    const pub = await crypto.subtle.exportKey("jwk", pair.publicKey);
    const id = crypto.getRandomValues(new Uint8Array(32));
    const cose = cbor(
      new Map<number, unknown>([
        [1, 2],
        [3, -7],
        [-1, 1],
        [-2, unb64u(pub.x!)],
        [-3, unb64u(pub.y!)],
      ]),
    );
    const authData = concat(
      await sha256(enc.encode(rpId)),
      new Uint8Array([0x45]), // UP | UV | AT
      u32(0),
      new Uint8Array(16),
      new Uint8Array([0, id.length]),
      id,
      cose,
    );
    const attestation = cbor(new Map<string, unknown>([["fmt", "none"], ["attStmt", new Map()], ["authData", authData]]));
    save([...load(), { id: b64u(id), rpId, jwk: await crypto.subtle.exportKey("jwk", pair.privateKey), count: 0 }]);
    return {
      id: b64u(id),
      rawId: id.buffer,
      type: "public-key",
      authenticatorAttachment: "platform",
      response: {
        clientDataJSON: clientData("webauthn.create", publicKey.challenge).buffer,
        attestationObject: attestation.buffer,
        getTransports: () => ["internal"],
        getAuthenticatorData: () => authData.buffer,
        getPublicKey: () => null,
        getPublicKeyAlgorithm: () => -7,
      },
      getClientExtensionResults: () => ({}),
    } as unknown as Credential;
  };
  credentials.get = async (options?: CredentialRequestOptions) => {
    const publicKey = options!.publicKey!;
    const rpId = publicKey.rpId ?? location.hostname;
    const allowed = (publicKey.allowCredentials ?? []).map((c) => b64u(bytes(c.id)));
    const keys = load();
    const key = keys.find((k) => k.rpId === rpId && (allowed.length === 0 || allowed.includes(k.id)));
    if (!key) throw new DOMException("No passkey for this site", "NotAllowedError");
    key.count += 1;
    save(keys);
    const privateKey = await crypto.subtle.importKey("jwk", key.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
    const authData = concat(await sha256(enc.encode(rpId)), new Uint8Array([0x05]), u32(key.count));
    const client = clientData("webauthn.get", publicKey.challenge);
    const raw = new Uint8Array(
      await crypto.subtle.sign(
        { name: "ECDSA", hash: "SHA-256" },
        privateKey,
        concat(authData, await sha256(client)) as BufferSource,
      ),
    );
    const id = unb64u(key.id);
    return {
      id: key.id,
      rawId: id.buffer,
      type: "public-key",
      authenticatorAttachment: "platform",
      response: {
        clientDataJSON: client.buffer,
        authenticatorData: authData.buffer,
        signature: der(raw).buffer,
        userHandle: null,
      },
      getClientExtensionResults: () => ({}),
    } as unknown as Credential;
  };
}

export async function addSoftPasskey(context: BrowserContext): Promise<void> {
  await context.addInitScript(installSoftPasskey);
}
