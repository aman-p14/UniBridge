import {
  ArrowRightLeft,
  BookOpen,
  BriefcaseBusiness,
  ClipboardCheck,
  FlaskConical,
  Globe,
  GraduationCap,
  House,
  ListChecks,
  MessageCircle,
  Presentation,
  Rocket,
  Trees,
  UsersRound,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { label, QUESTION_CATEGORY_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

type Tone = "brand" | "sky" | "coral" | "muted";

// Topics are grouped by tone so a list is easy to scan: studies in lavender, getting in and paying
// in sky, life outside class in coral.
const TOPICS: Record<string, { icon: LucideIcon; tone: Tone }> = {
  academics: { icon: GraduationCap, tone: "brand" },
  courses: { icon: BookOpen, tone: "brand" },
  professors: { icon: Presentation, tone: "brand" },
  curriculum: { icon: ListChecks, tone: "brand" },
  research: { icon: FlaskConical, tone: "brand" },
  admissions: { icon: ClipboardCheck, tone: "sky" },
  transfer: { icon: ArrowRightLeft, tone: "sky" },
  financial_aid: { icon: Wallet, tone: "sky" },
  international: { icon: Globe, tone: "sky" },
  internships: { icon: BriefcaseBusiness, tone: "sky" },
  careers: { icon: Rocket, tone: "sky" },
  housing: { icon: House, tone: "coral" },
  campus_life: { icon: Trees, tone: "coral" },
  clubs: { icon: UsersRound, tone: "coral" },
};

const FALLBACK = { icon: MessageCircle, tone: "muted" as Tone };

export function categoryTopic(category: string | null | undefined) {
  return (category && TOPICS[category]) || FALLBACK;
}

/** A question's topic, with an icon and a tone per group. The text is the plain category label. */
export function CategoryBadge({ category, className }: { category: string; className?: string }) {
  const { icon: Icon, tone } = categoryTopic(category);
  return (
    <Badge variant={tone} className={cn("h-6 px-2.5", className)}>
      <Icon aria-hidden="true" />
      {label(QUESTION_CATEGORY_LABELS, category)}
    </Badge>
  );
}
