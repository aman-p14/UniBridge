"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { AdminError } from "@/components/admin/admin-ui";
import { ReasonDialog } from "@/components/admin/domains/domain-forms";
import { FormError } from "@/components/shared/form-error";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { PendingCourseOut } from "@/lib/api/types";
import { formatDate, pluralize } from "@/lib/format";

const PAGE_SIZE = 20;

/**
 * Courses members submitted when they couldn't find one at their university. Until a moderator
 * approves it, only the member who submitted it sees it. Approved courses stay labelled as
 * member-submitted; nothing here is presented as the university's official catalog.
 */
export function PendingCoursesView() {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [rejecting, setRejecting] = useState<PendingCourseOut | null>(null);
  const query = { limit: PAGE_SIZE, offset };
  const list = useQuery({
    queryKey: qk.admin.pendingCourses(query),
    queryFn: () => unwrap(api.GET("/api/v1/admin/courses/pending", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const done = async (message: string) => {
    toast.success(message);
    setRejecting(null);
    await queryClient.invalidateQueries({ queryKey: ["admin", "courses"] });
  };
  const approve = useMutation({
    mutationFn: (course: PendingCourseOut) =>
      unwrap(api.POST("/api/v1/admin/courses/{course_id}/approve", { params: { path: { course_id: course.id } } })),
    onSuccess: (_, course) => done(`${course.code} approved.`),
  });
  const reject = useMutation({
    mutationFn: ({ course, reason }: { course: PendingCourseOut; reason: string }) =>
      unwrap(
        api.POST("/api/v1/admin/courses/{course_id}/reject", {
          params: { path: { course_id: course.id } },
          body: { reason },
        }),
      ),
    onSuccess: (_, { course }) => done(`${course.code} rejected.`),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Submitted courses</CardTitle>
        <CardDescription>
          Members add courses they can&apos;t find. Check the code and title against the university&apos;s own catalog, then
          approve or reject. Until then only the member who submitted a course sees it.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {approve.error ? <FormError message={(approve.error as Error).message} /> : null}
        {list.isLoading ? (
          <CardListSkeleton count={3} />
        ) : list.isError || !list.data ? (
          <AdminError error={list.error} onRetry={() => void list.refetch()} what="The course queue" />
        ) : list.data.items.length === 0 ? (
          <EmptyState icon={BookOpen} title="Nothing to review" description="Submitted courses appear here." />
        ) : (
          <>
            <ul className="divide-y rounded-xl border">
              {list.data.items.map((course) => (
                <li key={course.id} className="flex flex-wrap items-start justify-between gap-3 p-3 text-sm">
                  <div className="min-w-0 space-y-0.5">
                    <p className="font-medium">
                      {course.code} · {course.title}
                    </p>
                    <p className="text-muted-foreground">
                      <Link href={`/universities/${course.university_slug}`} className="hover:text-primary-ink hover:underline">
                        {course.university_name}
                      </Link>{" "}
                      · submitted {formatDate(course.submitted_at)} · {pluralize(course.members_listing, "member")} list it
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="max-sm:h-11"
                      disabled={approve.isPending || reject.isPending}
                      onClick={() => approve.mutate(course)}
                      aria-label={`Approve ${course.code} at ${course.university_name}`}
                    >
                      Approve
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="max-sm:h-11"
                      disabled={approve.isPending || reject.isPending}
                      onClick={() => setRejecting(course)}
                      aria-label={`Reject ${course.code} at ${course.university_name}`}
                    >
                      Reject
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
            <Pagination total={list.data.total} limit={PAGE_SIZE} offset={offset} onChange={setOffset} />
          </>
        )}
        {rejecting ? (
          <ReasonDialog
            open
            onOpenChange={(open) => !open && setRejecting(null)}
            title={`Reject ${rejecting.code}`}
            description="Say why (for example, not a course at this university, or a duplicate). The course is hidden from everyone; members who listed it keep it on their own profile."
            confirmLabel="Reject"
            destructive
            pending={reject.isPending}
            error={reject.error}
            onConfirm={(reason) => reject.mutate({ course: rejecting, reason })}
          />
        ) : null}
      </CardContent>
    </Card>
  );
}
