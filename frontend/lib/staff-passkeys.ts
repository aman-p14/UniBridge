import { startAuthentication, startRegistration } from "@simplewebauthn/browser";

import { api, unwrap } from "@/lib/api/client";

/**
 * Staff passkeys (security plan, stage C). The browser ceremony is @simplewebauthn/browser's; the
 * server verifies it (py_webauthn) and the database checks the server's attestation. Nothing
 * here stores or sees a secret: the private key never leaves the authenticator.
 */

type CeremonyOptions = { challenge_id: string; options: Record<string, unknown> };

export async function signInWithPasskey(email: string) {
  const start = (await unwrap(api.POST("/api/v1/staff/sign-in/options", { body: { email } }))) as CeremonyOptions;
  const credential = await startAuthentication({ optionsJSON: start.options as never });
  return unwrap(
    api.POST("/api/v1/staff/sign-in/verify", {
      body: { challenge_id: start.challenge_id, credential: credential as never },
    }),
  );
}

export async function stepUpWithPasskey() {
  const start = (await unwrap(api.POST("/api/v1/staff/step-up/options"))) as CeremonyOptions;
  const credential = await startAuthentication({ optionsJSON: start.options as never });
  return unwrap(
    api.POST("/api/v1/staff/step-up/verify", {
      body: { challenge_id: start.challenge_id, credential: credential as never },
    }),
  );
}

export async function enrollPasskey(token: string, label: string) {
  const start = (await unwrap(api.POST("/api/v1/staff/enroll/options", { body: { token } }))) as CeremonyOptions;
  const credential = await startRegistration({ optionsJSON: start.options as never });
  return unwrap(
    api.POST("/api/v1/staff/enroll/verify", {
      body: { token, challenge_id: start.challenge_id, credential: credential as never, label: label || null },
    }),
  );
}

/** A passkey prompt the person dismissed or that timed out: not an error worth showing loudly. */
export function isPasskeyCancelled(error: unknown): boolean {
  const name = (error as { name?: string } | null)?.name;
  return name === "NotAllowedError" || name === "AbortError";
}
