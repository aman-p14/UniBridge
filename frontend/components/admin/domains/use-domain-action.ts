"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { isStepUpCancelled } from "@/components/admin/domains/step-up";
import { qk } from "@/lib/api/query-keys";

/**
 * A staff decision about a domain. ``run`` is the step-up wrapper (``useStepUp().run``). After the
 * server confirms, the domain and every staff list refetch; nothing is shown as done before the
 * server says so (no optimistic updates). A cancelled step-up is silent; any other error is left
 * on ``mutation.error`` for the caller to show inline.
 */
export function useDomainAction<TInput, TResult>({
  domainId,
  run,
  action,
  success,
}: {
  domainId: string;
  run: <T>(op: () => Promise<T>) => Promise<T>;
  action: (input: TInput) => Promise<TResult>;
  success?: (result: TResult, input: TInput) => string | null;
}) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (input: TInput) => run(() => action(input)),
    onSuccess: (result, input) => {
      const message = success?.(result, input);
      if (message) toast.success(message);
      void queryClient.invalidateQueries({ queryKey: qk.admin.domain(domainId) });
      void queryClient.invalidateQueries({ queryKey: ["admin", "domains"] });
      void queryClient.invalidateQueries({ queryKey: qk.admin.all });
    },
  });
  const visibleError = mutation.error && !isStepUpCancelled(mutation.error) ? mutation.error : null;
  return { ...mutation, visibleError };
}
