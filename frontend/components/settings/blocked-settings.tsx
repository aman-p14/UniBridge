"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ShieldBan } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Pagination } from "@/components/shared/pagination";
import { CardListSkeleton, EmptyState, ErrorState } from "@/components/shared/states";
import { MemberIdentity } from "@/components/students/student-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useUnblockMember } from "@/hooks/use-safety";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { BlockOut } from "@/lib/api/types";
import { formatDate } from "@/lib/format";

const PAGE_SIZE = 20;

function BlockedRow({ block }: { block: BlockOut }) {
  const [confirming, setConfirming] = useState(false);
  const name = block.user.masked ? "this member" : block.user.display_name;
  const unblock = useUnblockMember(block.user.id);
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0 space-y-1">
        <MemberIdentity user={block.user} size="sm" />
        <p className="text-sm text-muted-foreground">Blocked {formatDate(block.created_at)}</p>
      </div>
      <Button variant="outline" size="sm" disabled={unblock.isPending} onClick={() => setConfirming(true)}>
        Unblock<span className="sr-only"> {name}</span>
      </Button>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Unblock ${name}?`}
        description="You'll be able to see each other again, under each of your usual privacy settings. Requests, connections and saved profiles that blocking ended don't come back."
        confirmLabel="Unblock"
        cancelLabel="Keep blocked"
        pending={unblock.isPending}
        onConfirm={() =>
          unblock.mutate(undefined, {
            onSuccess: () => {
              setConfirming(false);
              toast.success(`You unblocked ${name}.`);
            },
            onError: (error) => toast.error(errorMessage(error, "We couldn't unblock this member.")),
          })
        }
      />
    </li>
  );
}

/** `/settings/blocked`: the members you blocked (only you can see this list). */
export function BlockedSettings() {
  const [offset, setOffset] = useState(0);
  const blocks = useQuery({
    queryKey: [...qk.blocks, offset],
    queryFn: () => unwrap(api.GET("/api/v1/blocks", { params: { query: { limit: PAGE_SIZE, offset } } })),
    placeholderData: keepPreviousData,
  });
  let body;
  if (blocks.isLoading) body = <CardListSkeleton count={2} />;
  else if (blocks.isError) body = <ErrorState error={blocks.error} onRetry={() => void blocks.refetch()} />;
  else if (!blocks.data || blocks.data.items.length === 0) {
    body = (
      <EmptyState
        icon={ShieldBan}
        title="You haven't blocked anyone"
        description="To block someone, open their profile and choose More actions → Block. They aren't told."
      />
    );
  } else {
    body = (
      <>
        <ul className="divide-y" aria-busy={blocks.isFetching}>
          {blocks.data.items.map((block) => (
            <BlockedRow key={block.user.id} block={block} />
          ))}
        </ul>
        <Pagination total={blocks.data.total} limit={blocks.data.limit} offset={blocks.data.offset} onChange={setOffset} />
      </>
    );
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Blocked members</CardTitle>
        <CardDescription>
          You and the people you block can&apos;t find, view or contact each other. Nobody can see who blocked them.
        </CardDescription>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  );
}
