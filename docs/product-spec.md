# UniBridge Product Specification

> The original product specification. Architecture and implementation decisions derived from it
> live in `docs/architecture.md`.

---

# 1. PRODUCT OVERVIEW

## Application Name

**UniBridge**

Tagline: **Discover Your University. Find Your People.**

The name is temporary and should be easy to replace.

## Core Vision

UniBridge is a platform that connects prospective, admitted, enrolled, and former university students throughout their educational journey.

It combines two major purposes:

**A. University Discovery**

Help prospective students make informed decisions about universities by connecting them with verified current students who can share experiences about:

- University life
- Academic programs
- Courses and curriculum
- Professors and teaching experiences
- Workload and course difficulty
- Research opportunities
- Internships and career preparation
- Student organizations
- Housing and campus facilities
- Transfer experiences
- International student experiences
- Financial aid and scholarships
- General advice about applying and attending

**B. Campus Networking**

Help currently enrolled students meet relevant people from their own university based on:

- University
- Major
- Minor
- Academic year
- Courses
- Shared interests
- Technical skills
- Career goals
- Clubs
- Projects
- Hackathons
- Study groups
- Research interests
- Mentorship interests

The platform should support a continuous student journey:

Prospective Student → Applicant → Admitted Student → Enrolled Student → Graduate/Alumni → Mentor.

A student should not need to create an entirely new account when their enrollment status changes.

Students may have different relationships with different universities simultaneously. For example, someone could currently attend University A while considering transferring to University B.

## Core Product Differentiation

Do not position UniBridge as another generic social media app.

Focus on:

1. Connecting users with the most relevant students for specific questions.
2. Building trusted, useful university-specific communities.
3. Preserving valuable student experiences through structured public Q&A.
4. Creating meaningful academic and professional connections.
5. Supporting students both before and after enrollment.
6. Making it easy for newcomers to connect with students who have previously followed a similar academic path.

The application should feel like a combination of university discovery, contextual peer matching, academic networking, and student mentorship.

---

# 2. REQUIRED TECHNOLOGY STACK

Use the following technologies.

## Frontend

- Next.js with App Router
- React
- TypeScript
- Tailwind CSS
- shadcn/ui
- Lucide icons
- React Hook Form
- Zod for frontend validation
- TanStack Query for server-state management

Create responsive layouts that work beautifully on desktop, tablet, and mobile.

Prefer server rendering where appropriate and client components for genuinely interactive functionality.

## Backend — Mandatory

**Use Python with FastAPI.**

Backend technologies:

- Python 3.12 or newer compatible stable version
- FastAPI
- Pydantic v2
- SQLAlchemy 2.x
- Async SQLAlchemy sessions
- asyncpg
- PostgreSQL
- Alembic for migrations
- Uvicorn
- pytest
- httpx
- Ruff for linting and formatting

Use asynchronous route handlers where they are beneficial.

Use dependency injection for database sessions, authentication, authorization, and shared services.

Follow separation of concerns:

- API routers
- Request and response schemas
- Database models
- Services
- Repositories where helpful
- Security utilities
- Configuration
- Business logic
- Background tasks

Do not put all application logic inside route handlers.

## Database — Mandatory

**Use PostgreSQL as the main application database.**

Do not use SQLite as the production database.

Use relational schema design, foreign keys, constraints, indexes, transactions, and migrations.

Use PostgreSQL full-text search initially where appropriate.

Avoid unnecessary database complexity and premature optimization.

## Infrastructure

- Docker
- Docker Compose for local development
- Environment variables
- GitHub Actions for CI
- Vercel for frontend deployment
- A suitable managed service for FastAPI deployment
- Managed PostgreSQL for production

Use separate development, testing, and production configurations.

Create a `.env.example` file.

Never commit real secrets.

---

# 3. VISUAL DESIGN AND USER EXPERIENCE

Create an exceptional, professional, modern interface.

The platform should feel trustworthy, friendly, intelligent, and specifically designed for students.

## Design Philosophy

