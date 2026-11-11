import { ExternalLink, HandHeart } from "lucide-react";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import type { InterestRef, SkillRef } from "@/lib/api/types";
import {
  ACADEMIC_YEAR_LABELS,
  CONNECTION_GOAL_LABELS,
  COURSE_STATUS_LABELS,
  label,
  MENTORSHIP_LABELS,
} from "@/lib/labels";
import { cn } from "@/lib/utils";

/** Fields shared by the public profile and my own profile, in display form. */
export interface ProfileDisplay {
  bio?: string | null;
  academic_year?: string | null;
  is_international?: boolean | null;
  mentorship: string;
  available_to_help: boolean;
  availability_note?: string | null;
  connection_goals: string[];
  clubs: string[];
  career_goals?: string | null;
  projects: { name: string; description?: string | null; url?: string | null }[];
  interests: InterestRef[];
  skills: SkillRef[];
  /** `null` when the owner's course visibility doesn't include the viewer. */
  courses: { id: string; code: string; title: string; status: string }[] | null;
}

function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** The same surface as `Card` (ring, radius, shadow), with the profile's roomier padding. */
function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3 rounded-xl bg-card p-5 text-card-foreground shadow-xs ring-1 ring-foreground/8">
      <h2 className="font-heading text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Chips({ items }: { items: { id: string; name: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <li key={item.id}>
          <Badge variant="secondary">{item.name}</Badge>
        </li>
      ))}
    </ul>
  );
}

/**
 * Profile body: a main column (About, then `main`, e.g. Q&A contributions, then Projects and
 * Career goals) and a sidebar of short facts (Open to, Courses, Interests, Skills, Clubs).
 * Phones stack them in that order. User text is rendered as plain text only (never HTML).
 */
export function ProfileSections({
  profile,
  emptyHint,
  main,
  part = "all",
}: {
  profile: ProfileDisplay;
  emptyHint?: ReactNode;
  /** Extra content for the main column, after About. */
  main?: ReactNode;
  /**
   * `all`: both columns. Where the page already has its own sidebar (my profile), render
   * `main` in its main column and `sidebar` inside its own right-hand column.
   */
  part?: "all" | "main" | "sidebar";
}) {
  const facts = [
    profile.academic_year ? label(ACADEMIC_YEAR_LABELS, profile.academic_year) : null,
    profile.is_international ? "International student" : null,
    profile.mentorship !== "none" ? label(MENTORSHIP_LABELS, profile.mentorship) : null,
  ].filter(Boolean);
  const hasContent =
    profile.bio ||
    facts.length > 0 ||
    profile.available_to_help ||
    profile.connection_goals.length > 0 ||
    profile.interests.length > 0 ||
    profile.skills.length > 0 ||
    (profile.courses?.length ?? 0) > 0 ||
    profile.projects.length > 0 ||
    profile.clubs.length > 0 ||
    profile.career_goals;

  if (!hasContent) {
    if (part === "sidebar") return null;
    // What the member has contributed comes first; the note about missing details follows it.
    return (
      <div className="space-y-4">
        {main}
        {emptyHint ? <div className="rounded-xl border border-dashed bg-card/40 p-6 text-sm text-muted-foreground">{emptyHint}</div> : null}
      </div>
    );
  }

  const sidebar = [
    profile.connection_goals.length > 0 ? (
      <Section key="open-to" title="Open to">
        <ul className="flex flex-wrap gap-1.5">
          {profile.connection_goals.map((goal) => (
            <li key={goal}>
              <Badge variant="brand">{label(CONNECTION_GOAL_LABELS, goal)}</Badge>
            </li>
          ))}
        </ul>
      </Section>
    ) : null,
    profile.courses && profile.courses.length > 0 ? (
      <Section key="courses" title="Courses">
        <ul className="divide-y">
          {profile.courses.map((course) => (
            <li key={course.id} className="flex items-center justify-between gap-3 py-2 text-sm first:pt-0 last:pb-0">
              <span className="min-w-0">
                <span className="font-medium">{course.code}</span>{" "}
                <span className="text-muted-foreground">{course.title}</span>
              </span>
              <Badge variant="muted">{label(COURSE_STATUS_LABELS, course.status)}</Badge>
            </li>
          ))}
        </ul>
      </Section>
    ) : null,
    profile.interests.length > 0 ? (
      <Section key="interests" title="Interests">
        <Chips items={profile.interests} />
      </Section>
    ) : null,
    profile.skills.length > 0 ? (
      <Section key="skills" title="Skills">
        <Chips items={profile.skills} />
      </Section>
    ) : null,
    profile.clubs.length > 0 ? (
      <Section key="clubs" title="Clubs">
        <p className="text-sm">{profile.clubs.join(" · ")}</p>
      </Section>
    ) : null,
  ].filter(Boolean);

  const mainColumn = (
    <div className="min-w-0 space-y-4">
      {profile.bio || facts.length > 0 || profile.available_to_help ? (
        <Section title="About">
          {profile.bio ? <p className="text-sm whitespace-pre-line text-pretty">{profile.bio}</p> : null}
          {facts.length > 0 ? <p className="text-sm text-muted-foreground">{facts.join(" · ")}</p> : null}
          {profile.available_to_help ? (
            // Sky, not green: availability is the member's own setting, and green means something was verified.
            <p className="flex items-start gap-2 rounded-lg bg-sky/70 p-3 text-sm">
              <HandHeart className="mt-0.5 size-4 shrink-0 text-primary-ink" aria-hidden="true" />
              <span>
                Available to help{profile.availability_note ? `: ${profile.availability_note}` : ""}
              </span>
            </p>
          ) : null}
        </Section>
      ) : null}
      {main}
      {profile.projects.length > 0 ? (
        <Section title="Projects">
          <ul className="space-y-3">
            {profile.projects.map((project) => (
              <li key={project.name} className="text-sm">
                <p className="font-medium">{project.name}</p>
                {project.description ? <p className="text-muted-foreground">{project.description}</p> : null}
                {project.url ? (
                  <a
                    href={project.url}
                    target="_blank"
                    rel="nofollow noopener noreferrer ugc"
                    className="mt-1 inline-flex items-center gap-1 text-primary-ink hover:underline"
                  >
                    <ExternalLink className="size-3.5" aria-hidden="true" /> {hostname(project.url)}
                  </a>
                ) : null}
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
      {profile.career_goals ? (
        <Section title="Career goals">
          <p className="text-sm whitespace-pre-line text-pretty">{profile.career_goals}</p>
        </Section>
      ) : null}
    </div>
  );
  if (part === "main") return mainColumn;
  if (part === "sidebar") return sidebar.length > 0 ? <div className="space-y-4">{sidebar}</div> : null;
  return (
    <div className={cn("grid grid-cols-1 gap-4", sidebar.length > 0 && "lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start")}>
      {mainColumn}
      {sidebar.length > 0 ? (
        <aside aria-label="Profile details" className="min-w-0 space-y-4">
          {sidebar}
        </aside>
      ) : null}
    </div>
  );
}
