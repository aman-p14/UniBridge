import { BadgeCheck, Lightbulb, MessageCircle, MessagesSquare, ShieldCheck, UserPlus } from "lucide-react";
import type { ReactNode } from "react";

import { Logo } from "@/components/layout/logo";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { IllustrativeLabel } from "@/components/marketing/section";
import { siteConfig } from "@/lib/site";

const POINTS = [
  { icon: BadgeCheck, title: "Verified university emails" },
  { icon: MessagesSquare, title: "Answers from students who've been there" },
  { icon: ShieldCheck, title: "Private by default, messages only after you connect" },
];

/** What members actually see: a suggested student with a reason, then a conversation. Sample data, labelled. */
function ProductPreview() {
  return (
    <div aria-hidden="true">
      <div className="space-y-3">
        <div className="rounded-xl border bg-card p-4 shadow-sm">
          <div className="flex items-center gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-sky font-heading text-sm font-semibold text-primary-ink">
              AR
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold">Alex R. (sample)</p>
              <p className="truncate text-xs text-muted-foreground">Junior · Computer Science · Sample State</p>
            </div>
            <span className="inline-flex h-7 items-center gap-1 rounded-lg bg-primary px-2.5 text-xs font-medium text-primary-foreground">
              <UserPlus className="size-3.5" /> Connect
            </span>
          </div>
          <p className="mt-3 flex items-center gap-1 text-xs font-medium text-success">
            <BadgeCheck className="size-3.5" /> Verified sample.edu email
          </p>
          <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-sky/70 px-3 py-2 text-xs">
            <Lightbulb className="mt-px size-3.5 shrink-0 text-primary-ink" />
            <span>
              <span className="font-medium">Why you might connect:</span> same major, and you both listed AI.
            </span>
          </p>
        </div>
        <div className="ml-8 rounded-xl border bg-card p-4 shadow-sm">
          <p className="mb-2.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <MessageCircle className="size-3.5" /> Connected · conversation open
          </p>
          <div className="space-y-2 text-sm">
            <p className="max-w-[88%] rounded-xl rounded-bl-sm bg-muted px-3 py-2">Is the CS workload okay with a part-time job?</p>
            <p className="ml-auto max-w-[88%] rounded-xl rounded-br-sm bg-primary px-3 py-2 text-primary-foreground">
              Yes, if you start projects early. Happy to share my plan.
            </p>
          </div>
        </div>
      </div>
      <div className="mt-2.5 flex justify-end">
        <IllustrativeLabel />
      </div>
    </div>
  );
}

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.05fr]">
      <aside className="hidden flex-col gap-8 border-r bg-lavender px-10 py-8 lg:flex xl:px-12">
        <Logo />
        <div className="my-auto w-full max-w-md space-y-7 self-center">
          <div className="space-y-3">
            <p className="font-heading text-3xl leading-tight font-bold text-balance">{siteConfig.tagline}</p>
            <p className="text-pretty text-muted-foreground">
              Explore universities, meet students who&apos;ve been there, and ask what you really want to know.
            </p>
          </div>
          <ProductPreview />
          <ul className="grid grid-cols-3 gap-3">
            {POINTS.map(({ icon: Icon, title }) => (
              <li key={title} className="space-y-2 rounded-xl bg-card/70 p-3 text-xs leading-snug font-medium">
                <span className="flex size-7 items-center justify-center rounded-lg bg-lavender text-primary-ink">
                  <Icon className="size-4" aria-hidden="true" />
                </span>
                <span className="block">{title}</span>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-muted-foreground">Free for students during the pilot · Members must be 18 or older</p>
      </aside>
      <div className="flex flex-col">
        <div className="flex items-center justify-between p-4 sm:p-6">
          <Logo className="lg:invisible" />
          <ThemeToggle />
        </div>
        <main id="main" className="flex flex-1 items-center justify-center px-4 pb-12 sm:px-6">
          <div className="w-full max-w-md">{children}</div>
        </main>
      </div>
    </div>
  );
}
