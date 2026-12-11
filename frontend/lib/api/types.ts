/**
 * Friendly aliases for API schemas generated from FastAPI's OpenAPI (`lib/api/schema.d.ts`).
 * Never hand-write response types: add an alias here (append-only, shared file).
 *
 * `Future<"Name">` resolves to the real schema once the backend exposes it, and to `any`
 * until then, so pages can be written ahead of the endpoint without breaking type-checks.
 */
import type { components } from "./schema";

type Schemas = components["schemas"];
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Future<Name extends string> = Schemas extends Record<Name, infer T> ? T : any;

// Auth & account
export type Me = Schemas["Me"];
export type SessionOut = Schemas["SessionOut"];
export type UserRole = Schemas["UserRole"];

// Universities & catalog
export type UniversityCard = Schemas["UniversityCard"];
export type UniversityDetail = Schemas["UniversityDetail"];
export type UniversityRef = Schemas["UniversityRef"];
export type UniversityCounts = Schemas["UniversityCounts"];
export type CourseOut = Schemas["CourseOut"];
export type CourseCard = Schemas["CourseCard"];
export type CourseDetail = Schemas["CourseDetail"];
export type MajorRef = Schemas["MajorRef"];
export type UniversityPrograms = Schemas["UniversityProgramsOut"];
export type UniversityProgram = Schemas["ProgramOut"];
export type SkillRef = Schemas["SkillRef"];
export type InterestRef = Schemas["InterestRef"];
export type InterestGroup = Schemas["InterestGroup"];
export type DataSource = Schemas["DataSource"];

// Memberships & verification
export type MembershipOut = Schemas["MembershipOut"];
export type MembershipCreate = Schemas["MembershipCreate"];
export type MembershipUpdate = Schemas["MembershipUpdate"];
export type MembershipRelationship = Schemas["MembershipRelationship"];
export type VerificationStarted = Schemas["VerificationStarted"];
export type VerificationDelivery = Schemas["VerificationDelivery"];
export type VerificationDeliveryStatus = VerificationDelivery["status"];
export type VerificationStatus = Schemas["VerificationStatus"];

// Profiles, preferences & onboarding
export type OwnProfile = Schemas["OwnProfile"];
export type PublicProfile = Schemas["PublicProfile"];
export type ProfileUpdate = Schemas["ProfileUpdate"];
export type PreferencesOut = Schemas["PreferencesOut"];
export type PreferencesUpdate = Schemas["PreferencesUpdate"];
export type ProfileVisibility = Schemas["ProfileVisibility"];
export type CourseRef = Schemas["CourseRef"];
export type CourseStatus = Schemas["CourseStatus"];
export type UserCourseRef = Schemas["UserCourseRef"];
export type MyCourse = Schemas["MyCourse"];
export type AcademicYear = Schemas["AcademicYear"];
export type MentorshipPreference = Schemas["MentorshipPreference"];
export type ConnectionGoal = Schemas["ConnectionGoal"];
export type OnboardingGoal = Schemas["OnboardingGoal"];
export type OnboardingComplete = Schemas["OnboardingComplete"];
export type OnboardingMembership = Schemas["OnboardingMembership"];

// Discovery
export type StudentCard = Schemas["StudentCard"];
export type Recommendations = Schemas["Recommendations"];
export type MatchReason = Schemas["MatchReason"];

// Connections
export type ConnectionRequestOut = Schemas["ConnectionRequestOut"];
export type ConnectionRequestCreate = Schemas["ConnectionRequestCreate"];
export type ConnectionOut = Schemas["ConnectionOut"];
export type ConnectionState = Schemas["ConnectionState"];
export type ConnectionStatus = Schemas["ConnectionStatus"];
export type ConnectionReason = Schemas["ConnectionReason"];
export type ConnectionRequestStatus = Schemas["ConnectionRequestStatus"];
export type CannotRequestReason = Schemas["CannotRequestReason"];
export type RequestAction = Schemas["RequestAction"];

// Messaging
export type ConversationSummary = Schemas["ConversationSummary"];
export type ConversationDetail = Schemas["ConversationDetail"];
export type ConversationContext = Schemas["ConversationContext"];
export type MessageOut = Schemas["MessageOut"];
export type CannotSendReason = Schemas["CannotSendReason"];
export type UnreadMessages = Schemas["UnreadMessages"];
export type ReadState = Schemas["ReadState"];
export type MessageEvidence = Schemas["MessageEvidence"];

