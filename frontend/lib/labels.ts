/**
 * Human-readable labels for every enum the API returns. One place, so wording stays consistent.
 * Keys mirror backend/app/core/enums.py.
 */

export const RELATIONSHIP_LABELS: Record<string, string> = {
  prospective: "Prospective",
  applied: "Applied",
  admitted: "Admitted",
  enrolled: "Current student",
  alumni: "Alumni",
};

export const RELATIONSHIP_DESCRIPTIONS: Record<string, string> = {
  prospective: "Exploring this university",
  applied: "Applied and waiting to hear back",
  admitted: "Admitted and deciding",
  enrolled: "Currently studying here",
  alumni: "Graduated from here",
};

export const ACADEMIC_YEAR_LABELS: Record<string, string> = {
  freshman: "First year",
  sophomore: "Second year",
  junior: "Third year",
  senior: "Fourth year",
  graduate: "Graduate student",
  doctoral: "Doctoral student",
  other: "Other",
};

export const MENTORSHIP_LABELS: Record<string, string> = {
  none: "Not right now",
  seeking: "Looking for a mentor",
  offering: "Happy to mentor",
  both: "Mentoring and looking for a mentor",
};

export const CONNECTION_GOAL_LABELS: Record<string, string> = {
  meet_classmates: "Meet future classmates",
  study_partners: "Find study partners",
  project_teammates: "Find project teammates",
  advise_prospective: "Give advice to prospective students",
  receive_mentorship: "Receive mentorship",
  offer_mentorship: "Offer mentorship",
  discover_communities: "Discover student communities",
};

export const ONBOARDING_GOAL_LABELS: Record<string, string> = {
  exploring: "Exploring universities",
  preparing_to_enroll: "Preparing to enroll",
  attending: "Already attending university",
  alumni_mentoring: "Alumni / interested in mentoring",
};

/** The reason as a phrase after "Reason:", so it reads as information rather than a button label. */
export const CONNECTION_REASON_PHRASES: Record<string, string> = {
  ask_question: "to ask a question",
  future_classmate: "future classmate",
  study_partner: "study partner",
  project_teammate: "project teammate",
  mentorship: "mentorship",
  networking: "networking",
  other: "other",
};

export const CONNECTION_REASON_LABELS: Record<string, string> = {
  ask_question: "Ask a question",
  future_classmate: "Future classmate",
  study_partner: "Study partner",
  project_teammate: "Project teammate",
  mentorship: "Mentorship",
  networking: "Networking",
  other: "Other",
};

/** Question categories, in the API's order (used for selects and filters). */
export const QUESTION_CATEGORY_LABELS: Record<string, string> = {
  admissions: "Admissions",
  academics: "Academics",
  transfer: "Transfers",
  courses: "Courses",
  professors: "Professors",
  curriculum: "Curriculum",
  internships: "Internships",
  research: "Research",
  housing: "Housing",
  campus_life: "Campus life",
  financial_aid: "Costs & financial aid",
  clubs: "Clubs & organizations",
  careers: "Careers",
  international: "International students",
  general: "General",
};

export const QUESTION_SORT_LABELS: Record<string, string> = {
  newest: "Newest",
  activity: "Recent activity",
  helpful: "Most helpful",
  answers: "Most answered",
  relevant: "Best match",
};

export const REPORT_REASON_LABELS: Record<string, string> = {
  spam: "Spam or scam",
  harassment: "Harassment or bullying",
  hate: "Hate or abusive conduct",
  inappropriate: "Inappropriate content",
  impersonation: "Impersonation or fake identity",
  misinformation: "Misleading information",
  privacy_violation: "Sharing private information",
  safety_concern: "Threats or safety concern",
  other: "Something else",
};

export const REPORT_STATUS_LABELS: Record<string, string> = {
  open: "Open",
  in_review: "In review",
  resolved: "Resolved: action taken",
  resolved_no_action: "Resolved: no action",
  dismissed: "Dismissed",
};

export const MODERATION_ACTION_LABELS: Record<string, string> = {
  warn_user: "Warning",
  restrict_user: "Restriction",
  suspend_user: "Suspension",
  disable_user: "Account disabled",
  reinstate_user: "Reinstated",
  resolve_report: "Report resolved",
  dismiss_report: "Report dismissed",
  change_role: "Role changed",
  hide_content: "Content hidden",
  remove_content: "Content removed",
  restore_content: "Content restored",
  revoke_verification: "Verification revoked",
  approve_catalog_item: "Catalog item approved",
  reject_catalog_item: "Catalog item rejected",
};

export const USER_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  restricted: "Restricted",
  suspended: "Suspended",
};

export const ROLE_LABELS: Record<string, string> = {
  user: "Member",
  moderator: "Moderator",
  admin: "Administrator",
};

export const VISIBILITY_LABELS: Record<string, { label: string; description: string }> = {
  members: {
    label: "All UniBridge members",
    description: "Any member with a verified email can view your profile.",
  },
  university: {
    label: "My university community",
    description: "Only members verified at one of your universities.",
  },
  connections: {
    label: "Only my connections",
    description: "Only people you've connected with.",
  },
};

/** The same choices for courses. Connections always see your courses (backend `courses_visible_clause`). */
export const COURSE_VISIBILITY_LABELS: Record<string, { label: string; description: string }> = {
  members: {
    label: "All UniBridge members",
    description: "Anyone who can view your profile can see your courses.",
  },
  university: {
    label: "My university community",
    description: "Members verified at one of your universities, and your connections.",
  },
  connections: {
    label: "Only my connections",
    description: "Only people you've connected with.",
  },
};

