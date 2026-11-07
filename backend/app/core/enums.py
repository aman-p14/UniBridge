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
    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