- Modern SaaS design
- Clean layouts
- Beautiful typography
- Plenty of whitespace
- Subtle shadows
- Soft rounded corners
- Smooth but restrained animations
- Professional visual hierarchy
- Accessible colors
- Consistent spacing
- Clear navigation
- Mobile-first responsiveness
- Fast perceived performance
- Helpful empty states
- Skeleton loading states
- Friendly error messages

Avoid cluttered interfaces, excessive gradients, and generic dashboards.

## Theme

Support light and dark mode.

Suggested visual direction:

- Primary: modern deep blue or indigo
- Secondary: teal
- Neutral: white, gray and slate
- Accent: subtle violet
- Success: green
- Error: red

Use reusable design tokens rather than hardcoded styling throughout the application.

Use shadcn/ui components where appropriate and customize them for a cohesive product identity.

## Major Navigation

Public navigation:

- Home
- Explore Universities
- How It Works
- Sign In
- Get Started

Authenticated navigation:

- Dashboard
- Explore
- Students
- Questions
- Connections
- Messages
- Profile
- Settings

For enrolled students, later add:

- My Campus
- Communities
- Study Groups
- Projects

Provide an accessible mobile navigation layout.

---

# 4. USER TYPES AND PERMISSIONS

Support the following types of university relationships:

1. Prospective
2. Applied
3. Admitted
4. Enrolled
5. Alumni

Additionally, support platform-level roles:

- Regular user
- Moderator
- Administrator

User relationships and platform permissions must be modeled independently.

A user can be prospective at one university and enrolled at another.

## Prospective Student Experience

A prospective student can:

- Create an account using a personal email.
- Search for universities.
- Save universities of interest.
- Select intended majors.
- Browse public university information.
- Search current students who have opted into discovery.
- See student experience profiles.
- Read public questions and answers.
- Ask relevant questions.
- Send permitted connection requests.
- Message students after requests are accepted.
- Save useful answers and connections.
- Update application or enrollment status over time.

## Enrolled Student Experience

An enrolled student can:

- Verify a university-affiliated email.
- Create a detailed academic profile.
- Add major and academic year.
- Add courses completed or currently taking.
- Add technical skills and interests.
- Find classmates and peers.
- Discover students with shared interests.
- Answer prospective students' questions.
- Accept or decline connection requests.
- Manage direct messages.
- Indicate availability to help others.
- Control the visibility of their profile.
- Participate in campus communities when introduced.
- Update enrollment and academic information.

## Alumni Experience

An alumnus can:

- Maintain university affiliations.
- Share experiences.
- Offer mentorship.
- Answer academic and career questions.
- Connect with students when opted in.

Do not assume that a verified institutional email permanently proves enrollment or alumni status.

---

# 5. AUTHENTICATION AND UNIVERSITY VERIFICATION

Implement secure account authentication.

## Required Authentication Features

- Registration
- Login
- Logout
- Email verification
- Password hashing
- Password reset
- Current authenticated user endpoint
- Account deletion
- Session management
- Role-based authorization

Use a secure, established password hashing algorithm such as Argon2id.

Prefer secure HTTP-only cookies for browser authentication, with appropriate `Secure`, `SameSite`, CSRF protection, and session expiration settings.

If JWT is used, implement secure expiration, refresh strategy, revocation/logout behavior, and token handling.

Do not store long-lived authentication tokens in localStorage.

## University Email Verification

Allow enrolled students to verify an official university email address.

Example:

`student@university.edu`

But do not assume all universities use `.edu` addresses.

Create a database-backed list of accepted email domains per university.

Verification process:

1. User adds a university affiliation.
2. User submits their university email address.
3. Backend checks the university's accepted domains.
4. Backend sends a time-limited verification link or code.
5. User confirms the email.
6. Backend records the verification evidence and timestamp.
7. Appropriate verified status is shown.

A verified email badge should clearly communicate what was verified, not imply official university endorsement.

Allow prospective students to use personal emails.

Never expose private institutional email addresses publicly.

Handle schools that require alternate verification methods in a later phase.

---

# 6. USER ONBOARDING

Create a friendly, multi-step onboarding flow.

## Step 1 — Welcome

Ask:

