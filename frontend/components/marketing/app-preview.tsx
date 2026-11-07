import { BadgeCheck, CircleDashed, Link2, MapPin, MessageCircle, Send } from "lucide-react";

import { IllustrativeLabel } from "@/components/marketing/section";
import { CampusIllustration } from "@/components/universities/campus-illustration";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

function SampleStudent({
  initials,
  name,
  detail,
  avatar,
  verified,
  interests,
}: {
  initials: string;
  name: string;
  detail: string;
  avatar: string;
  verified: boolean;
  interests: string[];
}) {
  return (
    <div className="min-w-0 rounded-xl border bg-card p-3.5 shadow-sm">
      <div className="flex items-center gap-2.5">
        <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-full font-heading text-sm font-semibold", avatar)}>
          {initials}
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">{name}</p>
          <p className="truncate text-xs text-muted-foreground">{detail}</p>
        </div>
      </div>
      <p className={cn("mt-2.5 flex items-center gap-1 text-xs font-medium", verified ? "text-success" : "text-muted-foreground")}>
        {verified ? <BadgeCheck className="size-3.5" /> : <CircleDashed className="size-3.5" />}
        {verified ? "Verified sample.edu email" : "Self-reported · Prospective"}
      </p>
      <div className="mt-2 flex flex-wrap gap-1">
        {interests.map((interest, index) => (
          <Badge key={interest} variant={index === 0 ? "brand" : "sky"}>
            {interest}
          </Badge>
        ))}
      </div>
    </div>
  );
}

/**
 * Hero illustration built from real UI primitives, populated with clearly fictional sample
 * data. It tells the product's story: a university → two students who share a major → a
 * conversation.
 */
export function AppPreview() {
  return (
    <div className="mx-auto w-full max-w-lg min-w-0 lg:max-w-none" aria-hidden="true">
      <div className="space-y-3 rounded-2xl bg-lavender p-4 sm:p-5">
        {/* University */}
        <div className="overflow-hidden rounded-xl border bg-card shadow-sm">
          <div className="relative h-16 bg-sky">
            <CampusIllustration variant="tower" className="absolute inset-0 h-full w-full" />
          </div>
          <div className="relative flex flex-wrap items-end justify-between gap-2 px-4 pt-7 pb-3.5">
            <span className="absolute -top-5 left-4 flex size-10 items-center justify-center rounded-lg border bg-card font-heading text-xs font-bold text-primary-ink shadow-xs">
              SSU
            </span>
            <div className="min-w-0">
              <p className="truncate font-heading font-semibold">Sample State University</p>
              <p className="flex items-center gap-1 text-xs text-muted-foreground">
                <MapPin className="size-3" /> Sample City, TX
              </p>
            </div>
            <div className="flex gap-1.5">
              <Badge variant="brand">24 majors</Badge>
              <Badge variant="sky">12 Q&A</Badge>
            </div>
          </div>
        </div>

        {/* Two students, connected by what they share */}
        <div className="grid items-center gap-2 sm:grid-cols-[1fr_auto_1fr]">
          <SampleStudent initials="AR" name="Alex R. (sample)" detail="Junior · Computer Science" avatar="bg-sky text-primary-ink" verified interests={["AI", "Robotics"]} />
          <div className="flex items-center justify-center gap-1.5 py-1 sm:flex-col">
            <span className="h-px w-6 border-t border-dashed border-primary/50 sm:h-5 sm:w-0 sm:border-t-0 sm:border-l" />
            <span className="inline-flex items-center gap-1 rounded-full bg-card px-2 py-1 text-[0.7rem] font-semibold text-primary-ink shadow-xs">
              <Link2 className="size-3" /> Both study CS
            </span>
            <span className="h-px w-6 border-t border-dashed border-primary/50 sm:h-5 sm:w-0 sm:border-t-0 sm:border-l" />
          </div>
          <SampleStudent initials="MP" name="Maya P. (sample)" detail="Prospective · Computer Science" avatar="bg-coral-soft text-coral-ink" verified={false} interests={["Transfer path", "AI"]} />
        </div>

        {/* Their conversation */}
        <div className="rounded-xl border bg-card p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between gap-2">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <MessageCircle className="size-3.5" /> Maya and Alex · connected
            </p>
            <Badge variant="success">Request accepted</Badge>
          </div>
          <div className="space-y-2 text-sm">
            <p className="max-w-[85%] rounded-xl rounded-bl-sm bg-muted px-3 py-2">
              Hi Alex! How heavy is data structures if you work part-time?
            </p>
            <p className="ml-auto max-w-[85%] rounded-xl rounded-br-sm bg-primary px-3 py-2 text-primary-foreground">
              Doable! Start the projects early. Happy to share my notes.
            </p>
          </div>
          <div className="mt-3 flex items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs text-muted-foreground">
            <span className="flex-1">Write a message…</span>
            <Send className="size-3.5 text-primary-ink" />
          </div>
        </div>
      </div>
      <div className="mt-3 flex justify-center lg:justify-end">
        <IllustrativeLabel />
      </div>
    </div>
  );
}
