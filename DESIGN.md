---
name: UniBridge
description: Discover Your University. Find Your People.
colors:
  verified-blue: "#4263eb"
  verified-blue-hover: "#3651d6"
  verified-blue-ink: "#3451d1"
  on-primary: "#ffffff"
  soft-lavender: "#f0edff"
  pale-sky: "#e9f4ff"
  warm-coral: "#ff806b"
  warm-coral-soft: "#ffede9"
  warm-coral-ink: "#b53a27"
  deep-navy: "#182338"
  near-white-page: "#fafbff"
  card-white: "#ffffff"
  mist-gray: "#f2f4fa"
  slate-gray: "#5b6478"
  hairline-gray: "#e2e6f0"
  field-border-gray: "#7c87a3"
  success-green: "#176b43"
  alert-red: "#b42f26"
  caution-amber: "#f5b54a"
  caution-amber-ink: "#6b4100"
  info-blue: "#1a6399"
  page-dark: "#0e1424"
  card-dark: "#151d31"
  foreground-dark: "#e8ecf7"
  mist-dark: "#1b2439"
  slate-dark: "#a3adc6"
  hairline-dark: "#26304a"
  field-border-dark: "#66738f"
  ink-dark: "#93a6ff"
  soft-lavender-dark: "#20223f"
  pale-sky-dark: "#142a40"
  warm-coral-dark: "#ff9b8a"
  warm-coral-soft-dark: "#352630"
  success-green-dark: "#6fd3a0"
  alert-red-dark: "#ff8f84"
  caution-amber-dark: "#f5c26b"
  info-blue-dark: "#7cc2f2"
typography:
  display:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "3rem"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 700
    lineHeight: 1.11
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  section:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.025em"
  card-title:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.375
    letterSpacing: "-0.025em"
  body:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  body-small:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.43
  label:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1.43
  caption:
    fontFamily: "Geist, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.33
rounded:
  sm: "6px"
  md: "8px"
  lg: "10px"
  xl: "14px"
  2xl: "18px"
  full: "9999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
  "10": "40px"
  "12": "48px"
  "16": "64px"
  "20": "80px"