"What brings you to UniBridge?"

Options:

- Exploring universities
- Preparing to enroll
- Already attending university
- Alumni / interested in mentoring

Support multiple relevant goals where appropriate.

## Step 2 — University Selection

Allow users to:

- Search universities
- Choose their current university
- Add universities they are considering
- Select intended enrollment status

Use a searchable database.

Do not hardcode only two universities.

However, seed development data with:

- University of Texas at Arlington
- University of Texas at Dallas

These are examples for the initial pilot.

## Step 3 — Academic Information

Collect optional or relevant information:

- Intended/current major
- Academic year
- Intended graduation year
- Current courses
- Previously completed courses
- Academic interests
- Technical skills

Allow the user to skip optional fields.

## Step 4 — Interests and Goals

Examples:

- Artificial Intelligence
- Machine Learning
- Software Engineering
- Cybersecurity
- Web Development
- Data Science
- Entrepreneurship
- Research
- Hackathons
- Internships
- Sports
- Music
- Gaming
- Fitness

Let users select multiple interests.

## Step 5 — Connection Preferences

Ask whether the user wants to:

- Meet future classmates
- Find study partners
- Find project teammates
- Give advice to prospective students
- Receive mentorship
- Offer mentorship
- Discover student communities

## Step 6 — Privacy and Availability

Let users control:

- Whether their profile appears in student search.
- Which affiliations are public.
- Whether they accept connection requests.
- Whether they accept questions from prospective students.
- Their profile visibility.
- Notification preferences.

After onboarding, redirect users to a personalized dashboard.

---

# 7. LANDING PAGE

Build an impressive public landing page.

## Hero Section

Headline:

**Discover Your University. Find Your People.**

Subheadline:

"Connect with real students, explore authentic university experiences, and build meaningful connections before and after you enroll."

Primary CTA:

"Find Your University"

Secondary CTA:

"Explore Student Connections"

## Sections

Create:

1. Hero with polished product illustration or application preview.
2. Searchable university discovery area.
3. How UniBridge works.
4. Benefits for prospective students.
5. Benefits for enrolled students.
6. Preview of student matching.
7. Course and academic experience discovery.
8. Community and connection features.
9. Trust, verification, and privacy explanation.
10. FAQ.
11. Final call to action.
12. Footer.

Do not invent testimonials, university partnerships, official endorsements, or usage statistics.

Use appropriate placeholder content clearly labeled as demo content until real content exists.

---

# 8. UNIVERSITY DISCOVERY SYSTEM

Create a searchable university directory.

## University Detail Pages

Each university page should have:

- University name
- Logo when licensed or permitted
- City/state/country
- Official website
- Overview
- Available majors
- Student experience section
- Public university Q&A
- Verified student profiles available for contact
- Course experience section
- Saved university action
- Student connection CTA

Differentiate official or sourced university facts from subjective student opinions.

Do not generate fictional factual claims about universities.

Allow universities to have unique slugs.

Example route:

`/universities/ut-dallas`

## University Search

Search by:

- University name
- Location
- Major
- Country
- Relevant availability of student contributors

Allow users to save and unsave universities.

Later support comparisons between universities using properly sourced facts and student experiences.

---

# 9. STUDENT PROFILES

Build rich student profiles that prioritize usefulness and privacy.

## Profile Fields

- Display name
- Optional profile photo
- Short biography
- University affiliations
- Major
- Academic year
- Interests
- Technical skills
- Completed courses
- Current courses
- Projects
- Clubs
- Goals
- Mentorship preferences
- Availability
- Verification information
- Privacy preferences

Sensitive information should not be publicly displayed by default.

## Profile Actions

- View profile
- Request connection
- Accept or decline connections
- Remove connection
- Block user
- Report user
- Save profile
- Edit own profile

Only permit messaging according to the user's privacy settings and connection state.

---

# 10. STUDENT DISCOVERY AND MATCHING

This is one of the application's most important capabilities.

Build a relevant, explainable student matching engine.

## Search Filters

- University
- Major
- Academic year
- Enrollment status
- Course experience
- Interests
- Skills
- Transfer experience
- Availability to help
- Mentorship preference

