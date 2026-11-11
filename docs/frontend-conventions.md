# Frontend Implementation Conventions

Next.js **16.4** (App Router, React 19.3, Turbopack, **Cache Components enabled**), Tailwind CSS
v4, shadcn/ui (Radix, `radix-nova` style), TanStack Query v5, React Hook Form + Zod v4,
openapi-fetch with generated types. This Next.js version has breaking
changes; its docs are in `frontend/node_modules/next/dist/docs/`. Commands need Node 24:
`export PATH="$HOME/.local/node/bin:$PATH"`.

## 1. Next.js 16 rules that break the build if ignored

* **Cache Components**: anything reading request-time data (`params`, `searchParams`,
  `cookies()`, `headers()`, or an uncached fetch) must sit **inside `<Suspense>`**. Pages stay
  thin synchronous shells that render `<Suspense fallback={<Skeleton…/>}><Content params={params}/></Suspense>`.
* **No `new Date()` (current time), `Date.now()`, `Math.random()` or `crypto.randomUUID()`
  during render, in server *or* client components.** Prerendering fails with
  "blocking-prerender-current-time". Read them in `useEffect`/event handlers (see
  `RelativeTime`, `CurrentYear`) or inside a `<Suspense>`-wrapped request-time component.
* Client components that call `useSearchParams()` must be rendered inside `<Suspense>`.
* `params` and `searchParams` are **Promises**: `const { slug } = await params`. Page and layout
  props can use the global helpers `PageProps<"/universities/[slug]">` and `LayoutProps<"/…">`.
