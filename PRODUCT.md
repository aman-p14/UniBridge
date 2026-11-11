# Product

## Platform

web

## Users

**Primary:** Prospective and transfer students — high school seniors, community college students, and international applicants — actively deciding which university to attend. They are at home, in a library, or on a school computer, running cross-university comparisons. The job is: get authentic, specific peer insight about academic culture, housing, campus life, and fit before committing to an application or enrollment decision.

**Secondary:** Admitted and enrolled students who want to meet classmates before and after arrival. Alumni and near-graduates who can mentor and answer questions. Moderators and admins who maintain safety and content quality.

**Requirement:** All accounts require 18+ attestation, stated before the registration form; people under 18 can still browse universities and read Q&A without an account. Email verification is required for social features. Staff accounts (Moderator, Admin) are created via CLI only, never via UI.

## Product Purpose

UniBridge lets prospective students talk to verified current students at any university — not admissions marketing, not anonymous Reddit threads, but identified peers with institutional email verification. Enrolled students can also find study partners, project teammates, and campus community based on shared courses, majors, and interests.

Success for a prospective student: they leave a university page or conversation with a real answer to a question they couldn't have gotten from the school's website.

## Positioning

Institutional email verification is the mechanism no anonymous platform can copy: when a student answers a question or accepts a connection, their affiliation is confirmed by a `.edu` email, and every verification badge shows exactly what was checked and when (e.g., "Verified utdallas.edu email · Mar 2026"). This is authentic peer signal in a space dominated by marketing copy and anonymous noise.

## Operating Context

- Students research universities across multiple sessions and devices, mostly on mobile but also desktop.
- Comparisons involve multiple universities saved and revisited.
- Prospective students often have specific, narrow questions: class sizes in a particular major, dorm quality for a specific building, internship culture at a specific school.
- Enrolled students use the platform in short sessions between classes to find classmates or reply to Q&A.
- Privacy is a first-class concern: profiles are private by default; students opt in to discoverability.

## Capabilities and Constraints

- University directory (10 curated universities; all 10 currently carry `data_source = demo_seed` and are labelled as demo data, not yet verified against official sources; catalog management via admin UI is not yet built).
- University Q&A: public reading (SSR); verified email required to ask or answer; 15 categories.
- Student discovery and recommendations: SQL-based relevance scoring by major, courses, interests, skills.
- Connections system with rate limits (40 requests/day, 25 pending cap) and 30-day removal cool-down.
- Direct messaging via REST + polling (WebSocket upgrade deferred).
- 6-step onboarding wizard (steps 3–5 optional) with progress saved per browser tab and per account (sessionStorage, no secrets), "Finish later", and a reminder on public pages; account spans Prospective → Enrolled → Alumni lifecycle without re-registration.
- First-user dashboard: next steps derived from real account state (email confirmation, university, profile, discovery) and "Waiting on you" (pending incoming requests, unread messages).
- Safety layer: blocking, reporting, moderation queue, audit log, role-based staff actions.
- Notifications: in-app + configurable email.
- Saved items: universities, questions, profiles.
- **Not yet built:** catalog administration UI for approving user-submitted universities/courses; analytics dashboard; avatar file upload; HTML email templates; WebSocket messaging.
- Institutional email addresses are never stored (HMAC only); no date of birth collected.
- Demo data is clearly labeled ("Demo data, not yet verified against official sources"; seeded demo members carry a "Demo" badge) throughout the UI; no fabricated testimonials, statistics, or ratings exist anywhere in the product.

## Brand Commitments

- **Name:** UniBridge (site name is configurable via `frontend/lib/site.ts`).
- **Tagline:** "Discover Your University. Find Your People."
- **Typography:** Geist (single sans-serif family, self-hosted).
- **Primary color:** #4263EB (blue); hover #3651D6.
- **Supporting palette:** navy foreground #182338, lavender brand-soft #F0EDFF, sky accent #E9F4FF, coral emphasis #FF806B; dark-mode navy surfaces #0E1424 / #151D31.
- **Motion:** Functional only (150–250ms transitions); no decorative animation; respects `prefers-reduced-motion`.
- **Verification badge copy style:** Exact and truthful — "Verified utdallas.edu email · Mar 2026", never vague trust signals.
- **Voice:** Direct, specific, and honest. No superlatives, no manufactured social proof.

## Evidence on Hand

Measured on 2026-11-11 against commit `ff5b5a8` (branch `redesign`), on a local machine. "Collected" is what each runner found; "passed" is what actually ran and passed. Nothing below has run in CI or against a deployed environment.

| Suite | Collected | Executed and passed |
| --- | --- | --- |
| Backend (pytest, isolated test database) | 438 | 438 passed (ruff lint and format clean) |
| Frontend unit (Vitest + Testing Library) | 187 in 16 files | 187 passed |
| End-to-end, desktop Chromium (Playwright) | 73 in 16 files | 73 passed |
| End-to-end, Firefox and phone emulation (Playwright) | 30 in 4 files (15 per project) | 30 passed |
| Accessibility (axe-core, WCAG 2.2 A/AA tags) | 44 views × 3 widths × 2 themes = 264 checks | 0 violations |

- The end-to-end suites include 8 security tests (cookies, CSRF, CORS, security headers, dev endpoints, injection, email privacy) and the four user journeys (prospective, registration, enrolled member, failures).
- Not verified: Safari/WebKit (the runner needs macOS 15+), real screen readers (results are inferred from the accessibility tree), and the GitHub Actions workflow (the repository has no remote, so it has never run).
- **No real user testimonials, press coverage, or case study data exists yet**: future marketing must not fabricate any.

## Product Principles

1. **Peer signal over marketing copy.** Every piece of content on a university page should be traceable to a real, verified student or clearly labeled as official/sample data.
2. **Privacy as a default, not a setting.** Profiles are hidden until the student actively opts in; institutional emails are never stored; connections require mutual consent.
3. **One identity, the full journey.** A student's account, network, and history follow them from prospective through alumni — no re-registration, no siloed apps.
4. **Honest product, honest UI.** No dark patterns, no fabricated stats, no implied trust the product hasn't earned. Verification badges say exactly what was verified.
5. **Safety is load-bearing.** Blocking, reporting, and moderation are first-class product features, not afterthoughts — because the platform's value collapses without them.

## Accessibility & Inclusion

- Light and dark themes supported (next-themes). The default is light; members can choose dark or follow the system setting (`defaultTheme="light"`, `enableSystem`).
- Minimum contrast targets met for primary interactive elements (4.98:1 on primary blue).
- Motion suppressed when `prefers-reduced-motion` is active.
- No specific WCAG level formally committed yet; WCAG 2.1 AA is the working target.
