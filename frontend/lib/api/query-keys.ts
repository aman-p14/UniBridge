/**
 * TanStack Query key factory: every query key in the app comes from here so invalidation is
 * precise and consistent (`queryClient.invalidateQueries({ queryKey: qk.connections.all })`).
 */
export const qk = {
  me: ["me"] as const,
  sessions: ["auth", "sessions"] as const,
  profile: {
    me: ["profile", "me"] as const,
    myCourses: ["profile", "me", "courses"] as const,
    detail: (userId: string) => ["profile", userId] as const,
  },
  preferences: ["preferences"] as const,
  memberships: ["memberships"] as const,
  verificationAvailability: ["verification", "availability"] as const,
  verificationDelivery: (id: string) => ["verification", "delivery", id] as const,
  universities: {
    all: ["universities"] as const,
    list: (params: object) => ["universities", "list", params] as const,
    detail: (slug: string) => ["universities", "detail", slug] as const,
    courses: (id: string, params: object) => ["universities", id, "courses", params] as const,
    students: (id: string, params: object) => ["universities", id, "students", params] as const,
    experiences: (id: string, params: object) =>
      ["universities", id, "experiences", params] as const,
  },
  catalog: {
    majors: (q: string) => ["catalog", "majors", q] as const,
    interests: ["catalog", "interests"] as const,
    skills: (q: string) => ["catalog", "skills", q] as const,
    courses: (params: object) => ["catalog", "courses", params] as const,
    course: (id: string) => ["catalog", "course", id] as const,
    emailDomain: (email: string) => ["catalog", "email-domain", email] as const,
  },
  students: {
    all: ["students"] as const,
    search: (params: object) => ["students", "search", params] as const,
    recommendations: (params: object) => ["students", "recommendations", params] as const,
  },
  connections: {
    all: ["connections"] as const,
    list: (params: object) => ["connections", "list", params] as const,
    requests: (params: object) => ["connections", "requests", params] as const,
  },
  conversations: {
    all: ["conversations"] as const,
    list: (q: string) => ["conversations", "list", q] as const,
    unread: ["conversations", "unread"] as const,
    detail: (id: string) => ["conversations", "detail", id] as const,
    messages: (id: string) => ["conversations", "messages", id] as const,
  },
  notifications: {
    all: ["notifications"] as const,
    list: (unreadOnly: boolean) => ["notifications", "list", unreadOnly] as const,
    unread: ["notifications", "unread"] as const,
  },
  questions: {
    all: ["questions"] as const,
    list: (params: object) => ["questions", "list", params] as const,
    detail: (id: string) => ["questions", "detail", id] as const,
    answers: (id: string, offset: number) => ["questions", "answers", id, offset] as const,
    contributions: (userId: string) => ["questions", "contributions", userId] as const,
  },
  saved: {
    universities: ["saved", "universities"] as const,
    questions: ["saved", "questions"] as const,
    answers: ["saved", "answers"] as const,
    profiles: ["saved", "profiles"] as const,
  },
  blocks: ["blocks"] as const,
  // Staff service session (security plan, stage C).
  staff: {
    me: ["staff", "me"] as const,
  },
  admin: {
    all: ["admin"] as const,
    overview: ["admin", "overview"] as const,
    user: (id: string) => ["admin", "user", id] as const,
    metrics: (days: number) => ["admin", "metrics", days] as const,
    reports: (params: object) => ["admin", "reports", params] as const,
    report: (id: string) => ["admin", "report", id] as const,
    users: (params: object) => ["admin", "users", params] as const,
    universities: (params: object) => ["admin", "universities", params] as const,
    actions: (params: object) => ["admin", "actions", params] as const,
    catalog: ["admin", "catalog"] as const,
    audit: (params: object) => ["admin", "audit", params] as const,
    domains: (params: object) => ["admin", "domains", "list", params] as const,
    domain: (id: string) => ["admin", "domains", "detail", id] as const,
    domainImpact: (id: string, universityId: string | null) => ["admin", "domains", "impact", id, universityId] as const,
    domainRequests: (params: object) => ["admin", "domains", "requests", params] as const,
    verificationReviews: (params: object) => ["admin", "domains", "reviews", params] as const,
    institutionGroups: (params: object) => ["admin", "domains", "groups", params] as const,
    staffInstitutions: (q: string) => ["admin", "institutions", q] as const,
    verificationSwitch: ["admin", "verification-switch"] as const,
  },
} as const;
