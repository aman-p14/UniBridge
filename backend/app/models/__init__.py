"""Import every model so `Base.metadata` is complete (used by Alembic and the test suite)."""

from app.models.directory import (
    DirectoryImportChange,
    DirectoryImportJob,
    DirectoryImportRun,
    DirectoryReviewDecision,
    InstitutionGroup,
)
from app.models.domains import (
    DomainRequest,
    EmailDomain,
    EmailDomainEvent,
    EmailDomainEvidence,
    EmailDomainInstitution,
    LegacyUniversityEmailDomain,
)
from app.models.email_delivery import EmailProviderEvent, EmailSuppression
from app.models.membership import MembershipVerification, UniversityMembership, VerificationRequest
from app.models.networking import (
    Connection,
    ConnectionRequest,
    Conversation,
    ConversationFeedback,
    ConversationParticipant,
    Message,
)
from app.models.notification import EmailOutbox, Notification
from app.models.ops import MetricsDaily, RateLimitBucket
from app.models.profile import (
    Interest,
    Skill,
    StudentProfile,
    UserCourse,
    UserIntendedMajor,
    UserInterest,
    UserSkill,
)
from app.models.qa import Answer, AnswerVote, Question
from app.models.safety import (
    AuditLog,
    ModerationAction,
    Report,
    ReportNote,
    SanctionedIdentifier,
    UserBlock,
)
from app.models.saved import SavedAnswer, SavedProfile, SavedQuestion, SavedUniversity
from app.models.staff import (
    DeploymentMarker,
    StaffActionContext,
    StaffGrant,
    StaffGrantEvent,
    StaffSession,
)
from app.models.university import (
    Course,
    Major,
    University,
    UniversityMajor,
    UniversityProgram,
)
from app.models.user import AuthToken, User, UserActivityDay, UserPreferences, UserSession
from app.models.verification_controls import VerificationControlEvent
from app.models.verification_proof import VerificationProof, VerificationRedemption

__all__ = [
    "Answer",
    "AnswerVote",
    "AuditLog",
    "AuthToken",
    "Connection",
    "ConnectionRequest",
    "Conversation",
    "ConversationFeedback",
    "ConversationParticipant",
    "Course",
    "DeploymentMarker",
    "DirectoryImportChange",
    "DirectoryImportJob",
    "DirectoryImportRun",
    "DirectoryReviewDecision",
    "DomainRequest",
    "EmailDomain",
    "EmailDomainEvent",
    "EmailDomainEvidence",
    "EmailDomainInstitution",
    "EmailOutbox",
    "EmailProviderEvent",
    "EmailSuppression",
    "InstitutionGroup",
    "Interest",
    "LegacyUniversityEmailDomain",
    "Major",
    "MembershipVerification",
    "Message",
    "MetricsDaily",
    "ModerationAction",
    "Notification",
    "Question",
    "RateLimitBucket",
    "Report",
    "ReportNote",
    "SanctionedIdentifier",
    "SavedAnswer",
    "SavedProfile",
    "SavedQuestion",
    "SavedUniversity",
    "Skill",
    "StaffActionContext",
    "StaffGrant",
    "StaffGrantEvent",
    "StaffSession",
    "StudentProfile",
    "University",
    "UniversityMajor",
    "UniversityMembership",
    "UniversityProgram",
    "User",
    "UserActivityDay",
    "UserBlock",
    "UserCourse",
    "UserIntendedMajor",
    "UserInterest",
    "UserPreferences",
    "UserSession",
    "UserSkill",
    "VerificationControlEvent",
    "VerificationProof",
    "VerificationRedemption",
    "VerificationRequest",
]