components:
  button-primary:
    backgroundColor: "{colors.verified-blue}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-primary-hover:
    backgroundColor: "{colors.verified-blue-hover}"
  button-primary-large:
    backgroundColor: "{colors.verified-blue}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "40px"
    padding: "0 16px"
  button-primary-hero:
    backgroundColor: "{colors.verified-blue}"
    textColor: "{colors.on-primary}"
    typography: "{typography.body}"
    rounded: "{rounded.lg}"
    height: "44px"
    padding: "0 20px"
  button-outline:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-outline-hover:
    backgroundColor: "rgb(240 237 255 / 0.6)"
  button-secondary:
    backgroundColor: "{colors.soft-lavender}"
    textColor: "{colors.verified-blue-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "0 10px"
  button-ghost-hover:
    backgroundColor: "{colors.mist-gray}"
    textColor: "{colors.deep-navy}"
  button-icon:
    rounded: "{rounded.lg}"
    size: "32px"
  button-icon-phone:
    rounded: "{rounded.lg}"
    size: "44px"
  input:
    backgroundColor: "transparent"
    textColor: "{colors.deep-navy}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "4px 10px"
  input-auth:
    backgroundColor: "transparent"
    textColor: "{colors.deep-navy}"
    rounded: "{rounded.lg}"
    height: "40px"
    padding: "4px 10px"
  select-trigger:
    backgroundColor: "transparent"
    textColor: "{colors.deep-navy}"
    typography: "{typography.body-small}"
    rounded: "{rounded.lg}"
    height: "36px"
    padding: "8px 8px 8px 10px"
  card:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
    typography: "{typography.body-small}"
    rounded: "{rounded.xl}"
    padding: "16px"
  card-small:
    backgroundColor: "{colors.card-white}"
    rounded: "{rounded.xl}"
    padding: "12px"
  dialog:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
    typography: "{typography.body-small}"
    rounded: "{rounded.xl}"
    padding: "16px"
  dropdown-menu:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
    rounded: "{rounded.lg}"
    padding: "4px"
  badge-brand:
    backgroundColor: "{colors.soft-lavender}"
    textColor: "{colors.verified-blue-ink}"
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  badge-sky:
    backgroundColor: "{colors.pale-sky}"
    textColor: "{colors.verified-blue-ink}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  badge-coral:
    backgroundColor: "{colors.warm-coral-soft}"
    textColor: "{colors.warm-coral-ink}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  badge-muted:
    backgroundColor: "{colors.mist-gray}"
    textColor: "{colors.slate-gray}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  badge-verified:
    backgroundColor: "rgb(23 107 67 / 0.12)"
    textColor: "{colors.success-green}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  badge-demo:
    backgroundColor: "rgb(245 181 74 / 0.18)"
    textColor: "{colors.caution-amber-ink}"
    rounded: "{rounded.full}"
    height: "20px"
    padding: "2px 8px"
  answer-count-pill:
    backgroundColor: "{colors.soft-lavender}"
    textColor: "{colors.verified-blue-ink}"
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    padding: "2px 10px"
  no-answers-pill:
    backgroundColor: "transparent"
    textColor: "{colors.slate-gray}"
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    padding: "2px 10px"
  nav-link:
    textColor: "{colors.slate-gray}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "36px"
    padding: "0 12px"
  nav-link-active:
    backgroundColor: "{colors.soft-lavender}"
    textColor: "{colors.verified-blue-ink}"
  tab-bar-item:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.slate-gray}"
    typography: "{typography.caption}"
    height: "56px"
  tab-bar-item-active:
    textColor: "{colors.verified-blue-ink}"
  inbox-switch-item:
    backgroundColor: "{colors.mist-gray}"
    textColor: "{colors.slate-gray}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "0 12px"
  inbox-switch-item-active:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
  footer-link:
    textColor: "{colors.slate-gray}"
    typography: "{typography.body-small}"
    height: "24px"
---

# Design System: UniBridge

## Overview

**Creative North Star: "The Verified Campus — with the warmth of The Common Ground"**

UniBridge should feel like a professionally engineered, trustworthy and modern student networking platform. Credibility, authenticity, clarity and human connection come first, so prospective students feel confident connecting with verified university students. The warmth is real but grown-up: welcoming and approachable without becoming playful, childish, corporate or overly academic.

The system is carried by precise typography, disciplined spacing, neutral backgrounds, restrained brand color, consistent components, and meaningful university and student content. Interface density is calm and task-focused: most text is 14px, surfaces are white or near-white, and one blue marks what can be acted on. Personality comes from real content and exact wording, not from ornament.

This file records two things. The tokens in the frontmatter are what ships today. The North Star and the Do's and Don'ts govern new work. Where today's code falls short of that direction, the gap is listed under Known Drift rather than hidden, so nobody copies it by accident.

**Key Characteristics:**
- One sans-serif family, with hierarchy built from size and weight
- One action color on near-white surfaces, with tints used sparingly
- Borders first, with shadow as a hint
- Crisp, trustworthy components with clearly distinct states
- Verification and data sources labelled in exact, truthful words
- Light by default, with a full dark theme on navy surfaces

## Colors

A restrained palette: navy text on near-white and white surfaces, one saturated blue for action, and small amounts of lavender, sky and coral as supporting tints.