export const DATA_SOURCE_LABELS: Record<string, string> = {
  demo_seed: "Demo data, not yet verified against official sources",
  official: "From a published official source",
  admin: "Added by the UniBridge team",
  user_submitted: "Suggested by a member, pending review",
};

export const CANNOT_REQUEST_LABELS: Record<string, string> = {
  self: "This is you",
  unavailable: "This member isn't available right now",
  already_connected: "You're already connected",
  request_pending: "Request sent",
  reverse_request_pending: "They already sent you a request",
  not_accepting_requests: "Not accepting requests right now",
  cooldown: "You can send another request later",
  too_many_pending: "You have too many pending requests",
  try_later: "Try again tomorrow",
  verify_email: "Verify your email to connect",
  restricted: "Your account can't send requests right now",
};

export const COURSE_STATUS_LABELS: Record<string, string> = {
  completed: "Completed",
  current: "Taking now",
  planned: "Planning to take",
};

export const VERIFICATION_STATUS_LABELS: Record<string, string> = {
  unverified: "Not verified",
  verified: "Verified",
  expired: "Verification expired",
};

/** Why a conversation is read-only (`cannot_send_reason`). "unavailable" deliberately
 * covers blocks, suspensions, moderation and deleted accounts alike. */
export const CANNOT_SEND_LABELS: Record<string, string> = {
  not_connected: "You're no longer connected, so you can't send new messages. Earlier messages stay here.",
  unavailable: "This conversation is unavailable. You can still read and report earlier messages.",
  restricted: "Your account is restricted right now, so you can't send messages.",
};

export function label(map: Record<string, string>, key: string | null | undefined): string {
  if (!key) return "";
  return map[key] ?? key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

// --- Staff email-domain review (D4b). Mailbox control only: never "verified student". ----------

export const DOMAIN_STATUS_LABELS: Record<string, string> = {
  discovered: "Discovered",
  pending_review: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  retired: "Retired",
  revoked: "Revoked",
};

export const DOMAIN_SOURCE_LABELS: Record<string, string> = {
  ipeds_website: "IPEDS website",
  staff: "Staff",
  member_request: "Member request",
  legacy: "Legacy (pre-review)",
  demo_seed: "Demo fixture",
};

export const EVIDENCE_KIND_LABELS: Record<string, string> = {
  student_it_documentation: "Student IT documentation",
  institutional_confirmation: "Institutional confirmation",
  edu_registration: ".edu registration",
  dns_mx: "DNS mail records",
  website_match: "Website match",
  other: "Other",
};

export const EVIDENCE_KIND_HELP: Record<string, string> = {
  student_it_documentation: "The institution's own page about student email. Qualifies for approval.",
  institutional_confirmation: "Written confirmation from an authorized institutional representative. Qualifies for approval.",
  edu_registration: "The .edu registry record. Supporting only: never enough on its own.",
  dns_mx: "The domain's mail (MX) records. Supporting only.",
  website_match: "The domain matches the institution's website. Supporting only.",
  other: "Anything else useful for the review. Supporting only.",
};

export const LINK_STATUS_LABELS: Record<string, string> = {
  proposed: "Proposed",
  approved: "Approved",
  removed: "Removed",
  revoked: "Revoked",
};

export const LINK_SCOPE_LABELS: Record<string, string> = {
  institution: "This institution only",
  shared: "Shared by a district or system",
};

export const DOMAIN_EVENT_LABELS: Record<string, string> = {
  discovered: "Discovered",
  rediscovered: "Rediscovered by an import",
  review_started: "Review started",
  approved: "Approved",
  rejected: "Rejected",
  reopened: "Reopened for review",
  retired: "Retired",
  revoked: "Revoked",
  association_proposed: "Link proposed",
  association_approved: "Link approved",
  association_removed: "Link removed",
  association_revoked: "Link revoked",
  evidence_added: "Evidence added",
  subdomains_changed: "Subdomain policy changed",
  verifications_suspended: "Verifications suspended",
  verifications_restored: "Verifications restored",
  verification_restored: "Verification restored",
  verification_cleared: "Verification cleared",
  reconsidered: "Reconsidered",
};

export const REQUEST_DECISION_LABELS: Record<string, string> = {
  not_institutional: "Not an institutional email domain",
  consumer_provider: "A consumer email provider",
  insufficient_evidence: "Not enough evidence",
  already_known: "Already known",
};

export const GROUP_KIND_LABELS: Record<string, string> = {
  organization: "Organization (as IPEDS reports it)",
  system: "University system",
  district: "Community-college district",
};

export const VERIFICATION_RECORD_STATE_LABELS: Record<string, string> = {
  trusted: "Trusted",
  pending_domain_review: "Pending review",
  suspended: "Suspended",
  cleared: "Cleared",
  superseded: "Superseded",
};

export const VERIFICATION_STATE_REASON_LABELS: Record<string, string> = {
  legacy_unreviewed: "Verified before domain review existed",
  domain_revoked: "Its domain was revoked",
  association_revoked: "Its institution link was revoked",
  needs_fresh_verification: "Needs a fresh verification",
  staff_restored: "Restored by staff",
  staff_cleared: "Cleared by staff",
};