// Questions & answers
export type QuestionCard = Schemas["QuestionCard"];
export type QuestionDetail = Schemas["QuestionDetail"];
export type AnswerOut = Schemas["AnswerOut"];
export type QuestionCategory = Schemas["QuestionCategory"];
export type QuestionSort = Schemas["QuestionSort"];
export type Contributions = Schemas["Contributions"];
export type AnswerSnippet = Schemas["AnswerSnippet"];
export type VoteState = Schemas["VoteState"];
export type AcceptState = Schemas["AcceptState"];
export type ReportedContent = Schemas["ReportedContent"];
export type ContentActionType = Schemas["ContentActionType"];
export type ContentStatus = Schemas["ContentStatus"];

// Safety & moderation
export type BlockOut = Schemas["BlockOut"];
export type ReportCreate = Schemas["ReportCreate"];
export type ReportReason = Schemas["ReportReason"];
export type ReportStatus = Schemas["ReportStatus"];
export type ReportCard = Schemas["ReportCard"];
export type ReportDetail = Schemas["ReportDetail"];
export type ReportNoteOut = Schemas["ReportNoteOut"];
export type ReportDecisionType = Schemas["ReportDecisionType"];
export type UserActionType = Schemas["UserActionType"];
export type ModerationActionOut = Schemas["ModerationActionOut"];
export type ModerationOverview = Schemas["ModerationOverview"];
export type StaffUserRef = Schemas["StaffUserRef"];
export type StaffUserDetail = Schemas["StaffUserDetail"];
export type StaffActor = Schemas["StaffActor"];
export type AuditLogOut = Schemas["AuditLogOut"];
export type UserStatus = Schemas["UserStatus"];

// Staff email-domain review (D4a/D4b)
export type EmailDomainSummary = Schemas["EmailDomainSummary"];
export type EmailDomainDetail = Schemas["EmailDomainDetail"];
export type EmailDomainStatus = Schemas["EmailDomainStatus"];
export type EmailDomainSource = Schemas["EmailDomainSource"];
export type DomainLinkOut = Schemas["DomainLinkOut"];
export type EvidenceOut = Schemas["EvidenceOut"];
export type DomainEventOut = Schemas["DomainEventOut"];
export type DomainEvidenceKind = Schemas["DomainEvidenceKind"];
export type DomainAssociationScope = Schemas["DomainAssociationScope"];
export type ImpactOut = Schemas["ImpactOut"];
export type DomainRequestGroupOut = Schemas["DomainRequestGroupOut"];
export type DomainRequestDecision = Schemas["DomainRequestDecision"];
export type VerificationReviewOut = Schemas["VerificationReviewOut"];
export type VerificationRecordState = Schemas["VerificationRecordState"];
export type InstitutionGroupOut = Schemas["InstitutionGroupOut"];
export type InstitutionGroupKind = Schemas["InstitutionGroupKind"];
export type StaffInstitutionOut = Schemas["StaffInstitutionOut"];
export type ImportRunOut = Schemas["ImportRunOut"];
export type ImportRunDetail = Schemas["ImportRunDetail"];
export type PublicationPreview = Schemas["PublicationPreview"];
export type DirectoryInstitutionOut = Schemas["DirectoryInstitutionOut"];
export type PublicationStatus = Schemas["PublicationStatus"];
export type ImportJobOut = Schemas["ImportJobOut"];
export type ReviewOut = Schemas["ReviewOut"];
export type SampleDecisionOut = Schemas["SampleDecisionOut"];
export type ProgramRunDetail = Schemas["ProgramRunDetail"];
export type PendingCourseOut = Schemas["PendingCourseOut"];
export type ProgramSampleOut = Schemas["ProgramSampleOut"];
export type ProgramReviewOut = Schemas["ProgramReviewOut"];
export type ProgramPreviewOut = Schemas["ProgramPreviewOut"];

// Shapes provided by endpoints still being built (resolve automatically when they land)
export type UserSummary = Future<"UserSummary">;
export type AffiliationBadge = Future<"AffiliationBadge">;
export type PublicAuthor = Future<"PublicAuthor">;
export type NotificationOut = Future<"NotificationOut">;

// D4c: member verification experience.
export type VerificationDetail = Schemas["VerificationDetail"];
export type VerificationSwitchOut = Schemas["VerificationSwitchOut"];
