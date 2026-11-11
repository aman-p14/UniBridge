"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight, Inbox, Search, Send, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useDeferredValue, useId, useState, type ReactNode } from "react";

import { ConnectionActions } from "@/components/connections/connection-actions";
import { Container } from "@/components/layout/container";
import { MessageButton } from "@/components/messages/message-button";
import { PageHeader } from "@/components/layout/page-header";
import { VerificationBadge } from "@/components/shared/badges";
import { Pagination } from "@/components/shared/pagination";
import { RelativeTime } from "@/components/shared/relative-time";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { MemberAccessError, VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { affiliationLine, MemberIdentity } from "@/components/students/student-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { ConnectionOut, ConnectionRequestOut, UserSummary } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { CONNECTION_REASON_LABELS, label } from "@/lib/labels";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 10;
const TABS = ["received", "sent", "connections"] as const;
type Tab = (typeof TABS)[number];

/** Identity linking to the profile (masked members have no profile link). */
function Member({ user }: { user: UserSummary }) {
  if (user.masked) return <MemberIdentity user={user} />;
  return (
    <Link href={`/students/${user.id}`} className="block min-w-0 rounded-md hover:text-primary-ink focus-visible:outline-2">
      <MemberIdentity user={user} />
    </Link>
  );
}

/** Their university relationship, and exactly what was verified: the basis for accepting a request. */
function Affiliation({ user }: { user: UserSummary }) {
  if (user.masked || !user.affiliation) return null;
  const line = affiliationLine(user.affiliation);
  return (
    <div className="space-y-1.5">
      {line ? <p className="text-sm">{line}</p> : null}
      <VerificationBadge affiliation={user.affiliation} />
    </div>
  );
}

function ListItem({ children, actions }: { children: ReactNode; actions: ReactNode }) {
  return (
    <li className="flex flex-col gap-4 rounded-xl border bg-card p-5 shadow-xs sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-2">{children}</div>
      <div className="shrink-0">{actions}</div>
    </li>
  );
}

function RequestDetails({ request }: { request: ConnectionRequestOut }) {
  const university = request.university;
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {label(CONNECTION_REASON_LABELS, request.reason)}
        {university ? ` · ${university.short_name || university.name}` : null}
        {" · "}
        <RelativeTime value={request.created_at} />
      </p>
      {request.message ? <p className="text-sm whitespace-pre-line text-pretty">{request.message}</p> : null}
      {request.question ? (
        <p className="border-l-2 pl-3 text-sm whitespace-pre-line">
          <span className="font-medium">Question: </span>
          {request.question}
        </p>
      ) : null}
    </>
  );
}

function usePagedQuery<T>(key: readonly unknown[], fetcher: (offset: number) => Promise<T>) {
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: [...key, offset],
    queryFn: () => fetcher(offset),
    placeholderData: keepPreviousData,
  });
  return { query, offset, setOffset };
}

function requestsQuery(direction: "incoming" | "outgoing", offset: number, limit = PAGE_SIZE) {
  return unwrap(api.GET("/api/v1/connections/requests", { params: { query: { direction, limit, offset } } }));
}

function RequestList({ direction }: { direction: "incoming" | "outgoing" }) {
  const { query, setOffset } = usePagedQuery(qk.connections.requests({ direction, limit: PAGE_SIZE }), (offset) =>
    requestsQuery(direction, offset),
  );
  const incoming = direction === "incoming";
  if (query.isLoading) return <CardListSkeleton count={2} />;
  if (query.isError) return <MemberAccessError error={query.error} onRetry={() => void query.refetch()} />;
  const page = query.data;
  if (!page || page.items.length === 0) {
    return (
      <EmptyState
        icon={incoming ? Inbox : Send}
        title={incoming ? "No requests waiting for you" : "No pending requests"}
        description={
          incoming
            ? "When someone asks to connect, their request shows up here and in your notifications."
            : "Requests you send stay here until the other member accepts or declines them."
        }
        action={
          <Button variant="outline" asChild>
            <Link href="/students">Find students</Link>
          </Button>
        }
      />
    );
  }
  return (
    <div className="space-y-4">
      <ul className={cn("space-y-3 transition-opacity", query.isPlaceholderData && "opacity-60")} aria-busy={query.isFetching}>
        {page.items.map((request) => (
          <ListItem
            key={request.id}
            actions={
              <ConnectionActions
                userId={request.user.id}
                name={request.user.masked ? "this member" : request.user.display_name}
                noteShown // the reason and note are right beside the buttons in this list
                state={{
                  connection_status: incoming ? "pending_incoming" : "pending_outgoing",
                  pending_request_id: request.id,
                }}
              />
            }
          >
            <Member user={request.user} />
            <Affiliation user={request.user} />
            <RequestDetails request={request} />
          </ListItem>
        ))}
      </ul>
      <Pagination total={page.total} limit={page.limit} offset={page.offset} onChange={setOffset} />
    </div>
  );
}

function ConnectionItem({ connection }: { connection: ConnectionOut }) {
  const { user } = connection;
  return (
    <ListItem
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {!user.masked ? (
            <MessageButton userId={user.id} name={user.display_name} conversationId={connection.conversation_id} />
          ) : null}
          <ConnectionActions
            userId={user.id}
            name={user.masked ? "this member" : user.display_name}
            state={{ connection_status: "connected", connection_id: connection.id }}
          />
        </div>
      }
    >
      <Member user={user} />
      <Affiliation user={user} />
      <p className="text-sm text-muted-foreground">Connected since {formatDate(connection.created_at)}</p>
      {!user.masked ? (
        <Link
          href={`/students/${user.id}`}
          className="inline-flex items-center gap-1 text-sm font-medium text-primary-ink hover:underline"
        >
          View profile <ArrowRight className="size-3.5" aria-hidden="true" />
          <span className="sr-only">of {user.display_name}</span>
        </Link>
      ) : null}
    </ListItem>
  );
}