## Matching Rules

Initially use deterministic matching rather than AI.

First apply eligibility constraints:

- Correct university context
- Profile is visible
- User has opted into discovery
- User is not blocked
- User accepts relevant requests
- Any required verification conditions are met

Then calculate a match score based on:

- Same major: 30 points
- Relevant course experience: 30 points
- Shared interests: 20 points
- Similar academic journey: 20 points

These weights are initial examples and must be configurable.

Do not treat a match score as a statistically validated compatibility percentage.

Make results understandable.

Example:

"Recommended because you both study Computer Science, share an interest in AI, and this student has relevant transfer experience."

## API Requirements

Implement endpoints for:

- Searching students
- Filtering students
- Getting eligible recommendations
- Viewing public profiles
- Saving profiles
- Managing discovery preferences

Support pagination and indexed database queries.

Do not expose private or blocked users through search endpoints.

---

# 11. CONNECTION REQUESTS

Implement a connection request system.

A student may send a request with:

- Short introductory message
- Reason for connecting
- Optional relevant question

Connection statuses:

- Pending
- Accepted
- Declined
- Canceled

Implement sensible anti-spam rules and rate limiting.

Do not automatically allow unrestricted messaging between strangers.

After acceptance, create or enable a direct conversation.

Prevent duplicate active requests.

Users should be able to pause requests.

---

# 12. DIRECT MESSAGING

Implement real, persistent direct messaging.

## Requirements

- One-to-one conversations
- Message history
- Text messages
- Timestamps
- Unread message counts
- Conversation list
- Pagination
- Message authorization
- New message notifications
- Blocking and reporting
- Clear empty states

Start with a reliable API-based messaging solution and polling if necessary.

Add WebSockets for real-time messaging once the base implementation is stable.

If implementing WebSockets:

- Authenticate connections.
- Authorize conversation membership.
- Handle disconnections gracefully.
- Persist messages before broadcasting.
- Avoid message duplication.
- Support reconnect and message synchronization.
- Consider multi-instance deployments.

Do not implement end-to-end encryption unless it is actually designed and implemented correctly.

---

# 13. PUBLIC QUESTIONS AND ANSWERS

Create a knowledge-sharing area where students can ask relevant questions.

## Question Categories

- Admissions
- Transfer advice
- Courses
- Professors
- Curriculum
- Internships
- Research
- Housing
- Campus life
- Financial aid
- Clubs
- Career opportunities
- General advice

## Question Features

- Create question
- Edit own question
- Delete own question
- Add university context
- Add major/course context
- Answer question
- Edit own answer
- Save question
- Search questions
- Sort by recent and relevant
- Report inappropriate content

Allow authors to mark helpful answers.

For example:

Question:

"How difficult is the Computer Science curriculum at UT Dallas for a transfer student?"

Students can provide personal experiences.

Display timestamps and relevant academic context when users consent.

Do not present personal opinions as verified academic facts.

Never republish private conversations as public Q&A without explicit consent.

---

# 14. CAMPUS NETWORKING

After a user becomes enrolled, show a more campus-oriented dashboard.

## Campus Dashboard

Include:

- Suggested students
- Students in the same major
- Shared interests
- Relevant courses
- Recent questions
- Existing connections
- Mentorship opportunities
- Campus groups when implemented

## Future Community Features

Design the architecture so the following can be added after MVP:

- Course communities
- Study groups
- Hackathon teams
- Project collaboration groups
- Research interest communities
- Club discovery
- Campus event discovery
- Alumni mentorship

Do not implement all these advanced features in the first release.

Prioritize the essential discovery and connection experience.

---

# 15. DASHBOARD PERSONALIZATION

Create different dashboard experiences.

## Prospective Student Dashboard

Display:

- Saved universities
- Recommended current students
- Recent questions
- Questions awaiting responses
- Suggested university information
- Connection requests
- Conversations
- Profile completion

## Enrolled Student Dashboard

Display:

- My university
- Suggested peers
- Recent connections
- Relevant academic questions
- Unread messages
- Students seeking help
- Academic interests
- Connection availability