### Primary
- **Verified Blue** (#4263eb): Primary buttons, focus rings, the logo tile, the active tab-bar indicator and unread/request count pills. White text on it reaches 4.98:1. Hovers to **Verified Blue Hover** (#3651d6).
- **Verified Blue Ink** (#3451d1): All blue text: links, selected navigation, link hovers and text on tinted badges and pills.

### Secondary
- **Soft Lavender** (#f0edff): Selected navigation, brand badges, answer-count pills, the secondary button and small icon tiles.
- **Pale Sky** (#e9f4ff): Sky badges and the plain-language "why you might connect" explanation on student cards.

### Tertiary
- **Warm Coral** (#ff806b): Small emphasis only, such as the pilot status dot in the footer and the logo's bridge pillars.
- **Warm Coral Soft** (#ffede9) and **Warm Coral Ink** (#b53a27): The coral badge pair.

### Neutral
- **Deep Navy** (#182338): All primary text.
- **Near-White Page** (#fafbff): The page background. Signed-in pages lay a faint Mist Gray wash (30%) over it, so white cards separate a little more.
- **Card White** (#ffffff): Cards, popovers, dialogs, the site header, the footer and the mobile tab bar.
- **Mist Gray** (#f2f4fa): Quiet fills such as hover states, skeletons, muted badges, tab lists and the phone inbox switch track.
- **Slate Gray** (#5b6478): Secondary text, descriptions, metadata and the "·" metadata separators.
- **Hairline Gray** (#e2e6f0): Dividers and card borders.
- **Field Border Gray** (#7c87a3): Form-field outlines, dark enough (3:1) that fields stay identifiable.

### Semantic
- **Success Green** (#176b43): Verified emails, accepted answers and "verified students ready to help".
- **Alert Red** (#b42f26): Destructive actions and failures.
- **Caution Amber** (#f5b54a) with **Caution Amber Ink** (#6b4100): Demo and unverified data labels, and warning toast text in light mode (dark mode uses the amber itself).
- **Info Blue** (#1a6399): Informational badges and info toast text.

Toasts keep their own text colors mapped to these theme tokens (success, destructive, warning ink, info) rather than the toast library's defaults, which fell below 4.5:1.

### Dark Theme
Every role has a dark counterpart on navy surfaces: page (#0e1424), cards (#151d31), and lighter ink (#93a6ff) for blue text and the focus ring. The button blue stays the same in both themes so white text keeps its contrast.

### Named Rules
**The Ink Rule.** Blue text uses Verified Blue Ink, never raw Verified Blue, because raw blue drops below 4.5:1 on lavender and sky.

**The Coral Is Not Text Rule.** Warm Coral is never used as text on white. Coral text always uses Warm Coral Ink.

**The Green Means Checked Rule.** Success Green is reserved for things that were actually checked or completed. Self-reported affiliations stay muted, and unverified seed data stays amber, so color never implies verification that didn't happen.

## Typography

**Display Font:** Geist (with ui-sans-serif, system-ui, sans-serif)
**Body Font:** Geist (with ui-sans-serif, system-ui, sans-serif)

**Character:** A single modern, neutral sans-serif, self-hosted as a variable font. It reads as precise and engineered, and it stays friendly at small sizes.

### Hierarchy
- **Display** (700, 3rem, 1.1): The landing-page headline only. Steps down to 2.25rem on phones and while the hero is two-column between 1024px and 1280px.
- **Headline** (700, 2.25rem, 1.11): Marketing section headings. Steps down to 1.875rem on phones.
- **Title** (700, 1.875rem, 1.2): Page headings in the app. Steps down to 1.5rem on phones.
- **Section** (600, 1.25rem, 1.4): Section headings inside a page.
- **Card Title** (600, 1.125rem, 1.375): Headings on university, student and question cards, 1rem on phones. The Card primitive's title uses a smaller 1rem at weight 500 and renders a real heading (h2 by default; an `as` prop sets h3, h4 or div so the outline stays in order without changing the look).
- **Body** (400, 1rem, 1.5): Reading text such as descriptions and intros. Long copy, such as university overviews, keeps a readable line length. Text inputs use 16px on phones (so iOS doesn't zoom) and 14px from 768px.
- **Body Small** (400, 0.875rem, 1.43): The default interface text, and by far the most used size.
- **Label** (500, 0.875rem, 1.43): Buttons, navigation and form labels.
- **Caption** (400, 0.75rem, 1.33): Badges, timestamps, source labels and the mobile tab-bar labels (12px, weight 500).

### Named Rules
**The One Family Rule.** Geist carries everything. Hierarchy comes from size and weight, never from a second typeface.

**The Weight Ladder Rule.** Bold (700) is for display, headlines and page titles. Semibold (600) is for section and card headings, medium (500) for labels and controls, and regular (400) for reading text.

## Layout

Pages sit in a centered container with gutters of 16px, 24px and 32px as the screen widens. There are three widths: narrow (768px) for focused reading and forms, default (1152px) for most pages and the footer, and wide (1280px) for the site header and the messages layout.

Spacing follows a 4px base. Gaps of 8px, 12px and 16px do most of the work inside components. Marketing sections are separated by 64px to 80px, with 40px to 48px between a section's heading and its content. App pages use 32px to 40px of vertical padding.

The header is a sticky 64px bar. Below 1024px, signed-in pages gain a fixed 56px bottom tab bar, and the page reserves 96px of bottom padding for it. Directories move from one to two to three columns as space allows. Pages with a sidebar give it a fixed 20rem (320px) column from 1024px up: profiles pair a main column with a 20rem side column, and the member's own profile puts its short facts (completion, details) in that side column. Every public page must fit a 320px screen without sideways scrolling.

**Messages on phones.** The inbox and the Connections page share a two-segment Messages | Requests switch at the top (a Mist Gray track with 40px segments; the current one turns white with the Hint shadow, and a blue count pill shows pending requests). Opening a conversation goes full-bleed under the header: no side gutters, the thread fills the remaining screen height, and the bottom tab bar and its padding are removed so the composer stays in view. A back button returns to the inbox.

**Auth pages.** A two-column split from 1024px: a lavender side panel (logo, tagline and one sentence; on registration also the real verification badge labelled as an example and three privacy promises) beside the form column, capped at 448px. On phones the panel is hidden, the form starts near the top, fields grow to 40px, and the panel's reassurance appears as a small line under the form.

## Elevation & Depth

Depth comes from borders first, with shadow only as a hint. Soft shadows tinted with the navy foreground color suggest that a surface sits above the page, without drawing attention to themselves. Stronger shadows belong to things that truly float over content.

### Shadow Vocabulary
- **Hint** (`box-shadow: 0 1px 2px 0 rgb(24 35 56 / 0.05)`): The most a resting card or button gets.
- **Raised** (`box-shadow: 0 1px 3px 0 rgb(24 35 56 / 0.07), 0 1px 2px -1px rgb(24 35 56 / 0.05)`): Hover on question and university cards, and the active tab.
- **Floating** (`box-shadow: 0 12px 28px -10px rgb(24 35 56 / 0.18), 0 4px 10px -4px rgb(24 35 56 / 0.08)`): Things that float over content: university search suggestions and the "jump to newest" button in a conversation.

### Named Rules
**The Border First Rule.** A border defines the surface. If a card disappears when its shadow is removed, it needs a border, not a bigger shadow.

## Shapes

Corners are curved consistently by role: controls (buttons, inputs, selects, menus, nav links) at 10px, cards, dialogs and shared list surfaces at 14px, and tab triggers and menu items at 8px. The two smallest button sizes keep their corners at 8px. Full rounding is reserved for small labels and people. University monograms sit in rounded square tiles and member initials in circles, because no photos or logos are stored.

### Named Rules
**The Pill Is for Labels Rule.** Full rounding belongs only to badges, filter chips, avatars and status dots. Buttons, inputs and cards keep their defined corners.

## Components

Components should feel crisp and trustworthy: clear edges, predictable sizes and states that are easy to tell apart.

### Buttons
- **Shape:** Gently curved (10px), with 8px corners on the two smallest sizes.
- **Primary:** White on Verified Blue with the Hint shadow, 32px tall by default, 28px small, 40px large and 44px (16px text) for hero actions.
- **Hover / Focus:** Primary darkens to Verified Blue Hover. Focus shows a 3px ring of the focus color at 50% opacity. Pressing nudges the button down 1px. Disabled buttons dim to 50%.
- **Outline:** Navy on white with a hairline border and the Hint shadow, tinting lavender (60%) with a faint blue border on hover.
- **Secondary:** Blue ink on Soft Lavender, deepening by a 10% blue mix on hover.
- **Ghost:** Transparent, filling with Mist Gray on hover.
- **Destructive:** Red text on a light red tint, not a solid red block.
- **Icon buttons:** 32px squares. Where they are the main control on a phone (the notification bell, a conversation's back button, a member's actions menu) they grow to 44px below 640px.

### Chips
- **Style:** Fully rounded, 20px tall, 12px medium text, in brand, sky, coral, success, warning, info and muted tints.
- **State:** Filter chips tint lavender on hover. Status badges are not interactive unless they open a tooltip.
- **University chip:** A 24px outlined pill on the page color with a small lavender circle holding a landmark icon; the border and text turn blue on hover.

### Cards / Containers
- **Corner Style:** 14px.
- **Background:** Card White on the near-white page.
- **Shadow Strategy:** The Hint shadow at rest, per The Border First Rule. Linked cards (questions, universities) shift their border toward blue and take the Raised shadow on hover; they don't move.
- **Border:** Hairline Gray on hand-built cards. The Card primitive, dialogs and shared list surfaces use an equally faint navy ring (8%; 10% on dialogs and menus) instead.
- **Internal Padding:** 16px on the Card primitive (12px at its small size), 20px to 24px on hand-built cards.
- **Card titles** are real headings (see Typography), so lists of cards build a proper outline.

### Inputs / Fields
- **Style:** Transparent fill, Field Border Gray outline, 10px corners. Text fields are 32px tall by default (40px on auth pages), and selects are 36px (28px small).
- **Focus:** The border shifts to the focus color with a 3px ring at 50% opacity.
- **Error / Disabled:** Errors use a red border and ring, with a message below the field. Disabled fields dim to 50% opacity.
- **Password fields:** Include a show/hide toggle and a Caps Lock hint.

### Menus, Dialogs and Toasts
- **Menus and selects:** White, 10px corners, a faint navy ring, 4px inner padding; items are 8px-cornered and fill with Pale Sky on focus.
- **Dialogs:** White, 14px corners, a faint ring and 16px padding, with a Mist Gray footer band for actions. 384px wide from 640px.
- **Toasts:** White with a hairline border and 10px corners; status text uses the theme's success, destructive, warning-ink and info tokens in both themes.

### Navigation
- **Desktop:** A sticky white 64px header with a hairline bottom border. Links are 14px medium Slate Gray, 36px tall, filling Mist Gray on hover. The current page uses Soft Lavender with blue ink.
- **Mobile:** A white bottom tab bar on signed-in pages, with a 20px icon above a 12px medium label in each 56px tab. The current tab uses blue ink and a 2px blue indicator along its top edge. It respects the safe-area inset and hides inside an open conversation. Signed-out visitors get a slide-over menu.
- **Footer:** White with a hairline top border. Column headings are 14px semibold; links are 14px Slate Gray, at least 24px tall, turning blue ink on hover.

### Verification Badge
The signature component. It says exactly what was checked and when: "Verified utdallas.edu email · Mar 2026", in Success Green with a check-badge icon. Unverified members get a muted "Self-reported · Current student" with a dashed circle icon. A tooltip adds the detail and states that UniBridge isn't affiliated with or endorsed by the university. The full form wraps to a second line instead of cutting off the domain or date; the compact form ("Verified email") stays on one line. An `inert` mode drops the tooltip and the tab stop, for places where the badge sits inside a link (inbox rows) or in a labelled example whose text already says what the tooltip would.

### Source Label
A small caption with an info icon that sits beside university facts and names where they came from. Unverified data shows in amber: "Demo data, not yet verified against official sources".

### Metadata Line
Inline metadata ("Maya · Current student at UT Dallas · 2 hours ago") is a wrapping row in which each item draws its own leading Slate Gray "·" separator. The row is pulled 16px left inside a clipping wrapper, so the separator of whichever item starts a line is cut off and a wrapped line never begins or ends on a dangling dot. The wrapper's 4px padding keeps focus rings inside the clip.

### Question Card
Leads with who asked (avatar, name, affiliation, verification badge, time on one metadata line), then the title (the link, stretched over the whole card) and a two-line excerpt, then a footer with the topic badge, university chip and answer count. The count is a lavender pill in blue ink; "No answers yet" is a neutral dashed outline pill in Slate Gray, an invitation rather than an alarm. An accepted answer adds a small green "Accepted answer", and counts never imply that an answer is correct. It comes in two forms: the `/questions` directory uses a `row` variant, rows divided by hairlines inside one shared white surface that fill Mist Gray (50%) on hover; everywhere else it is a standalone card.

## Do's and Don'ts

### Do:
- **Do** build new surfaces from neutrals first: Near-White Page, Card White and Mist Gray.
- **Do** keep brand color restrained: Verified Blue for actions, and tints for small, meaningful labels and selected states.
- **Do** define surfaces with a Hairline Gray border, adding at most the Hint shadow.
- **Do** show real university and student content, or plainly say there is none yet.
- **Do** state exactly what was verified and when, and label demo or unverified data.
- **Do** keep motion functional, between 150ms and 250ms, and respect reduced-motion settings.
- **Do** meet WCAG 2.1 AA contrast in both light and dark themes.

### Don't:
- **Don't** use generic AI-generated SaaS aesthetics.
- **Don't** add floating decorative cards.
- **Don't** use excessive pastel backgrounds.
- **Don't** use oversized rounded corners. Nothing new should exceed the current card radius, and existing larger corners are listed as drift below.
- **Don't** use gradients.
- **Don't** add unnecessary animations.
- **Don't** drift into playful, childish, corporate or overly academic styling.
- **Don't** fabricate students, activity, statistics, reviews or verification.

### Known Drift
The shipped frontend predates this direction in these places. Don't copy these patterns into new work. They stay until someone chooses to change them.
- **Pastel backgrounds:** The lavender side panel on desktop sign-in and registration pages (`app/(auth)/layout.tsx`). The lavender "Know your university?" callout panel beside the Q&A list (`components/questions/questions-directory.tsx`). Marketing pages keep one lavender band each on purpose, for verification and privacy (`components/marketing/section.tsx`, used by `components/marketing/sections.tsx` and `app/(public)/how-it-works/page.tsx`).
- **Large corners:** The first-question illustration tile uses 18px, above the 14px card radius (`components/questions/first-question.tsx`).
- **Eyebrows above page titles:** "Community Q&A" above the /questions heading (`components/questions/questions-directory.tsx`) and "University directory" above /universities (`app/(public)/universities/page.tsx`), both through the `eyebrow` slot of `components/layout/page-header.tsx`. The title already says where you are; don't add eyebrows to new pages.
- **Header and page edges don't line up:** The site header uses the wide container (1280px, `components/layout/site-header.tsx`), while most pages and the footer use the default (1152px, `components/layout/container.tsx`, `components/layout/site-footer.tsx`). At 1440px wide the logo starts 64px left of the page content.
- **Untinted menu shadows:** Dropdown menus and select popovers use a generic black-tinted medium shadow instead of the navy-tinted Floating shadow (`components/ui/dropdown-menu.tsx`, `components/ui/select.tsx`).
