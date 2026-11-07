"""Import every model so `Base.metadata` is complete (used by Alembic and the test suite)."""

from app.models.membership import UniversityMembership, VerificationRequest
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
from app.models.university import Course, Major, University, UniversityEmailDomain, UniversityMajor
from app.models.user import AuthToken, User, UserActivityDay, UserPreferences, UserSession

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
    "EmailOutbox",
    "Interest",
    "Major",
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
    "StudentProfile",
    "University",
    "UniversityEmailDomain",
    "UniversityMajor",
    "UniversityMembership",
    "User",
    "UserActivityDay",
    "UserBlock",
    "UserCourse",
    "UserIntendedMajor",
    "UserInterest",
    "UserPreferences",
    "UserSession",
    "UserSkill",
    "VerificationRequest",
]