* Middleware is now **`proxy.ts`** (already written; don't add `middleware.ts`).
* Server components must never import client-only modules, and vice versa (`"use client"` at
  the top of interactive files).

## 2. Data fetching

* **Client data** (authenticated or interactive): TanStack Query + the typed client:
  ```ts
  const query = useQuery({
    queryKey: qk.universities.list(params),
    queryFn: () => unwrap(api.GET("/api/v1/universities", { params: { query: params } })),
  });
  ```
  Path strings must match `lib/api/schema.d.ts` exactly (generated from FastAPI; regenerate with
  `npm run gen:api` after `openapi.json` changes). **Never hand-write response types**: import
  aliases from `lib/api/types.ts` (add an alias there if one is missing; it is a shared file, so
  append only).
* Query keys come only from `lib/api/query-keys.ts` (add entries there; append only).
* Mutations: `useMutation({ mutationFn: (v) => unwrap(api.POST(...)), onSuccess: () =>
  queryClient.invalidateQueries({ queryKey: … }) })`. Use optimistic updates for toggles
  (save, mark-read), with rollback on error.
* **Public SSR data** (universities, questions, for SEO): server components inside `<Suspense>`
  call `safeServerData(serverApi.GET(...))` from `lib/api/server.ts`. These calls never send
  cookies, so SSR output is never personalized. Render a friendly fallback if `data === null`
  (the API may be down; the build never needs the API). Personal state (is_saved,
  my_membership) is fetched client-side after hydration.
* Polling (no WebSockets in the MVP): open thread every 4 s (`after_seq` sync), conversation
  list and unread counts every 20 s, notifications every 30 s. TanStack pauses polling in
  background tabs.
* Auth state: `useMe()` (`hooks/use-me.ts`) returns `Me | null`. Guards: `(app)` routes are
  wrapped by `AuthGuard` (redirects to `/login?next=` or `/onboarding`). Use `safeNextPath()`
  for every redirect target taken from the URL.

## 3. Forms

* React Hook Form + `zodResolver(schema)`. Zod schemas live in `lib/validation/<area>.ts` and
  mirror backend limits (lengths, enums, required fields).
* On submit errors call `applyApiErrors(form, error)` (`lib/forms.ts`): field errors map onto
  fields; others show in a root alert. Non-form actions use `toastError(error)`.
* Use shadcn `Field`, `FieldLabel`, `FieldDescription` and `FieldError` (`components/ui/field.tsx`).
  Every input has a visible label; required/optional is explicit; submit buttons show a spinner
  and disable while pending.

## 4. UI states & design

* Every data view handles **loading** (shape-matched skeletons from `components/shared/states.tsx`),
  **empty** (`EmptyState` with a helpful next action), **error** (`ErrorState` with retry) and
  **success** (sonner `toast.success(...)` for mutations).
* Use design tokens only (`bg-card`, `text-muted-foreground`, `bg-brand-soft`, `text-primary`,
  `border`, …), never raw hex values or arbitrary palette colors. Radius: cards `rounded-xl`,
  pills `rounded-full`. Subtle elevation: `shadow-xs` at rest; a card that is itself a link may tint its
  border and take `shadow-sm` on hover (no lift). See `DESIGN.md`. Motion: `transition-*`
  150–250 ms; the global CSS respects reduced motion.
* Layout primitives: `Container` (`size="narrow" | "default" | "wide"`) and `PageHeader`.
  Typography: headings use `font-heading` (Geist) automatically. Use
  `text-primary-ink` (not `text-primary`) for links and accent text; `bg-primary` pairs with
  `text-primary-foreground`.
* Shared components to reuse, not re-implement: `UserAvatar`, `VerificationBadge`, `DemoBadge`,
  `SourceLabel`, `RelativeTime`, `Pagination`, `ConfirmDialog`, `EmptyState`, `ErrorState`,
  `CardListSkeleton`/`GridSkeleton`/`LineSkeleton`, `NotificationItem`.
* Members: when `UserSummary.masked` or `PublicAuthor.masked` is true, render "UniBridge member"
  with no link. `PublicAuthor.id` null means no profile link. `author: null` means "Former member".
* Accessibility: semantic landmarks, labelled controls, `aria-current` on nav, `aria-live="polite"`
  on new-message regions, visible focus rings (built into shadcn), keyboard-operable dialogs and
  menus (Radix), and AA contrast in both themes. Icon-only buttons need `aria-label`.
* Responsive: mobile-first. Test 375 px, 768 px and 1280 px. The mobile tab bar is 56 px plus the
  safe area; the `(app)` layout pads `main` by 96 px below 1024 px. An open conversation on a phone
  hides the tab bar and drops that padding (`data-thread-open`, read with `group-has-*` in the layout).
* One primary (solid) action per view or header; destructive and rare actions (remove connection,
  report, block) live in the "…" menu or behind `ConfirmDialog`. On phones, icon-only buttons in
  headers and threads are `max-sm:size-11` (44 px); text and footer links are at least 24 px tall.
* `CardTitle` renders a heading: h2 by default, `as="h3"` when the card sits under a section h2.
* Inline metadata separated by "·" uses `<span class="meta-line"><span class="meta-items">…</span></span>`
  with one element per item; never type "·" between flex items (it dangles when the line wraps).
* `VerificationBadge` is a focusable tooltip trigger; inside a link or a stretched-link card use
  `inert` so there's no nested interactive element.

## 5. Honesty & privacy rules in UI

* No fabricated testimonials, statistics, partnerships, endorsements or ratings. Examples on
  marketing pages carry a visible "Example · sample data" label, use clearly fictional names marked
  "(example)" and the `sample.edu` domain, and follow the real interface. The homepage shows live
  data only, apart from its labelled badge example.
* University facts show `SourceLabel` with their `data_source`.
* Verification wording is exact: "Verified utdallas.edu email · Mar 2026", or "Self-reported".
  Never "Verified student".
* Match scores are never shown as a number, a percentage or "compatibility": they only order
  results. Cards say what is shared instead ("3 things in common"), counted from the API's
  `match_reasons` and shared courses and interests; complementary matches such as mentorship
  aren't counted as shared.
* Q&A says answers come from students' own experience and aren't official information from the
  university; an accepted answer reads "Accepted by the person who asked", and counts never call an
  answer correct.
* Never display other members' emails. Never render user content as HTML
  (no `dangerouslySetInnerHTML`). External links: `rel="nofollow noopener noreferrer ugc"`, and
  the link text shows the hostname.
* Token pages (`/verify-email`, `/reset-password`, `/verify-university`, `/confirm-email-change`)
  read the token from `window.location.hash`, then remove it with `history.replaceState`.

## 6. Testing

* Vitest + Testing Library (`npm test`). Tests live next to features as `*.test.tsx` or in
  `tests/`. Test form validation, conditional rendering of states, and component logic; mock
  `@/lib/api/client` with `vi.mock`.
* `npm run typecheck` and `npm run lint` must pass. Don't run `next build` concurrently with
  other heavy jobs (8 GB machine).