## Alumni Dashboard

Display:

- Mentorship preferences
- Students requesting guidance
- Relevant unanswered questions
- Conversations
- University communities

Allow a user to switch between appropriate contexts without creating separate accounts.

---

# 16. NOTIFICATIONS

Implement a basic notification system.

Events:

- Connection request received
- Connection request accepted
- New message
- Response to a question
- Account verification completed
- Relevant account or security alert

Store notifications in PostgreSQL.

Support:

- Read/unread status
- Notification center
- Email notifications for important events
- Notification preferences

Use reliable background execution for external email delivery.

Avoid sending excessive emails.

---

# 17. DATABASE DESIGN

Create a normalized PostgreSQL schema.

Recommended initial tables:

### Identity and University Data

- users
- universities
- university_email_domains
- university_memberships
- verification_requests
- majors
- courses

### Student Profile Data

- student_profiles
- interests
- user_interests
- skills
- user_skills
- user_courses
- user_preferences
- saved_universities

### Knowledge and Discovery

- questions
- answers
- saved_questions
- saved_profiles

### Networking

- connection_requests
- connections
- conversations
- conversation_participants
- messages

### Safety and Operations

- user_blocks
- reports
- notifications
- moderation_actions
- audit_logs where appropriate

Use UUID primary keys unless a different choice is clearly justified.

Use timezone-aware timestamps.

Add `created_at` and `updated_at` where appropriate.

Use foreign keys and database constraints.

Implement indexes for commonly filtered fields.

Use pagination for large collections.

Use Alembic migrations for all schema changes.

Do not rely on `Base.metadata.create_all()` as the production migration process.

Design the schema to handle multiple university affiliations per user.

Explain the important relationships and trade-offs before implementing the models.

---

# 18. FASTAPI BACKEND STRUCTURE

Use a clean, maintainable project structure similar to:

```text
backend/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   └── exceptions.py
│   ├── db/
│   │   ├── base.py
│   │   └── session.py
│   ├── models/
│   ├── schemas/
│   ├── api/
│   │   ├── dependencies.py
│   │   └── v1/
│   │       ├── auth.py
│   │       ├── users.py
│   │       ├── universities.py
│   │       ├── profiles.py
│   │       ├── discovery.py
│   │       ├── connections.py
│   │       ├── messages.py
│   │       ├── questions.py
│   │       └── notifications.py
│   ├── services/
│   ├── repositories/
│   ├── utilities/
│   └── tests/
├── alembic/
├── alembic.ini
├── pyproject.toml
├── Dockerfile
└── .env.example
```

Organize files further when complexity justifies it.

## FastAPI Requirements

- API prefix `/api/v1`
- Proper HTTP methods
- Appropriate status codes
- Pydantic validation
- Consistent error response structure
- Authentication dependencies
- Authorization checks
- Database session dependency
- Pagination
- Filtering
- OpenAPI documentation
- Health check endpoints
- Structured logging
- Automated tests

Use secure query construction through SQLAlchemy.

Avoid exposing ORM models directly as API response contracts.

---

# 19. API ENDPOINT DESIGN

Provide endpoints similar to:

## Authentication

```http
POST   /api/v1/auth/register
POST   /api/v1/auth/login
POST   /api/v1/auth/logout
POST   /api/v1/auth/verify-email
POST   /api/v1/auth/forgot-password
POST   /api/v1/auth/reset-password
GET    /api/v1/auth/me
```

## Universities

```http
GET    /api/v1/universities
GET    /api/v1/universities/{slug}
GET    /api/v1/universities/{id}/students
GET    /api/v1/universities/{id}/questions
POST   /api/v1/universities/{id}/save
DELETE /api/v1/universities/{id}/save
```

## Profiles

```http
GET    /api/v1/profiles/me
PATCH  /api/v1/profiles/me
GET    /api/v1/profiles/{id}
GET    /api/v1/students/search
GET    /api/v1/students/recommendations
```

## Connections

