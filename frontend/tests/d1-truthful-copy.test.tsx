import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { DATA_SOURCE_LABELS } from "@/lib/labels";

// Hardening D1: copy never claims more than the evidence. A school email shows that someone could
// receive mail at a domain; it doesn't confirm enrollment, graduation, identity or endorsement. And
// nothing in the directory comes from a university's own catalog.

const ROOT = path.resolve(__dirname, "..");
const SOURCES = ["app", "components", "lib"];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return name === "api" && dir.endsWith("lib") ? [] : files(full);
    return /\.(tsx?|mdx?)$/.test(name) ? [full] : [];
  });
}

/** User-facing text only: drop comments, so explanations of the rules can still name them. */
function copy(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

const OVERCLAIMS: [RegExp, string][] = [
  [/verified students?\b/i, "counts people as verified students; only the email was verified"],
  [/verified (a (university|school) email )?as a (current )?student/i, "says the relationship was verified"],
  [/[Uu]niversity email/, "verification copy says school email: community and technical colleges verify too"],
  [/university'?s catalog/i, "nothing is imported from a university's catalog"],
  [/from official university sources/i, "no university supplied the directory data"],
  // Positive claims only: "doesn't confirm that you are enrolled" is the honest version.
  [/(?<!(doesn['’]t|doesn&apos;t|does not|not) )(confirms?|proves?) (that )?(you|they|the member)('re| are) (enrolled|a student|an? alum)/i, "a school email doesn't confirm enrollment"],
  [/endorsed by (the|your) university\b(?! ?(isn|is not|does))/i, "no endorsement is implied"],
];

describe("D1 · truthful verification and source copy", () => {
  const sources = SOURCES.flatMap((dir) => files(path.join(ROOT, dir)));

  it("scans the app's user-facing source", () => {
    expect(sources.length).toBeGreaterThan(50);
  });

  for (const [pattern, why] of OVERCLAIMS) {
    it(`never says ${pattern} (${why})`, () => {
      const hits = sources.filter((file) => pattern.test(copy(readFileSync(file, "utf8")))).map((file) => path.relative(ROOT, file));
      expect(hits).toEqual([]);
    });
  }

  it("counts and labels say email-verified member, never verified student", () => {
    const read = (file: string) => readFileSync(path.join(ROOT, file), "utf8");
    expect(read("components/universities/university-card.tsx")).toMatch(/pluralize\(count, "email-verified member"\)/);
    expect(read("components/universities/university-detail.tsx")).toMatch(/pluralize\(verified, "email-verified member"\)/);
    expect(read("components/universities/university-directory.tsx")).toMatch(/"Most email-verified members"/);
  });

  it("the official-source label doesn't claim the data came from a university", () => {
    expect(DATA_SOURCE_LABELS.official).toBe("From a published official source");
    expect(DATA_SOURCE_LABELS.official).not.toMatch(/universit/i);
  });

  it("every explanation of verification says what it doesn't confirm", () => {
    const read = (file: string) => readFileSync(path.join(ROOT, file), "utf8");
    expect(read("app/(public)/privacy/page.tsx")).toMatch(/doesn&apos;t confirm that you are enrolled or graduated, or who you are/);
    expect(read("app/(public)/how-it-works/page.tsx")).toMatch(/not that you’re enrolled or graduated/);
    expect(read("components/marketing/badge-example.tsx")).toMatch(/whether they&apos;re enrolled today, or whether they graduated/);
    expect(read("components/shared/badges.tsx")).toMatch(/doesn’t confirm enrollment or graduation/);
    expect(read("components/settings/affiliations-settings.tsx")).toMatch(/doesn&apos;t confirm enrollment or graduation/);
    expect(read("components/universities/university-detail.tsx")).toMatch(/Email verification shows only that they control a mailbox at one of this school's email domains\. It doesn't confirm enrollment or graduation\./);
  });

  it("the privacy policy states what the code actually does, and what is still undecided", () => {
    const privacy = readFileSync(path.join(ROOT, "app/(public)/privacy/page.tsx"), "utf8");
    // Deletion keeps public posts (without the name) unless the member deletes them too.
    expect(privacy).toMatch(/stay up without your name, unless you choose to delete them/);
    // Backups outlive a deletion.
    expect(privacy).toMatch(/remain in our backups until those backups expire/);
    // The retention purge is off until enabled (RETENTION_PURGE_ENABLED): never claimed as running.
    expect(privacy).toMatch(/this automatic erasure isn&apos;t switched on yet/);
    // Logs, IP-keyed rate limits, cookies and providers are disclosed; providers not yet final.
    expect(privacy).toMatch(/doesn&apos;t include your IP address/);
    expect(privacy).toMatch(/hold your IP address for up to two days/);
    expect(privacy).toMatch(/No advertising or analytics cookies/);
    expect(privacy).toMatch(/To be confirmed before launch:/);
  });
});
