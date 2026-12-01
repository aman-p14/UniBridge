"""Every enumerated value in the system, defined once.

Models store these as VARCHAR + CHECK constraints (see ``app.db.types.enum_column``) and
Pydantic schemas reuse the same classes, so API contracts and the database never drift.
"""

from enum import StrEnum


class UserRole(StrEnum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


class UserStatus(StrEnum):
    ACTIVE = "active"
    RESTRICTED = "restricted"  # can browse, cannot post/request/message
    SUSPENDED = "suspended"  # cannot sign in


class OnboardingGoal(StrEnum):
    EXPLORING = "exploring"
    PREPARING_TO_ENROLL = "preparing_to_enroll"
    ATTENDING = "attending"
    ALUMNI_MENTORING = "alumni_mentoring"


class AuthTokenPurpose(StrEnum):
    EMAIL_VERIFICATION = "email_verification"
    PASSWORD_RESET = "password_reset"  # noqa: S105 - enum label, not a secret
    EMAIL_CHANGE = "email_change"


class ProfileVisibility(StrEnum):
    MEMBERS = "members"  # any signed-in member
    UNIVERSITY = "university"  # members who share a university with me
    CONNECTIONS = "connections"  # only my connections


class DataSource(StrEnum):
    DEMO_SEED = "demo_seed"
    OFFICIAL = "official"
    ADMIN = "admin"
    USER_SUBMITTED = "user_submitted"


class MembershipRelationship(StrEnum):
    PROSPECTIVE = "prospective"
    APPLIED = "applied"
    ADMITTED = "admitted"
    ENROLLED = "enrolled"
    ALUMNI = "alumni"


PRE_ENROLLMENT_RELATIONSHIPS = frozenset(
    {
        MembershipRelationship.PROSPECTIVE,
        MembershipRelationship.APPLIED,
        MembershipRelationship.ADMITTED,
    }
)
EXPERIENCED_RELATIONSHIPS = frozenset(
    {MembershipRelationship.ENROLLED, MembershipRelationship.ALUMNI}
)


class VerificationMethod(StrEnum):
    INSTITUTIONAL_EMAIL = "institutional_email"


class VerificationStatus(StrEnum):
    """Derived (never stored): computed from membership verification timestamps."""

    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    EXPIRED = "expired"


class AcademicYear(StrEnum):
    FRESHMAN = "freshman"
    SOPHOMORE = "sophomore"
    JUNIOR = "junior"
    SENIOR = "senior"
    GRADUATE = "graduate"
    DOCTORAL = "doctoral"
    OTHER = "other"


class MentorshipPreference(StrEnum):
    NONE = "none"
    SEEKING = "seeking"
    OFFERING = "offering"
    BOTH = "both"


class ConnectionGoal(StrEnum):
    MEET_CLASSMATES = "meet_classmates"
    STUDY_PARTNERS = "study_partners"
    PROJECT_TEAMMATES = "project_teammates"
    ADVISE_PROSPECTIVE = "advise_prospective"
    RECEIVE_MENTORSHIP = "receive_mentorship"
    OFFER_MENTORSHIP = "offer_mentorship"
    DISCOVER_COMMUNITIES = "discover_communities"


class CourseStatus(StrEnum):
    COMPLETED = "completed"
    CURRENT = "current"
    PLANNED = "planned"  # e.g. a prospective student's courses of interest at a target school


class QuestionCategory(StrEnum):
    ADMISSIONS = "admissions"
    ACADEMICS = "academics"  # programs and majors (added in migration 0005)
    TRANSFER = "transfer"
    COURSES = "courses"
    PROFESSORS = "professors"
    CURRICULUM = "curriculum"
    INTERNSHIPS = "internships"
    RESEARCH = "research"
    HOUSING = "housing"
    CAMPUS_LIFE = "campus_life"
    FINANCIAL_AID = "financial_aid"
    CLUBS = "clubs"
    CAREERS = "careers"
    INTERNATIONAL = "international"  # international student experiences (migration 0005)
    GENERAL = "general"


class ContentStatus(StrEnum):
    VISIBLE = "visible"
    HIDDEN = "hidden"  # auto-hidden pending review, or hidden by a moderator (restorable)
    REMOVED = "removed"  # removed by a moderator


class ConnectionRequestStatus(StrEnum):
    """pending -> accepted | declined (recipient) | canceled (sender);
    accepted -> removed (either member removed the connection later)."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CANCELED = "canceled"
    REMOVED = "removed"


class ConnectionReason(StrEnum):
    ASK_QUESTION = "ask_question"
    FUTURE_CLASSMATE = "future_classmate"
    STUDY_PARTNER = "study_partner"
    PROJECT_TEAMMATE = "project_teammate"
    MENTORSHIP = "mentorship"
    NETWORKING = "networking"
    OTHER = "other"


class ConversationKind(StrEnum):
    DIRECT = "direct"


class NotificationType(StrEnum):
    CONNECTION_REQUEST_RECEIVED = "connection_request_received"
    CONNECTION_REQUEST_ACCEPTED = "connection_request_accepted"
    NEW_MESSAGE = "new_message"
    QUESTION_ANSWERED = "question_answered"
    ANSWER_MARKED_HELPFUL = "answer_marked_helpful"
    VERIFICATION_COMPLETED = "verification_completed"
    SECURITY_ALERT = "security_alert"
    MODERATION_NOTICE = "moderation_notice"
    REPORT_RECEIVED = "report_received"  # to the reporter; never names the reported member
    # D4c (D4-11, D4c-5): school email verification outcomes, to the member concerned only.
    DOMAIN_REQUEST_DECIDED = "domain_request_decided"
    VERIFICATION_SUSPENDED = "verification_suspended"
    VERIFICATION_RESTORED = "verification_restored"
    VERIFICATION_CLEARED = "verification_cleared"
    VERIFICATION_EXPIRED = "verification_expired"  # D4d-7: normal validity ended (once)


class ReportTargetType(StrEnum):
    USER = "user"
    QUESTION = "question"
    ANSWER = "answer"
    # Message reports target the conversation; the selected messages are snapshotted.
    CONVERSATION = "conversation"


class ReportReason(StrEnum):
    SPAM = "spam"  # spam or scams
    HARASSMENT = "harassment"  # harassment or bullying
    HATE = "hate"  # hate or abusive conduct
    INAPPROPRIATE = "inappropriate"  # inappropriate content
    IMPERSONATION = "impersonation"
    MISINFORMATION = "misinformation"
    PRIVACY_VIOLATION = "privacy_violation"
    SAFETY_CONCERN = "safety_concern"  # threats or safety concerns
    OTHER = "other"


class ReportStatus(StrEnum):
    """open -> in_review (a moderator is looking) -> resolved | resolved_no_action | dismissed;
    in_review -> open releases it. The three outcomes are final."""

    OPEN = "open"
    IN_REVIEW = "in_review"
    RESOLVED = "resolved"  # resolved, action taken
    RESOLVED_NO_ACTION = "resolved_no_action"  # a fair report, but nothing needed doing
    DISMISSED = "dismissed"  # unfounded (counts against the reporter's trust, D31)


ACTIVE_REPORT_STATUSES = frozenset({ReportStatus.OPEN, ReportStatus.IN_REVIEW})


class ModerationActionType(StrEnum):
    HIDE_CONTENT = "hide_content"
    REMOVE_CONTENT = "remove_content"
    RESTORE_CONTENT = "restore_content"
    WARN_USER = "warn_user"
    RESTRICT_USER = "restrict_user"
    SUSPEND_USER = "suspend_user"  # timed
    DISABLE_USER = "disable_user"  # indefinite suspension (admins only)
    REINSTATE_USER = "reinstate_user"
    RESOLVE_REPORT = "resolve_report"
    DISMISS_REPORT = "dismiss_report"
    CHANGE_ROLE = "change_role"
    REVOKE_VERIFICATION = "revoke_verification"
    APPROVE_CATALOG_ITEM = "approve_catalog_item"
    REJECT_CATALOG_ITEM = "reject_catalog_item"


class EmailStatus(StrEnum):
    PENDING = "pending"  # queued, or waiting for a retry after a temporary failure
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"  # permanent failure, retries exhausted, or undecryptable
    # D4e: not sent, by design.
    SUPPRESSED = "suppressed"  # the recipient is on the suppression list
    EXPIRED = "expired"  # past its deliver-by deadline (e.g. a verification code's expiry)
    CANCELLED = "cancelled"  # invalidated: superseded/used code, paused or revoked verification


class SuppressionReason(StrEnum):
    """D4e-4, in increasing strength: a stronger reason is never downgraded."""

    SOFT_BOUNCE = "soft_bounce"  # temporary (up to 72 hours)
    HARD_BOUNCE = "hard_bounce"  # until provider-approved reactivation
    COMPLAINT = "complaint"  # spam complaint: no automatic bypass


# --- Institution directory provenance (D2) ------------------------------------------------------


class InstitutionGroupKind(StrEnum):
    """A multi-institution or multi-campus organization: never listed as an institution.

    ``organization`` is what IPEDS says (``F1SYSTYP``/``F1SYSCOD``) without saying which kind;
    ``system`` and ``district`` are set by staff (D3-2: never assumed)."""

    ORGANIZATION = "organization"
    SYSTEM = "system"
    DISTRICT = "district"


class OfficialIndicator(StrEnum):
    """An official yes/no designation (IPEDS HBCU, TRIBAL). ``unknown`` = not reported or not
    applicable in the source: never inferred."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class InstitutionLevel(StrEnum):
    FOUR_YEAR = "four_year"
    TWO_YEAR = "two_year"
    LESS_THAN_TWO_YEAR = "less_than_two_year"


class InstitutionControl(StrEnum):
    PUBLIC = "public"
    PRIVATE_NONPROFIT = "private_nonprofit"
    PRIVATE_FOR_PROFIT = "private_for_profit"


class OperatingStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


class PublicationStatus(StrEnum):
    """Approval state of a directory record. Only ``published`` records can be active."""

    DRAFT = "draft"
    PUBLISHED = "published"
    WITHDRAWN = "withdrawn"


class ImportSource(StrEnum):
    IPEDS_HD = "ipeds_hd"
    IPEDS_COMPLETIONS = "ipeds_completions"


class ImportRunStatus(StrEnum):
    RUNNING = "running"
    APPLIED = "applied"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    DRY_RUN = "dry_run"


class ImportEntityType(StrEnum):
    UNIVERSITY = "university"
    INSTITUTION_GROUP = "institution_group"
    EMAIL_DOMAIN = "email_domain"
    EMAIL_DOMAIN_INSTITUTION = "email_domain_institution"


class ImportAction(StrEnum):
    INSERT = "insert"
    UPDATE = "update"
    CLOSE = "close"
    MERGE = "merge"
    DISCOVER = "discover"


# --- Email domains (D2) ---------------------------------------------------------------------


class EmailDomainStatus(StrEnum):
    """Lifecycle of a domain. Only ``approved`` is accepted for verification.

    discovered → pending_review | rejected (dismissed, D3-6); pending_review → approved | rejected;
    rejected → pending_review;
    approved → retired | revoked. ``retired`` and ``revoked`` are final.
    """

    DISCOVERED = "discovered"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    RETIRED = "retired"
    REVOKED = "revoked"


class EmailDomainSource(StrEnum):
    IPEDS_WEBSITE = "ipeds_website"
    STAFF = "staff"
    MEMBER_REQUEST = "member_request"
    LEGACY = "legacy"  # copied from the pre-D2 table, unreviewed
    DEMO_SEED = "demo_seed"  # evidence-free fixture; development/test only (D1 guard)


class DomainAssociationScope(StrEnum):
    INSTITUTION = "institution"  # proves this institution's mailbox
    SHARED = "shared"  # a district or system mailbox: the campus stays self-reported


class DomainAssociationStatus(StrEnum):
    """proposed → approved | removed; approved → removed | revoked. ``revoked`` means the
    association was wrong and suspends verifications made through it."""

    PROPOSED = "proposed"
    APPROVED = "approved"
    REMOVED = "removed"
    REVOKED = "revoked"


class DomainEvidenceKind(StrEnum):
    STUDENT_IT_DOCUMENTATION = "student_it_documentation"
    INSTITUTIONAL_CONFIRMATION = "institutional_confirmation"
    EDU_REGISTRATION = "edu_registration"
    DNS_MX = "dns_mx"
    WEBSITE_MATCH = "website_match"
    OTHER = "other"


QUALIFYING_EVIDENCE = frozenset(
    {DomainEvidenceKind.STUDENT_IT_DOCUMENTATION, DomainEvidenceKind.INSTITUTIONAL_CONFIRMATION}
)


class DomainEventType(StrEnum):
    DISCOVERED = "discovered"
    REDISCOVERED = "rediscovered"
    REVIEW_STARTED = "review_started"
    APPROVED = "approved"
    REJECTED = "rejected"
    REOPENED = "reopened"
    RETIRED = "retired"
    REVOKED = "revoked"
    ASSOCIATION_PROPOSED = "association_proposed"
    ASSOCIATION_APPROVED = "association_approved"
    ASSOCIATION_REMOVED = "association_removed"
    ASSOCIATION_REVOKED = "association_revoked"
    EVIDENCE_ADDED = "evidence_added"
    SUBDOMAINS_CHANGED = "subdomains_changed"
    VERIFICATIONS_SUSPENDED = "verifications_suspended"
    VERIFICATIONS_RESTORED = "verifications_restored"
    VERIFICATION_RESTORED = "verification_restored"
    VERIFICATION_CLEARED = "verification_cleared"
    RECONSIDERED = "reconsidered"  # D4c-2: a revoked name reopened by an administrator


class DomainRequestStatus(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class DomainRequestDecision(StrEnum):
    APPROVED = "approved"
    ALREADY_KNOWN = "already_known"
    NOT_INSTITUTIONAL = "not_institutional"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONSUMER_PROVIDER = "consumer_provider"


# --- Membership verification trust (D2) ----------------------------------------------------


class VerificationScope(StrEnum):
    INSTITUTION = "institution"
    SHARED = "shared"
    LEGACY_UNREVIEWED = "legacy_unreviewed"


class VerificationState(StrEnum):
    """Current claim on a membership. Only ``trusted`` grants anything (badge, counts, filters,
    community access)."""

    TRUSTED = "trusted"
    PENDING_DOMAIN_REVIEW = "pending_domain_review"
    SUSPENDED = "suspended"


class VerificationDetail(StrEnum):
    """The owner's explanation of their own claim (D4c, ``MembershipOut.verification_detail``).
    ``verification_status`` keeps its three values; this says *why* a claim isn't trusted."""

    VERIFIED = "verified"
    EXPIRED = "expired"
    EXTENDED = "extended"  # D4d: past normal validity, shown as a historical alumni verification
    PENDING_REVIEW = "pending_review"
    SUSPENDED = "suspended"
    NEEDS_REVERIFICATION = "needs_reverification"
    UNVERIFIED = "unverified"


class DomainRequestOutcome(StrEnum):
    """What a ``domain_request_decided`` notification tells the requester (fixed codes only)."""

    ACCEPTED = "accepted"  # the domain and this institution's link are now both approved
    DECLINED = "declined"


class VerificationRecordState(StrEnum):
    """A verification event in the history (``membership_verifications``)."""

    TRUSTED = "trusted"
    PENDING_DOMAIN_REVIEW = "pending_domain_review"
    SUSPENDED = "suspended"
    CLEARED = "cleared"
    SUPERSEDED = "superseded"


class VerificationStateReason(StrEnum):
    LEGACY_UNREVIEWED = "legacy_unreviewed"
    DOMAIN_REVOKED = "domain_revoked"
    ASSOCIATION_REVOKED = "association_revoked"
    NEEDS_FRESH_VERIFICATION = "needs_fresh_verification"
    STAFF_RESTORED = "staff_restored"
    STAFF_CLEARED = "staff_cleared"


class VerificationRecordSource(StrEnum):
    CODE_FLOW = "code_flow"
    LEGACY_BACKFILL = "legacy_backfill"
