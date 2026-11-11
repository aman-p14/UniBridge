"use client";

import { BadgeCheck, EyeOff, MessageCircle, type LucideIcon } from "lucide-react";
import { usePathname } from "next/navigation";

import { BadgeExample } from "@/components/marketing/badge-example";
import { siteConfig } from "@/lib/site";

const PROMISES: { icon: LucideIcon; text: string }[] = [
  { icon: BadgeCheck, text: "Verifying a university email is optional. The badge shows only what was checked." },
  { icon: EyeOff, text: "Your profile stays out of student search until you turn it on." },
  { icon: MessageCircle, text: "Messages open only after you accept a request." },
];

/** The tagline and one sentence: enough on sign-in, password and confirmation pages, which are mid-task. */
export function AuthPanelIntro() {
  return (
    <div className="space-y-3">
      <p className="font-heading text-3xl leading-tight font-bold text-balance">{siteConfig.tagline}</p>
      <p className="text-pretty text-foreground/80">Talk to students who&apos;ve been where you&apos;re going.</p>
    </div>
  );
}

/**
 * The desktop side panel. Registration, where people decide whether to join, gets the real badge
 * (labelled as an example) and the three rules that matter before sharing anything; other auth pages
 * keep to the intro. No mock interface, and nothing here looks clickable.
 */
export function AuthPanel() {
  const pathname = usePathname();
  if (pathname !== "/register") return <AuthPanelIntro />;
  return (
    <div className="space-y-7">
      <div className="space-y-3">
        <p className="font-heading text-3xl leading-tight font-bold text-balance">{siteConfig.tagline}</p>
        <p className="text-pretty text-foreground/80">
          Ask students who&apos;ve been where you&apos;re going, and see exactly what was checked about them.
        </p>
      </div>
      <BadgeExample />
      <ul className="space-y-3 text-sm">
        {PROMISES.map(({ icon: Icon, text }) => (
          <li key={text} className="flex gap-3">
            <Icon className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
            <span className="text-pretty">{text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
