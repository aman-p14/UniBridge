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

// Every topic is the same neutral label; the icon and text tell topics apart. Colors per group carried
// no meaning (coral on Housing read like a warning), and a tinted pill next to real links looks clickable.
const TOPICS: Record<string, LucideIcon> = {
  academics: GraduationCap,
  courses: BookOpen,
  professors: Presentation,
  curriculum: ListChecks,
  research: FlaskConical,
  admissions: ClipboardCheck,
  transfer: ArrowRightLeft,
  financial_aid: Wallet,
  international: Globe,
  internships: BriefcaseBusiness,
  careers: Rocket,
  housing: House,
  campus_life: Trees,
  clubs: UsersRound,
};

/** A question's topic, with its icon. The text is the plain category label. */
export function CategoryBadge({ category, className }: { category: string; className?: string }) {
  const Icon = TOPICS[category] ?? MessageCircle;
  return (
    <Badge variant="muted" className={cn("h-6 px-2.5", className)}>
      <Icon aria-hidden="true" />
      {label(QUESTION_CATEGORY_LABELS, category)}
    </Badge>
  );
}
