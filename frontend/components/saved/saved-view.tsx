"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bookmark, GraduationCap } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { QuestionCard } from "@/components/questions/question-card";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState, ErrorState, GridSkeleton } from "@/components/shared/states";
import { MemberAccessError, VerifyEmailPrompt } from "@/components/students/member-access-gate";
import { affiliationLine, MemberIdentity } from "@/components/students/student-card";
import { UniversityCard } from "@/components/universities/university-card";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";

const PAGE_SIZE = 12;

function SavedUniversities() {
  const [offset, setOffset] = useState(0);
  const params = { limit: PAGE_SIZE, offset };
  const saved = useQuery({
    queryKey: [...qk.saved.universities, params],
    queryFn: () => unwrap(api.GET("/api/v1/saved/universities", { params: { query: params } })),
    placeholderData: (previous) => previous,
  });
  if (saved.isLoading) return <GridSkeleton count={3} />;
  if (saved.isError) return <ErrorState error={saved.error} onRetry={() => void saved.refetch()} />;
  if (!saved.data || saved.data.items.length === 0) {
    return (
      <EmptyState
        icon={GraduationCap}
        title="No saved universities"
        description="Use the Save button on a university page to keep it here."
        action={
          <Button asChild>
            <Link href="/universities">Explore universities</Link>
          </Button>
        }
      />
    );
  }
  return (
    <div className="space-y-4">
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {saved.data.items.map((university) => (
          <li key={university.id}>
            <UniversityCard university={university} />
          </li>
        ))}
      </ul>
      <Pagination total={saved.data.total} limit={saved.data.limit} offset={saved.data.offset} onChange={setOffset} />
    </div>
  );
}

function SavedProfiles() {
  const { data: me } = useMe();
  const [offset, setOffset] = useState(0);
  const params = { limit: PAGE_SIZE, offset };
  const saved = useQuery({
    queryKey: [...qk.saved.profiles, params],
    queryFn: () => unwrap(api.GET("/api/v1/saved/profiles", { params: { query: params } })),
    enabled: Boolean(me?.email_verified),
    placeholderData: (previous) => previous,
  });
  if (me && !me.email_verified) return <VerifyEmailPrompt />;
  if (saved.isLoading) return <CardListSkeleton count={3} />;
  if (saved.isError) return <MemberAccessError error={saved.error} onRetry={() => void saved.refetch()} />;
  if (!saved.data || saved.data.items.length === 0) {
    return (
      <EmptyState
        icon={Bookmark}
        title="No saved profiles"
        description="Save a student's profile to find them again later. Profiles that stop being visible to you disappear from this list."
        action={
          <Button asChild>
            <Link href="/students">Find students</Link>
          </Button>
        }
      />
    );
  }
  return (
    <div className="space-y-4">
      <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {saved.data.items.map((user) => (
          <li key={user.id} className="flex flex-col gap-3 rounded-xl border bg-card p-5 shadow-xs">
            <MemberIdentity user={user} />
            {user.affiliation ? <p className="text-sm text-muted-foreground">{affiliationLine(user.affiliation)}</p> : null}
            {!user.masked ? (
              <Link href={`/students/${user.id}`} className="inline-flex items-center gap-1 self-start text-sm font-medium text-primary-ink hover:underline">
                View profile <ArrowRight className="size-3.5" aria-hidden="true" />
                <span className="sr-only">of {user.display_name}</span>
              </Link>
            ) : null}
          </li>
        ))}
      </ul>
      <Pagination total={saved.data.total} limit={saved.data.limit} offset={saved.data.offset} onChange={setOffset} />
    </div>
  );
}

function SavedQuestions() {
  const [offset, setOffset] = useState(0);
  const saved = useQuery({
    queryKey: [...qk.saved.questions, offset],
    queryFn: () => unwrap(api.GET("/api/v1/saved/questions", { params: { query: { limit: 10, offset } } })),
  });
  if (saved.isLoading) return <CardListSkeleton count={2} />;
  if (saved.isError || !saved.data) return <ErrorState error={saved.error} onRetry={() => void saved.refetch()} />;
  if (saved.data.items.length === 0) {
    return (
      <EmptyState
        icon={Bookmark}
        title="No saved questions"
        description="Save a question to come back to its answers later."
        action={
          <Button variant="outline" asChild>
            <Link href="/questions">Browse questions</Link>
          </Button>
        }
      />
    );
  }
  return (
    <div className="space-y-4">
      <ul className="space-y-3">
        {saved.data.items.map((question) => (
          <li key={question.id}>
            <QuestionCard question={question} />
          </li>
        ))}
      </ul>
      <Pagination total={saved.data.total} limit={saved.data.limit} offset={saved.data.offset} onChange={setOffset} />
    </div>
  );
}

export function SavedView() {
  return (
    <Container className="py-8 sm:py-10">
      <PageHeader title="Saved" description="Universities, questions and profiles you've saved. Only you can see this list." />
      <Tabs defaultValue="universities">
        <TabsList>
          <TabsTrigger value="universities">Universities</TabsTrigger>
          <TabsTrigger value="questions">Questions</TabsTrigger>
          <TabsTrigger value="profiles">Profiles</TabsTrigger>
        </TabsList>
        <TabsContent value="questions" className="pt-4">
          <SavedQuestions />
        </TabsContent>
        <TabsContent value="universities" className="pt-4">
          <SavedUniversities />
        </TabsContent>
        <TabsContent value="profiles" className="pt-4">
          <SavedProfiles />
        </TabsContent>
      </Tabs>
    </Container>
  );
}