```http
POST   /api/v1/connections/requests
GET    /api/v1/connections/requests
PATCH  /api/v1/connections/requests/{id}
GET    /api/v1/connections
DELETE /api/v1/connections/{id}
```

## Messaging

```http
GET    /api/v1/conversations
GET    /api/v1/conversations/{id}
GET    /api/v1/conversations/{id}/messages
POST   /api/v1/conversations/{id}/messages
```

## Questions

```http
GET    /api/v1/questions
POST   /api/v1/questions
GET    /api/v1/questions/{id}
PATCH  /api/v1/questions/{id}
DELETE /api/v1/questions/{id}
POST   /api/v1/questions/{id}/answers
PATCH  /api/v1/answers/{id}
DELETE /api/v1/answers/{id}
```

## Notifications

```http
GET    /api/v1/notifications
PATCH  /api/v1/notifications/{id}/read
```

Also design endpoints for university verification, user blocking, reporting, account deletion, and administrator moderation.

Ensure proper permissions on every relevant endpoint.

Use cursor or offset pagination consistently.

---

# 20. FRONTEND APPLICATION STRUCTURE

Use a modular Next.js architecture.

Example:

```text
frontend/
├── app/
│   ├── page.tsx
│   ├── (auth)/
│   │   ├── login/
│   │   └── register/
│   ├── onboarding/
│   ├── dashboard/
│   ├── universities/
│   │   └── [slug]/
│   ├── students/
│   ├── profile/
│   ├── connections/
│   ├── messages/
│   ├── questions/
│   └── settings/
├── components/
│   ├── ui/
│   ├── layout/
│   ├── universities/
│   ├── students/
│   ├── messaging/
│   └── questions/
├── hooks/
├── lib/
│   ├── api/
│   ├── auth/
│   └── utils/
├── types/
└── public/
```

Build reusable components.

Important components include:

- UniversityCard
- UniversitySearch
- StudentCard
- StudentProfile
- MatchingExplanation
- InterestSelector
- VerificationBadge
- ConnectionRequestDialog
- MessageList
- MessageComposer
- ConversationList
- QuestionCard
- AnswerCard
- NotificationBell
- ProfileCompletion
- EmptyState
- LoadingSkeleton

All frontend forms must perform validation.

Use typed API clients or generated types from the FastAPI OpenAPI schema.

---

# 21. SECURITY, PRIVACY AND TRUST

Security is essential because users will communicate directly and share academic information.

Implement:

- Secure password handling
- Input validation
- Authorization checks
- Rate limiting
- Email verification
- Spam prevention
- Safe file upload validation, if uploads are implemented
- Appropriate CORS configuration
- CSRF protection where cookie authentication requires it
- XSS protection
- SQL injection protection
- Secure error messages
- Account deletion
- Data minimization
- Privacy controls
- Abuse reporting
- User blocking
- Basic content moderation
- Audit logging for privileged actions

Never expose credentials, password hashes, session tokens, or private email addresses.

Protect direct messages and user profile information through object-level authorization.

Consider student safety in all networking interactions.

Start with an 18+ user policy for the pilot while researching appropriate protections and compliance requirements for younger applicants.

Do not claim compliance with a regulation unless the necessary legal and technical requirements have been reviewed.

---

# 22. ADMINISTRATOR DASHBOARD

Build a minimal but functional administration interface.

Administrators should be able to:

- Review reported profiles
- Review reported questions and answers
- Review abuse reports involving messages using an explicitly defined privacy-aware review process
- Suspend or restrict accounts
- Manage verified university domains
- Manage university directory entries
- Review platform activity metrics
- View moderation history

Restrict admin endpoints through server-side authorization.

Use audit logs for sensitive moderation actions.

Do not expose private message content in ordinary analytics.

---

# 23. TESTING AND QUALITY ASSURANCE

Implement automated tests.

## Backend Tests

Use pytest and httpx.

Test:

- Registration
- Login/logout
- Verification
- Password reset
- Authorization
- University search
- Profile updates
- Matching eligibility and scores
- Connection state transitions
- Message permissions
- Question creation and editing
- Blocking
- Moderation
- Account deletion

Use a dedicated PostgreSQL test database.