function ConnectionList() {
  const searchId = useId();
  const [text, setText] = useState("");
  const q = useDeferredValue(text.trim());
  const { query, setOffset } = usePagedQuery(qk.connections.list({ q, limit: PAGE_SIZE }), (offset) =>
    unwrap(api.GET("/api/v1/connections", { params: { query: { q: q || undefined, limit: PAGE_SIZE, offset } } })),
  );
  const page = query.data;
  let body: ReactNode;
  if (query.isLoading) body = <CardListSkeleton count={2} />;
  else if (query.isError) body = <MemberAccessError error={query.error} onRetry={() => void query.refetch()} />;
  else if (!page || page.items.length === 0) {
    body = q ? (
      <EmptyState icon={Search} title="No connections match" description={`Nobody in your connections is called "${q}".`} />
    ) : (
      <EmptyState
        icon={Users}
        title="No connections yet"
        description="Find students who share your universities, majors and interests, and send them a request."
        action={
          <Button asChild>
            <Link href="/students">Find students</Link>
          </Button>
        }
      />
    );
  } else {
    body = (
      <div className="space-y-4">
        <ul className={cn("space-y-3 transition-opacity", query.isPlaceholderData && "opacity-60")} aria-busy={query.isFetching}>
          {page.items.map((connection) => (
            <ConnectionItem key={connection.id} connection={connection} />
          ))}
        </ul>
        <Pagination total={page.total} limit={page.limit} offset={page.offset} onChange={setOffset} />
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div className="relative max-w-sm">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <label htmlFor={searchId} className="sr-only">
          Search your connections
        </label>
        <Input
          id={searchId}
          type="search"
          value={text}
          maxLength={100}
          placeholder="Search by name"
          className="pl-8"
          onChange={(event) => {
            setText(event.target.value);
            setOffset(0);
          }}
        />
      </div>
      {body}
    </div>
  );
}

/** Pending-request count for a tab label (one tiny query per direction). */
function useRequestCount(direction: "incoming" | "outgoing", enabled: boolean) {
  const query = useQuery({
    queryKey: qk.connections.requests({ direction, count: true }),
    queryFn: () => requestsQuery(direction, 0, 1),
    enabled,
  });
  return query.data?.total;
}

/**
 * Phones only: Messages and Requests side by side, so requests are reachable from the Messages
 * tab (the tab bar has no room for a sixth item). Two links, not ARIA tabs: each one changes the
 * page. The count is pending incoming requests, from the same query as the Received tab (no extra
 * request); on the connections page itself the Received tab already shows it, so it isn't repeated.
 */
export function InboxSwitch({ current, className }: { current: "messages" | "requests"; className?: string }) {
  const { data: me } = useMe();
  const pending = useRequestCount("incoming", Boolean(me?.email_verified)) ?? 0;
  const items = [
    { key: "messages", href: "/messages", label: "Messages", count: 0 },
    { key: "requests", href: "/connections?tab=received", label: "Requests", count: current === "requests" ? 0 : pending },
  ] as const;
  return (
    <nav aria-label="Messages and connections" className={cn("lg:hidden", className)}>
      <ul className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1">
        {items.map((item) => {
          const active = current === item.key;
          return (
            <li key={item.key}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex min-h-10 items-center justify-center gap-2 rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-2",
                  active && "bg-card text-foreground shadow-xs",
                )}
              >
                {item.label}
                {item.count ? (
                  <span className="rounded-full bg-primary px-1.5 text-xs leading-5 font-semibold text-primary-foreground tabular-nums">
                    <span aria-hidden="true">{item.count > 99 ? "99+" : item.count}</span>
                    <span className="sr-only">{item.count === 1 ? ", 1 pending request" : `, ${item.count} pending requests`}</span>
                  </span>
                ) : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function Count({ value }: { value: number | undefined }) {
  if (!value) return null;
  return <span className="rounded-full bg-primary px-1.5 text-xs leading-5 font-semibold text-primary-foreground tabular-nums">{value}</span>;
}

export function ConnectionsView() {
  const { data: me } = useMe();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const requested = searchParams.get("tab");
  const tab: Tab = (TABS as readonly string[]).includes(requested ?? "") ? (requested as Tab) : "connections";
  const verified = Boolean(me?.email_verified);
  const received = useRequestCount("incoming", verified);
  const sent = useRequestCount("outgoing", verified);

  return (
    <Container className="py-8 sm:py-10">
      <InboxSwitch current="requests" className="-mt-4 mb-5 sm:-mt-6" />
      <PageHeader
        title="Connections"
        description="Requests you've received and sent, and the students you're connected with. Only you see this page."
      />
      {me && !me.email_verified ? (
        <VerifyEmailPrompt />
      ) : (
        <Tabs
          value={tab}
          onValueChange={(value) => router.replace(value === "connections" ? pathname : `${pathname}?tab=${value}`, { scroll: false })}
        >
          <TabsList>
            <TabsTrigger value="received">
              <Inbox /> Received <Count value={received} />
            </TabsTrigger>
            <TabsTrigger value="sent">
              <Send /> Sent <Count value={sent} />
            </TabsTrigger>
            <TabsTrigger value="connections">
              <Users /> Connections
            </TabsTrigger>
          </TabsList>
          <TabsContent value="received" className="pt-4">
            <RequestList direction="incoming" />
          </TabsContent>
          <TabsContent value="sent" className="pt-4">
            <RequestList direction="outgoing" />
          </TabsContent>
          <TabsContent value="connections" className="pt-4">
            <ConnectionList />
          </TabsContent>
        </Tabs>
      )}
    </Container>
  );
}
