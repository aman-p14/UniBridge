/**
 * Onboarding progress for the current browser tab: the step and the answers so far, so a refresh
 * or "Finish later" doesn't lose them. `sessionStorage`, not `localStorage`: students use school and
 * library computers, and closing the tab should forget it.
 *
 * What's stored is only what the member chose in the wizard (goals, universities, majors, courses,
 * interests, preferences), never an email address, password, token or anything from the session.
 * It's tied to one account: a different member signing in on the same tab never sees it, and it's
 * cleared on completion and on sign-out.
 */

const KEY = "ub_onboarding_draft";
const VERSION = 1;

interface Stored<T> {
  v: typeof VERSION;
  userId: string;
  step: number;
  draft: T;
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null; // blocked storage (private modes, some school policies): progress simply isn't kept
  }
}

/** Saves the member's progress. Fails silently when storage is unavailable or full. */
export function saveOnboardingDraft<T>(userId: string, step: number, draft: T): void {
  try {
    const value: Stored<T> = { v: VERSION, userId, step, draft };
    storage()?.setItem(KEY, JSON.stringify(value));
  } catch {
    // Quota or serialization problems: carry on without saving.
  }
}

/**
 * The member's saved progress, or `null`. Anything saved for another account, by an older version,
 * or unreadable is removed rather than returned.
 */
export function loadOnboardingDraft<T>(userId: string, isDraft: (value: unknown) => value is T, maxStep: number): { step: number; draft: T } | null {
  const store = storage();
  if (!store) return null;
  let parsed: Partial<Stored<unknown>> | null = null;
  try {
    const raw = store.getItem(KEY);
    if (!raw) return null;
    parsed = JSON.parse(raw) as Partial<Stored<unknown>>;
  } catch {
    parsed = null;
  }
  const valid =
    parsed !== null &&
    parsed.v === VERSION &&
    parsed.userId === userId &&
    Number.isInteger(parsed.step) &&
    (parsed.step as number) >= 0 &&
    (parsed.step as number) <= maxStep &&
    isDraft(parsed.draft);
  if (!valid) {
    clearOnboardingDraft();
    return null;
  }
  return { step: parsed!.step as number, draft: parsed!.draft as T };
}

/** Forgets any saved progress (completion, sign-out, a different account). */
export function clearOnboardingDraft(): void {
  try {
    storage()?.removeItem(KEY);
  } catch {
    // Nothing to clear.
  }
}
