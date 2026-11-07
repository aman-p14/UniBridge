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
  sm: "7.2px"
  md: "9.6px"
  lg: "12px"
  xl: "16.8px"
  2xl: "21.6px"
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
  button-primary-hero:
    backgroundColor: "{colors.verified-blue}"
    textColor: "{colors.on-primary}"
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
  input:
    backgroundColor: "transparent"
    textColor: "{colors.deep-navy}"
    rounded: "{rounded.lg}"
    height: "32px"
    padding: "4px 10px"
  select-trigger:
    backgroundColor: "transparent"
    textColor: "{colors.deep-navy}"
    typography: "{typography.body-small}"
    rounded: "{rounded.lg}"
    height: "36px"
  card:
    backgroundColor: "{colors.card-white}"
    textColor: "{colors.deep-navy}"
    typography: "{typography.body-small}"
    rounded: "{rounded.xl}"
    padding: "16px"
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
  nav-link:
    textColor: "{colors.slate-gray}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
    height: "36px"
    padding: "0 12px"
  nav-link-active:
    backgroundColor: "{colors.soft-lavender}"
    textColor: "{colors.verified-blue-ink}"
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
- **Verified Blue** (#4263eb): Primary buttons, focus rings, the logo tile and the active tab indicator. White text on it reaches 4.98:1. Hovers to **Verified Blue Hover** (#3651d6).
- **Verified Blue Ink** (#3451d1): All blue text: links, eyebrows, selected navigation and text on tinted badges.

### Secondary
- **Soft Lavender** (#f0edff): Selected navigation, brand badges and the secondary button. Also used for icon tiles.
- **Pale Sky** (#e9f4ff): Sky badges and the plain-language "why you might connect" explanation on student cards.

### Tertiary
- **Warm Coral** (#ff806b): Small emphasis only, such as the pilot status dot and the logo's bridge pillars.
- **Warm Coral Soft** (#ffede9) and **Warm Coral Ink** (#b53a27): The coral badge pair, and "No answers yet" on question cards.

### Neutral
- **Deep Navy** (#182338): All primary text.
- **Near-White Page** (#fafbff): The page background.
- **Card White** (#ffffff): Cards, popovers, the site header and the mobile tab bar.
- **Mist Gray** (#f2f4fa): Quiet fills such as hover states, skeletons and muted badges.
- **Slate Gray** (#5b6478): Secondary text, descriptions and metadata.
- **Hairline Gray** (#e2e6f0): Dividers and card borders.
- **Field Border Gray** (#7c87a3): Form-field outlines, dark enough (3:1) that fields stay identifiable.

### Semantic
- **Success Green** (#176b43): Verified emails, accepted answers and "verified students ready to help".
- **Alert Red** (#b42f26): Destructive actions and failures.
- **Caution Amber** (#f5b54a) with **Caution Amber Ink** (#6b4100): Demo and unverified data labels.
- **Info Blue** (#1a6399): Informational badges.

### Dark Theme
Every role has a dark counterpart on navy surfaces: page (#0e1424), cards (#151d31), and lighter ink (#93a6ff) for blue text. The button blue stays the same in both themes so white text keeps its contrast.

### Named Rules
**The Ink Rule.** Blue text uses Verified Blue Ink, never raw Verified Blue, because raw blue drops below 4.5:1 on lavender and sky.

**The Coral Is Not Text Rule.** Warm Coral is never used as text on white. Coral text always uses Warm Coral Ink.

**The Green Means Checked Rule.** Success Green is reserved for things that were actually checked or completed. Self-reported affiliations stay muted, and unverified seed data stays amber, so color never implies verification that didn't happen.

## Typography

**Display Font:** Geist (with ui-sans-serif, system-ui, sans-serif)
**Body Font:** Geist (with ui-sans-serif, system-ui, sans-serif)

**Character:** A single modern, neutral sans-serif, self-hosted as a variable font. It reads as precise and engineered, and it stays friendly at small sizes.

### Hierarchy
- **Display** (700, 3rem, 1.1): The landing-page headline only. Steps down to 2.25rem on phones.
- **Headline** (700, 2.25rem, 1.11): Marketing section headings. Steps down to 1.875rem on phones.
- **Title** (700, 1.875rem, 1.2): Page headings in the app. Steps down to 1.5rem on phones.
- **Section** (600, 1.25rem, 1.4): Section headings inside a page.
- **Card Title** (600, 1.125rem, 1.375): Headings on university, student and question cards. Card primitives use a smaller 1rem at weight 500.
- **Body** (400, 1rem, 1.5): Reading text such as descriptions and intros. Long copy, such as university overviews, keeps a readable line length.
- **Body Small** (400, 0.875rem, 1.43): The default interface text, and by far the most used size.
- **Label** (500, 0.875rem, 1.43): Buttons, navigation and form labels.
- **Caption** (400, 0.75rem, 1.33): Badges, timestamps and source labels.

### Named Rules
**The One Family Rule.** Geist carries everything. Hierarchy comes from size and weight, never from a second typeface.

**The Weight Ladder Rule.** Bold (700) is for display, headlines and page titles. Semibold (600) is for section and card headings, medium (500) for labels and controls, and regular (400) for reading text.

## Layout

Pages sit in a centered container with gutters of 16px, 24px and 32px as the screen widens. There are three widths: narrow (768px) for focused reading and forms, default (1152px) for most pages, and wide (1280px) for the site header.

Spacing follows a 4px base. Gaps of 8px, 12px and 16px do most of the work inside components. Marketing sections are separated by 64px to 80px, with 40px to 48px between a section's heading and its content. App pages use 32px to 40px of vertical padding.

The header is a sticky 64px bar. Below 1024px, signed-in pages gain a fixed 56px bottom tab bar. Directories move from one to two to three columns as space allows, and pages with a sidebar give it a fixed width from 1024px up. Every public page must fit a 320px screen without sideways scrolling.

## Elevation & Depth

Depth comes from borders first, with shadow only as a hint. Soft shadows tinted with the navy foreground color suggest that a surface sits above the page, without drawing attention to themselves. Stronger shadows belong to things that truly float over content.

### Shadow Vocabulary
- **Hint** (`box-shadow: 0 1px 2px 0 rgb(24 35 56 / 0.05)`): The most a resting card or button gets.
- **Raised** (`box-shadow: 0 1px 3px 0 rgb(24 35 56 / 0.07), 0 1px 2px -1px rgb(24 35 56 / 0.05)`): Slightly stronger hover and preview surfaces.
- **Floating** (`box-shadow: 0 12px 28px -10px rgb(24 35 56 / 0.18), 0 4px 10px -4px rgb(24 35 56 / 0.08)`): Popovers such as search suggestions.

### Named Rules
**The Border First Rule.** A border defines the surface. If a card disappears when its shadow is removed, it needs a border, not a bigger shadow.

## Shapes

Corners are curved consistently by role: controls at 12px, cards at about 17px. Full rounding is reserved for small labels and people. University monograms sit in rounded square tiles and member initials in circles, because no photos or logos are stored.

### Named Rules
**The Pill Is for Labels Rule.** Full rounding belongs only to badges, filter chips, avatars and status dots. Buttons, inputs and cards keep their defined corners.

## Components

Components should feel crisp and trustworthy: clear edges, predictable sizes and states that are easy to tell apart.

### Buttons
- **Shape:** Gently curved (12px), with smaller corners on the two smallest sizes.
- **Primary:** White on Verified Blue, 32px tall by default, 40px at large and 44px for hero actions.
- **Hover / Focus:** Primary darkens to Verified Blue Hover. Focus shows a 3px ring of the focus color at 50% opacity. Pressing nudges the button down 1px.
- **Outline:** Navy on white with a hairline border, tinting lavender on hover.
- **Secondary:** Blue ink on Soft Lavender.
- **Ghost:** Transparent, filling with Mist Gray on hover.
- **Destructive:** Red text on a light red tint, not a solid red block.

### Chips
- **Style:** Fully rounded, 20px tall, 12px medium text, in brand, sky, coral, success, warning, info and muted tints. Filter chips on the landing page are white, 32px tall, with a hairline border.
- **State:** Filter chips tint lavender on hover. Status badges are not interactive unless they open a tooltip.

### Cards / Containers
- **Corner Style:** About 17px.
- **Background:** Card White on the near-white page.
- **Shadow Strategy:** The Hint shadow at most, per The Border First Rule.
- **Border:** Hairline Gray on hand-built cards. The Card primitive uses an equally faint navy ring instead.
- **Internal Padding:** 16px to 24px, depending on density.

### Inputs / Fields
- **Style:** Transparent fill, Field Border Gray outline, 12px corners. Text fields are 32px tall by default, and selects and pickers are 36px.
- **Focus:** The border shifts to the focus color with a 3px ring at 50% opacity.
- **Error / Disabled:** Errors use a red border and ring, with a message below the field. Disabled fields dim to 50% opacity.
- **Password fields:** Include a show/hide toggle and a Caps Lock hint.

### Navigation
- **Desktop:** A sticky white 64px header with a hairline bottom border. Links are 14px medium Slate Gray, 36px tall, filling Mist Gray on hover. The current page uses Soft Lavender with blue ink.
- **Mobile:** A white bottom tab bar on signed-in pages, with an icon above a small label. The current tab uses blue ink and a 2px blue indicator along its top edge. Signed-out visitors get a slide-over menu.

### Verification Badge
The signature component. It says exactly what was checked and when: "Verified utdallas.edu email · Mar 2026", in Success Green with a check-badge icon. Unverified members get a muted "Self-reported · Current student" with a dashed circle icon. A tooltip adds the detail and states that UniBridge isn't affiliated with or endorsed by the university.

### Source Label
A small caption with an info icon that sits beside university facts and names where they came from. Unverified data shows in amber: "Demo data, not yet verified against official sources".

### Question Card
Leads with who asked (avatar, name, affiliation, time), then the title and excerpt, then a footer with the topic badge, university chip and answer count. "No answers yet" is shown plainly in coral, and counts never imply that an answer is correct.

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
- **Pastel backgrounds:** Sky and lavender section bands (`components/marketing/section.tsx`), tinted card banners (`components/universities/university-card.tsx`, `components/students/student-card.tsx`) and the lavender sign-in panel (`app/(auth)/layout.tsx`).
- **Large corners:** Cards at about 17px across the app, and panels at about 22px in the hero preview, How it works previews, closing call to action and first-question art.
- **Floating decorative cards:** The hero preview (`components/marketing/app-preview.tsx`), How it works previews (`components/marketing/journey.tsx`), the sign-in panel preview, the sample students on the landing page (`components/marketing/sections.tsx`) and the generic campus scene (`components/universities/campus-illustration.tsx`). The mock-ups are labelled as illustrative, but they are still decoration.
- **Hover lift:** University cards move up 2px and take the Floating shadow on hover, which is stronger than a hint.
