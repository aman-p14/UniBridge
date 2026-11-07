# UniBridge Web

Next.js 16 (App Router, Cache Components) frontend for UniBridge. Architecture and conventions:
[`docs/frontend.md`](../docs/frontend.md) and [`docs/frontend-conventions.md`](../docs/frontend-conventions.md).
This Next.js version has breaking changes; check its docs in `node_modules/next/dist/docs/` before changing framework code.

## Requirements

- Node.js **24** (`.nvmrc`). If `node` isn't on your PATH: `export PATH="$HOME/.local/node/bin:$PATH"`.
- The API running locally (see [`backend/README.md`](../backend/README.md)), by default on `http://localhost:8000`.

## Setup & run

```bash
cd frontend
npm ci
cp .env.example .env.local   # optional: the defaults already point at http://localhost:8000
npm run dev                  # http://localhost:3000
```

The browser only talks to this origin: `proxy.ts` forwards `/api/v1/*` to `API_PROXY_TARGET`
(and never forwards `/api/v1/dev/*`). Server components fetch public data from
`API_INTERNAL_URL` without cookies.

| Variable | Default | Purpose |
| --- | --- | --- |
| `API_PROXY_TARGET` | `http://localhost:8000` | Where `proxy.ts` sends `/api/v1/*` |
| `API_INTERNAL_URL` | `http://localhost:8000` | Server-side fetches for public pages (SSR) |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | Metadata base URL (the only browser-exposed variable) |
| `API_PROXY_SECRET` | unset | Must equal the API's `PROXY_SHARED_SECRET`; required in production |

## Messaging UI

* `/messages` (inbox + open conversation side by side on desktop; inbox, then the conversation
  with a back button, on phones) and `/messages/<id>`. **Message** appears on a connected
  member's profile and connection card only (`viewer_context.can_message`).
* Data comes from `hooks/use-messages.ts`: REST + polling (thread every 4 s from the last `seq`,
  inbox every 15 s, unread badge every 30 s; paused in background tabs). Pages merge by `seq`,
  so polls and retries never duplicate a message. Each send carries a `client_message_id` that is
  reused when the same text is retried, so a lost response can't store a message twice. A message
  shows only after the API stored it; on failure the draft stays with an explanation.
* Text is rendered as plain text. Report a message from its **Report** action (consent required).
  Admins read reported messages from the report page after stating a reason.

## Q&A UI

* `/questions` (search and filters in the URL), `/questions/<id>` (answers, helpful votes, the
  asker's accepted answer, save, report) and `/questions/ask` (sign-in required). University pages
  show recent questions with **Ask a question**; profiles show public contributions.
* Data comes from `hooks/use-questions.ts`; controls follow the API's `viewer` permissions. Rules:
  `../docs/architecture.md` D47–D52, details: `../docs/frontend.md` (Q&A UI).

## Safety and moderation UI

* Members: **More actions** on a profile (Report, Block), **Report** on questions and answers,
  `/settings/blocked` (unblock).
* Staff: `/admin` (overview, report queue and detail, members, activity/audit log). These pages
  render only for active moderators and admins, and every `/api/v1/admin/*` call is checked by
  the API. Staff roles are granted with `python -m app.scripts.create_admin` (backend README).

## Checks

```bash
npm run lint
npm run typecheck   # run `npx next typegen` first if you added routes (PageProps/LayoutProps types)
npm test            # Vitest unit/component tests in tests/
npm run build
npm run e2e         # Playwright journeys (e2e/); starts its own API :8001 + web :3100 on database unibridge_e2e
npm run e2e:cross   # Firefox + phone emulation smoke (after `npx playwright install firefox`); e2e:webkit needs macOS 15+
npm run gen:api     # regenerate lib/api/schema.d.ts after the API's openapi.json changes
```

See `../UNIBRIDGE_LOCAL_SETUP.md` (§11) for how the E2E suite isolates its servers and data.
