"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type { AnswerOut, QuestionCategory, QuestionDetail, QuestionSort } from "@/lib/api/types";

/** Same limits as the API (`app/schemas/questions.py`). */
export const TITLE_MIN = 10;
export const TITLE_MAX = 200;
export const BODY_MIN = 20;
export const BODY_MAX = 5000;
export const ANSWER_MIN = 2;
export const ANSWER_MAX = 5000;
export const PAGE_SIZE = 20;

/** The API's defaults for the viewer blocks (sent on every response; optional in the types). */
export const NO_QUESTION_VIEWER = { is_author: false, is_saved: false, can_answer: false, can_edit: false };
export const NO_ANSWER_VIEWER = { is_author: false, voted: false, can_vote: false, can_edit: false, can_accept: false };

export interface QuestionFilters {
  q?: string;
  university?: string; // slug
  category?: string;
  sort?: string;
  unanswered?: boolean;
  mine?: boolean;
  offset?: number;
  limit?: number;
}

export function useQuestions(filters: QuestionFilters, enabled = true) {
  const limit = filters.limit ?? PAGE_SIZE;
  return useQuery({
    queryKey: qk.questions.list({ ...filters, limit }),
    enabled,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/questions", {
          params: {
            query: {
              q: filters.q || undefined,
              university: filters.university || undefined,
              category: filters.category ? [filters.category as QuestionCategory] : undefined,
              sort: (filters.sort as QuestionSort) || undefined,
              unanswered: filters.unanswered || undefined,
              mine: filters.mine || undefined,
              limit,
              offset: filters.offset ?? 0,
            },
          },
        }),
      ),
  });
}

export function useQuestion(questionId: string) {
  return useQuery({
    queryKey: qk.questions.detail(questionId),
    queryFn: () => unwrap(api.GET("/api/v1/questions/{question_id}", { params: { path: { question_id: questionId } } })),
  });
}

/** Lists, saved questions, profile contributions and the question itself go stale after a write. */
function refreshLists(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: ["questions", "list"] });
  void queryClient.invalidateQueries({ queryKey: ["questions", "contributions"] });
  void queryClient.invalidateQueries({ queryKey: qk.saved.questions });
}

function patchAnswer(queryClient: QueryClient, questionId: string, answerId: string, change: (answer: AnswerOut) => AnswerOut) {
  queryClient.setQueryData<QuestionDetail>(qk.questions.detail(questionId), (old) =>
    old ? { ...old, answers: (old.answers ?? []).map((a) => (a.id === answerId ? change(a) : a)) } : old,
  );
}

export interface AskInput {
  university_id: string;
  category: QuestionCategory;
  title: string;
  body: string;
  share_academic_context?: boolean;
}

/** Shown as success only once the API stored it (the new question comes back). */
export function useAskQuestion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: AskInput) => unwrap(api.POST("/api/v1/questions", { body: input })),
    onSuccess: (question) => {
      queryClient.setQueryData(qk.questions.detail(question.id), question);
      refreshLists(queryClient);
    },
  });
}

export function useEditQuestion(questionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (changes: { title?: string; body?: string; category?: QuestionCategory }) =>
      unwrap(api.PATCH("/api/v1/questions/{question_id}", { params: { path: { question_id: questionId } }, body: changes })),
    onSuccess: (question) => {
      queryClient.setQueryData(qk.questions.detail(questionId), question);
      refreshLists(queryClient);
    },
  });
}

export function useDeleteQuestion(questionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/questions/{question_id}", { params: { path: { question_id: questionId } } })),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: qk.questions.detail(questionId) });
      refreshLists(queryClient);
    },
  });
}

export function useAnswerQuestion(questionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { body: string; share_academic_context?: boolean }) =>
      unwrap(
        api.POST("/api/v1/questions/{question_id}/answers", { params: { path: { question_id: questionId } }, body: input }),
      ),
    onSuccess: (answer) => {
      queryClient.setQueryData<QuestionDetail>(qk.questions.detail(questionId), (old) =>
        old ? { ...old, answers: [...(old.answers ?? []), answer], answer_count: (old.answer_count ?? 0) + 1 } : old,
      );
      refreshLists(queryClient);
    },
  });
}

export function useEditAnswer(questionId: string, answerId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: string) =>
      unwrap(api.PATCH("/api/v1/answers/{answer_id}", { params: { path: { answer_id: answerId } }, body: { body } })),
    onSuccess: (answer) => patchAnswer(queryClient, questionId, answerId, () => answer),
  });
}

export function useDeleteAnswer(questionId: string, answerId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/answers/{answer_id}", { params: { path: { answer_id: answerId } } })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: qk.questions.detail(questionId) });
      refreshLists(queryClient);
    },
  });
}

/** Helpful vote toggle; the count comes from the server's answer, never a local guess. */
export function useVote(questionId: string, answerId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (voted: boolean) => {
      const path = { params: { path: { answer_id: answerId } } };
      return unwrap(voted ? api.POST("/api/v1/answers/{answer_id}/vote", path) : api.DELETE("/api/v1/answers/{answer_id}/vote", path));
    },
    onSuccess: (state) =>
      patchAnswer(queryClient, questionId, answerId, (a) => ({
        ...a,
        helpful_count: state.helpful_count,
        viewer: { ...(a.viewer ?? NO_ANSWER_VIEWER), voted: state.voted },
      })),
  });
}

export function useAccept(questionId: string, answerId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (accept: boolean) => {
      const path = { params: { path: { answer_id: answerId } } };
      return unwrap(accept ? api.POST("/api/v1/answers/{answer_id}/accept", path) : api.DELETE("/api/v1/answers/{answer_id}/accept", path));
    },
    onSuccess: (state) => {
      queryClient.setQueryData<QuestionDetail>(qk.questions.detail(questionId), (old) =>
        old
          ? {
              ...old,
              accepted_answer_id: state.accepted_answer_id ?? null,
              answers: (old.answers ?? []).map((a) => ({ ...a, is_accepted: a.id === state.accepted_answer_id })),
            }
          : old,
      );
      refreshLists(queryClient);
    },
  });
}

export function useSaveQuestion(questionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (save: boolean) => {
      const path = { params: { path: { question_id: questionId } } };
      return unwrap(save ? api.POST("/api/v1/questions/{question_id}/save", path) : api.DELETE("/api/v1/questions/{question_id}/save", path));
    },
    onSuccess: (_data, save) => {
      queryClient.setQueryData<QuestionDetail>(qk.questions.detail(questionId), (old) =>
        old ? { ...old, viewer: { ...(old.viewer ?? NO_QUESTION_VIEWER), is_saved: save } } : old,
      );
      void queryClient.invalidateQueries({ queryKey: qk.saved.questions });
    },
  });
}

export function useContributions(userId: string, enabled = true) {
  return useQuery({
    queryKey: qk.questions.contributions(userId),
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/profiles/{user_id}/contributions", { params: { path: { user_id: userId } } })),
  });
}
