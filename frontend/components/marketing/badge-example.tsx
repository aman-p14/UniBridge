import { ExampleLabel } from "@/components/marketing/section";
import { VerificationBadge, type AffiliationLike } from "@/components/shared/badges";
import { cn } from "@/lib/utils";

/** A sample affiliation for explaining the badge. `sample.edu` is not a real university's domain. */
export const SAMPLE_VERIFIED: AffiliationLike = {
  university_name: "Sample University",
  relationship: "enrolled",
  verified: true,
  verification_current: true,
  verified_domain: "sample.edu",
  verified_at: "2026-03-16T12:00:00Z",
};

export const SAMPLE_SELF_REPORTED: AffiliationLike = {
  university_name: "Sample University",
  relationship: "enrolled",
  verified: false,
};

/**
 * The real verification badge, given sample data and labelled as an example, with what it does and
 * doesn't establish. It renders the same component members see, so the example can't drift from it.
 * Claims here match the backend: a code or link sent to an accepted school email domain, valid
 * for a year (`membership_verification_valid_days`), alumni keeping a past verification.
 */
export function BadgeExample({ className }: { className?: string }) {
  return (
    <div className={cn("rounded-xl border bg-card p-5 shadow-xs sm:p-6", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-heading text-lg font-semibold">What a badge says</h3>
        <ExampleLabel />
      </div>
      {/* Static badges: the notes below say what their tooltips would, so they needn't be tab stops. */}
      <div className="mt-4">
        <VerificationBadge affiliation={SAMPLE_VERIFIED} inert />
      </div>
      <dl className="mt-4 space-y-3 text-sm">
        <div>
          <dt className="font-medium">sample.edu</dt>
          <dd className="mt-0.5 text-pretty text-muted-foreground">
            They confirmed a code or link sent to an address at this university&apos;s email domain. UniBridge keeps the
            domain, never the address itself.
          </dd>
        </div>
        <div>
          <dt className="font-medium">Mar 2026</dt>
          <dd className="mt-0.5 text-pretty text-muted-foreground">
            When they confirmed it. Verification lasts a year and can be renewed. For alumni, a past verification still
            counts, and the badge keeps its date.
          </dd>
        </div>
        <div>
          <dt className="font-medium">Not checked</dt>
          <dd className="mt-0.5 text-pretty text-muted-foreground">
            Who they are, whether they&apos;re enrolled today, or whether they graduated. It isn&apos;t an endorsement
            either: UniBridge isn&apos;t affiliated with or endorsed by any university.
          </dd>
        </div>
      </dl>
      <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2 border-t pt-4">
        <VerificationBadge affiliation={SAMPLE_SELF_REPORTED} inert />
        <p className="text-sm text-muted-foreground">Nothing was checked, and the badge says so.</p>
      </div>
    </div>
  );
}