## Frontend Tests

Test:

- Form validation
- Authentication flows
- Onboarding
- Search filters
- Profile editing
- Connection request actions
- Messaging states
- Error handling

Use an appropriate component testing tool and Playwright for critical end-to-end workflows.

## Critical End-to-End Scenario

1. Register a prospective student.
2. Register a current student.
3. Verify the current student's university email.
4. Complete both profiles.
5. Enable the current student's discovery availability.
6. Search for the student from the prospective account.
7. Submit a connection request.
8. Accept the request from the current student's account.
9. Send and receive messages.
10. Block the connection and verify future access is restricted.

This flow must work reliably before declaring the MVP complete.

---

# 24. PERFORMANCE AND SCALABILITY

Prepare for growth without introducing unnecessary architectural complexity.

Use:

- Indexed PostgreSQL queries
- Efficient SQLAlchemy loading strategies
- Pagination
- Async I/O where appropriate
- Background processing for emails
- Connection pooling
- Structured logs
- Health checks
- Sensible API rate limits
- Appropriate HTTP caching

Do not introduce microservices, Kubernetes, vector databases, or complicated AI pipelines for the MVP.

Start with a modular monolith.

The architecture should allow future scaling without requiring a complete rewrite.

---

# 25. FUTURE AI FEATURES — NOT PART OF INITIAL MVP

Design the system so AI features can be introduced later.

Possible features:

## AI Student Matching

User asks:

"Find someone at UT Dallas who transferred from another university and has taken advanced machine learning courses."

The system interprets the question and searches relevant structured profiles.

## AI Question Routing

Recommend existing answers and suitable volunteers for unanswered questions.

## AI University Research Assistant

Help users navigate sourced university information and student-generated answers.

Never invent university facts.

Provide clear source attribution.

## AI-Powered Summaries

Summarize public student opinions with permission and identify differing experiences.

Avoid presenting subjective experiences as universally true.

AI must not access private messages or sensitive user information without an appropriate legal basis, authorization, and explicit product-level privacy controls.

Do not make AI a dependency for core functionality.

---

# 26. FUTURE BUSINESS FEATURES

Keep future monetization in mind, but do not prioritize it over the student experience.

Possible future models:

- Free student networking
- Optional premium features
- University partnerships
- Managed ambassador programs
- Sponsored campus opportunities with clear disclosure
- Career and mentorship services

Do not implement payment processing in the MVP.

Do not monetize private conversations or sell personal student data.

---

# 27. ANALYTICS AND PRODUCT METRICS

Implement privacy-conscious analytics for:

- Registrations
- Completed onboardings
- Verified students
- Active university communities
- Questions created
- Questions answered
- Median response time
- Connection requests sent
- Requests accepted
- Conversations started
- Conversations reported useful
- Weekly active users
- Student retention
- Abuse report rates

Focus on meaningful student connections rather than total signup count.

Define a meaningful connection as an accepted request that results in a useful conversation, based on appropriate voluntary feedback.

Avoid tracking unnecessary private user behavior.

---

# 28. DEVELOPMENT AND DELIVERY PLAN

Implement the application in phases.

## Phase 1 — Planning and Architecture

Deliver:

- Product requirements
- User journeys
- Information architecture
- Database ER diagram
- API architecture
- Frontend architecture
- MVP scope
- Implementation milestones

## Phase 2 — Project Setup

Deliver:

- Next.js frontend
- FastAPI backend
- PostgreSQL database
- Docker Compose
- Environment configuration
- Alembic initialization
- CI setup
- README and startup instructions

## Phase 3 — Authentication and Onboarding

Deliver:

- Authentication
- Account management
- University relationships
- Email verification
- Onboarding flow
- Profile creation

## Phase 4 — Discovery

Deliver:

- University directory
- University detail pages
- Student profiles
- Student search
- Filtering
- Matching rules
- Saved universities

## Phase 5 — Networking

Deliver:

- Connection requests
- Connection management
- Persistent messaging
- Basic notifications

## Phase 6 — Public Knowledge

Deliver:

- University-specific questions
- Answers
- Question search
- Basic moderation

## Phase 7 — Safety and Administration

Deliver:

- Blocking
- Reporting
- Moderation tools
- Privacy preferences
- Account deletion

## Phase 8 — Testing and Launch

Deliver:

- Automated backend tests
- Frontend tests
- End-to-end user flow tests
- Responsive UI review
- Security review
- Documentation
- Docker setup
- Deployment configuration
- Seed data
- Pilot launch checklist

Keep the project functional after each development phase.

---

# 29. DESIGN AND ENGINEERING QUALITY REQUIREMENTS

Do not produce placeholder buttons that appear functional but do nothing.

Do not rely on hardcoded user profiles in production workflows.

Do not substitute mock authentication for a real backend.

Do not use arrays in frontend source code as a replacement for persistent database records.

Demo data must be clearly separated from production data.

Avoid writing everything inside a single file.

Avoid duplicate business logic.

Use descriptive function names and type annotations.

Use database transactions when multiple writes must succeed or fail together.

Handle expected errors gracefully.

Provide loading, success, empty, and failure states.

Use accessible UI components, keyboard navigation, labels, and appropriate contrast.

Do not implement fake verification badges, testimonials, ratings, university endorsements, or fabricated engagement metrics.

Maintain clear documentation.

---

# 30. REQUIRED DELIVERABLES

The final project should include:

1. Functional Next.js frontend.
2. Functional Python FastAPI backend.
3. PostgreSQL database.
4. SQLAlchemy ORM models.
5. Alembic migrations.
6. Authentication and authorization.
7. University verification workflow.
8. Student onboarding and profiles.
9. University discovery.
10. Student matching and search.
11. Connection request system.
12. Persistent direct messaging.
13. Public questions and answers.
14. Basic notifications.
15. Privacy controls.
16. Reporting and blocking.
17. Minimal administration dashboard.
18. Automated tests.
19. Docker Compose configuration.
20. Development and deployment documentation.

Provide:

- Complete project folder structure.
- README with prerequisites.
- `.env.example` files.
- Database migration instructions.
- Local run commands.
- Test commands.
- API documentation location.
- Example seed data.
- Deployment instructions.
- Known limitations.
- Future enhancement roadmap.

---

# 31. INSTRUCTIONS FOR HOW TO WORK WITH ME

Before starting implementation:

1. Review the entire specification.
2. Identify ambiguities, technical risks, and decisions that materially affect the architecture.
3. Choose sensible defaults for noncritical ambiguities.
4. Present the system architecture.
5. Present the proposed PostgreSQL schema and key relationships.
6. Present the FastAPI module structure.
7. Present the Next.js page and component structure.
8. Break the implementation into manageable milestones.
9. Identify which features belong in the MVP versus future releases.
10. Begin implementing the project incrementally.

When writing code:

- Produce actual working code.
- Explain important architectural choices concisely.
- Maintain consistency across frontend and backend.
- Ensure the code can run locally.
- Run available tests and fix discovered failures.
- Do not claim something is tested if it has not been executed.
- Do not skip migrations, validation, or authorization.
- Avoid unnecessary dependencies.
- Keep security and privacy in mind.
- Ensure all major UI actions connect to working backend functionality.

Do not stop after producing a plan or mockup. Continue through the implementation milestones, within the available development environment, validating the application at each stage.

If environment limitations prevent a feature from being fully tested or deployed, state the limitation and document the remaining steps instead of pretending it is complete.

---

# FINAL OBJECTIVE

Build **UniBridge** as a polished, trustworthy university discovery and student networking application that solves two connected problems:

**Before Enrollment:** Help students research universities, understand academic experiences, and connect with relevant current students.

**After Enrollment:** Help students discover peers, find collaborators, make academic connections, and build a university community.

The most important product outcome is that a student can find the right person for a specific need and have a safe, meaningful conversation.

The architecture must be centered on **FastAPI, PostgreSQL, and Next.js**.

Prioritize functionality, security, reliability, maintainability, and excellent user experience.

Build a product that could realistically be tested with university students and developed into a scalable startup.
