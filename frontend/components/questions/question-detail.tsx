"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bookmark, BookmarkCheck, CheckCircle2, Flag, Info, Pencil, ThumbsUp, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { CategoryBadge } from "@/components/questions/category-badge";
import { AuthorAvatar, AuthorLine, StatusBadge } from "@/components/questions/question-card";
import { ReportDialog } from "@/components/safety/member-safety-menu";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { FormError } from "@/components/shared/form-error";
import { RelativeTime } from "@/components/shared/relative-time";
import { EmptyState, ErrorState, LineSkeleton } from "@/components/shared/states";
import { Container } from "@/components/layout/container";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { useMeAfterHydration } from "@/hooks/use-me";
import {
  ANSWER_MAX,
  ANSWER_MIN,
  BODY_MAX,
  BODY_MIN,
  NO_ANSWER_VIEWER,
  NO_QUESTION_VIEWER,
  TITLE_MAX,
  TITLE_MIN,
  useAccept,
  useAnswerQuestion,
  useDeleteAnswer,
  useDeleteQuestion,
  useEditAnswer,
  useEditQuestion,
  useQuestion,
  useSaveQuestion,
  useVote,
} from "@/hooks/use-questions";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { AnswerOut, QuestionCategory, QuestionDetail } from "@/lib/api/types";
import { QUESTION_CATEGORY_LABELS } from "@/lib/labels";
import { cn } from "@/lib/utils";

function Edited({ at }: { at?: string | null }) {
  if (!at) return null;
  return (
    <span className="whitespace-nowrap">
      edited&nbsp;<RelativeTime value={at} />
    </span>
  );
}

function AnswerEditor({ question, answer, onDone }: { question: QuestionDetail; answer: AnswerOut; onDone: () => void }) {
  const id = useId();
  const [body, setBody] = useState(answer.body);
  const edit = useEditAnswer(question.id, answer.id);
  const trimmed = body.trim();
  const tooShort = trimmed.length < ANSWER_MIN;
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (!tooShort) edit.mutate(trimmed, { onSuccess: onDone });
      }}
    >
      <Field>
        <FieldLabel htmlFor={`${id}-edit`}>Edit your answer</FieldLabel>
        <Textarea id={`${id}-edit`} value={body} maxLength={ANSWER_MAX} rows={5} onChange={(event) => setBody(event.target.value)} />
      </Field>
      <FormError message={edit.isError ? errorMessage(edit.error) : undefined} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={edit.isPending || tooShort}>
          {edit.isPending ? <Spinner /> : null}
          Save
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={edit.isPending} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function AnswerItem({ question, answer, signedIn }: { question: QuestionDetail; answer: AnswerOut; signedIn: boolean }) {
  const viewer = answer.viewer ?? NO_ANSWER_VIEWER;
  const vote = useVote(question.id, answer.id);
  const accept = useAccept(question.id, answer.id);
  const remove = useDeleteAnswer(question.id, answer.id);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reporting, setReporting] = useState(false);
  const helpful = answer.helpful_count ?? 0;
  const authorName = answer.author?.masked || !answer.author ? "this member" : answer.author.display_name;
  return (
    <article
      id={`answer-${answer.id}`}
      tabIndex={-1}
      aria-label={`Answer by ${answer.author?.display_name ?? "a former member"}`}
      className={cn("scroll-mt-24 space-y-3 rounded-xl border bg-card p-4 shadow-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50 sm:p-5", answer.is_accepted && "border-success/60")}
    >
      {answer.is_accepted ? (
        <p className="inline-flex items-center gap-1.5 text-sm font-medium text-success">
          <CheckCircle2 className="size-4" aria-hidden="true" /> Accepted by the person who asked
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
        <AuthorAvatar author={answer.author} />
        <AuthorLine
          author={answer.author}
          compact={false}
          className="flex-1"
          after={
            <>
              <RelativeTime value={answer.created_at} className="whitespace-nowrap" />
              <Edited at={answer.edited_at} />
            </>
          }
        />
        <StatusBadge status={answer.status} />
      </div>
      {editing ? (
        <AnswerEditor question={question} answer={answer} onDone={() => setEditing(false)} />
      ) : (
        <p className="text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{answer.body}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {viewer.can_vote ? (
          <Button
            variant={viewer.voted ? "secondary" : "outline"}
            size="sm"
            aria-pressed={viewer.voted}
            disabled={vote.isPending}
            onClick={() => vote.mutate(!viewer.voted, { onError: (error) => toast.error(errorMessage(error)) })}
          >
            <ThumbsUp /> Helpful <span className="tabular-nums">· {helpful}</span>
            <span className="sr-only">{viewer.voted ? ", you voted (press to remove your vote)" : ""}</span>
          </Button>
        ) : (
          <span className="inline-flex items-center gap-1 text-sm text-muted-foreground">
            <ThumbsUp className="size-3.5" aria-hidden="true" /> {helpful === 1 ? "1 helpful vote" : `${helpful} helpful votes`}
          </span>
        )}
        {viewer.can_accept ? (
          <Button
            variant="ghost"
            size="sm"
            disabled={accept.isPending}
            onClick={() =>
              accept.mutate(!answer.is_accepted, {
                onSuccess: (state) => toast.success(state.accepted_answer_id ? "Answer accepted." : "Acceptance removed."),
                onError: (error) => toast.error(errorMessage(error)),
              })
            }
          >
            <CheckCircle2 /> {answer.is_accepted ? "Remove acceptance" : "Accept this answer"}
          </Button>
        ) : null}
        {viewer.can_edit && !editing ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
              <Pencil /> Edit <span className="sr-only">your answer</span>
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(true)}>
              <Trash2 /> Delete <span className="sr-only">your answer</span>
            </Button>
          </>
        ) : null}
        {signedIn && !viewer.is_author && answer.status === "visible" ? (
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setReporting(true)}>
            <Flag /> Report <span className="sr-only">this answer</span>
          </Button>
        ) : null}
      </div>
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Delete your answer?"
        description="It disappears from this question for everyone. If it was accepted, it stops being accepted."
        confirmLabel="Delete answer"
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          remove.mutate(undefined, {
            onSuccess: () => {
              setConfirmDelete(false);
              toast.success("Answer deleted.");
            },
            onError: (error) => toast.error(errorMessage(error)),
          })
        }
      />
      {reporting ? (
        <ReportDialog
          userId=""
          name={authorName}
          post={{ kind: "answer", id: answer.id, excerpt: answer.body.slice(0, 400) }}
          open
          onOpenChange={(open) => setReporting(open)}
        />
      ) : null}
    </article>
  );
}

function AnswerComposer({ question, onPosted }: { question: QuestionDetail; onPosted: (answerId: string) => void }) {
  const id = useId();
  const post = useAnswerQuestion(question.id);
  const preferences = useQuery({
    queryKey: qk.preferences,
    queryFn: () => unwrap(api.GET("/api/v1/preferences")),
  });
  const [body, setBody] = useState("");
  const [share, setShare] = useState<boolean | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const shareValue = share ?? Boolean(preferences.data?.show_academic_context);
  const trimmed = body.trim();
  const error = submitted && trimmed.length < ANSWER_MIN ? "Write your answer first." : null;
  const university = question.university?.short_name || question.university?.name || "this university";

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (trimmed.length < ANSWER_MIN || post.isPending) return;
    post.mutate(
      { body: trimmed, share_academic_context: shareValue },
      {
        onSuccess: (answer) => {
          setBody("");
          setSubmitted(false);
          toast.success("Your answer was posted.");
          onPosted(answer.id);
        },
      }, // on error the text stays for another try
    );
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-3 rounded-xl border bg-card p-4 shadow-xs sm:p-5">
      <Field data-invalid={Boolean(error) || undefined}>
        <FieldLabel htmlFor={`${id}-answer`}>Your answer</FieldLabel>
        <Textarea
          id={`${id}-answer`}
          value={body}
          rows={5}
          maxLength={ANSWER_MAX}
          readOnly={post.isPending}
          placeholder="Share what you know from your own experience. Don't include anyone's private information."
          aria-invalid={Boolean(error) || undefined}
          onChange={(event) => setBody(event.target.value)}
        />
        <FieldDescription>
          {body.length.toLocaleString()}/{ANSWER_MAX.toLocaleString()} characters. Answers are public.
        </FieldDescription>
        <FieldError>{error}</FieldError>
      </Field>
      <div className="flex items-start gap-2">
        <Checkbox id={`${id}-share`} checked={shareValue} onCheckedChange={(value) => setShare(value === true)} />
        <FieldLabel htmlFor={`${id}-share`} className="font-normal">
          Show my public affiliation with {university} on this answer
        </FieldLabel>
      </div>
      <FormError message={post.isError ? errorMessage(post.error) : undefined} />
      <Button type="submit" disabled={post.isPending}>
        {post.isPending ? <Spinner /> : null}
        Post answer
      </Button>
    </form>
  );
}

function QuestionEditor({ question, onDone }: { question: QuestionDetail; onDone: () => void }) {
  const id = useId();
  const edit = useEditQuestion(question.id);
  const [title, setTitle] = useState(question.title);
  const [body, setBody] = useState(question.body);
  const [category, setCategory] = useState<QuestionCategory>(question.category);
  const titleError = title.trim().length < TITLE_MIN ? `Use at least ${TITLE_MIN} characters.` : null;
  const bodyError = body.trim().length < BODY_MIN ? `Use at least ${BODY_MIN} characters.` : null;
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (titleError || bodyError) return;
        edit.mutate({ title: title.trim(), body: body.trim(), category }, { onSuccess: () => { toast.success("Question updated."); onDone(); } });
      }}
    >
      <Field data-invalid={Boolean(titleError) || undefined}>
        <FieldLabel htmlFor={`${id}-title`}>Title</FieldLabel>
        <Input id={`${id}-title`} value={title} maxLength={TITLE_MAX} onChange={(event) => setTitle(event.target.value)} />
        <FieldError>{titleError}</FieldError>
      </Field>
      <Field>
        <FieldLabel htmlFor={`${id}-category`}>Category</FieldLabel>
        <Select value={category} onValueChange={(value) => setCategory(value as QuestionCategory)}>
          <SelectTrigger id={`${id}-category`} className="h-9 w-full max-w-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(QUESTION_CATEGORY_LABELS).map(([value, text]) => (
              <SelectItem key={value} value={value}>
                {text}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      <Field data-invalid={Boolean(bodyError) || undefined}>
        <FieldLabel htmlFor={`${id}-body`}>Details</FieldLabel>
        <Textarea id={`${id}-body`} value={body} rows={6} maxLength={BODY_MAX} onChange={(event) => setBody(event.target.value)} />
        <FieldError>{bodyError}</FieldError>
      </Field>
      <FormError message={edit.isError ? errorMessage(edit.error) : undefined} />
      <div className="flex gap-2">
        <Button type="submit" disabled={edit.isPending}>
          {edit.isPending ? <Spinner /> : null}
          Save changes
        </Button>
        <Button type="button" variant="ghost" disabled={edit.isPending} onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function MoreAnswers({ question }: { question: QuestionDetail }) {
  const queryClient = useQueryClient();
  const load = useMutation({
    mutationFn: () =>
      unwrap(
        api.GET("/api/v1/questions/{question_id}/answers", {
          params: { path: { question_id: question.id }, query: { offset: question.answers?.length ?? 0, limit: 30 } },
        }),
      ),
    onSuccess: (page) =>
      queryClient.setQueryData<QuestionDetail>(qk.questions.detail(question.id), (old) => {
        if (!old) return old;
        const known = new Set((old.answers ?? []).map((a) => a.id));
        const answers = [...(old.answers ?? []), ...page.items.filter((a) => !known.has(a.id))];
        return { ...old, answers, answers_has_more: answers.length < page.total };
      }),
  });
  if (!question.answers_has_more) return null;
  return (
    <div className="text-center">
      <Button variant="outline" disabled={load.isPending} onClick={() => load.mutate()}>
        {load.isPending ? <Spinner /> : null}
        Show more answers
      </Button>
      {load.isError ? <p role="alert" className="mt-2 text-sm text-destructive">{errorMessage(load.error)}</p> : null}
    </div>
  );
}

/** `/questions/[id]`: the question, its answers (accepted first) and, when allowed, the composer. */
export function QuestionDetailView({ questionId }: { questionId: string }) {
  const router = useRouter();
  const { data: me } = useMeAfterHydration();
  const question = useQuestion(questionId);
  const save = useSaveQuestion(questionId);
  const remove = useDeleteQuestion(questionId);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [focusAnswer, setFocusAnswer] = useState<string | null>(null);
  const hashHandled = useRef(false);

  // Land on an answer: right after posting it, or from a notification link (#answer-…).
  useEffect(() => {
    const target = focusAnswer ?? (!hashHandled.current && typeof window !== "undefined" && window.location.hash.startsWith("#answer-") ? window.location.hash.slice(8) : null);
    if (!target || !question.data) return;
    const element = document.getElementById(`answer-${target}`);
    if (!element) return;
    hashHandled.current = true;
    element.scrollIntoView({ block: "start" });
    element.focus({ preventScroll: true });
    setFocusAnswer(null);
  }, [focusAnswer, question.data]);

  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2">
      <Link href="/questions">
        <ArrowLeft /> All questions
      </Link>
    </Button>
  );
  if (question.isLoading) {
    return (
      <Container size="narrow" className="space-y-4 py-8">
        {back}
        <LineSkeleton lines={8} />
      </Container>
    );
  }
  if (question.isError || !question.data) {
    const missing = isApiError(question.error) && question.error.status === 404;
    return (
      <Container size="narrow" className="space-y-4 py-8">
        {back}
        {missing ? (
          <EmptyState
            icon={Info}
            title="This question isn't available"
            description="It may have been deleted by its author or hidden by moderators, or the link is wrong."
            action={
              <Button variant="outline" asChild>
                <Link href="/questions">Browse questions</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState error={question.error} title="This question didn't load" onRetry={() => void question.refetch()} />
        )}
      </Container>
    );
  }

  const data = question.data;
  const viewer = data.viewer ?? NO_QUESTION_VIEWER;
  const signedIn = Boolean(me);
  const answers = data.answers ?? [];
  const authorName = data.author?.masked || !data.author ? "this member" : data.author.display_name;
  const count = data.answer_count ?? 0;

  return (
    <Container size="narrow" className="space-y-8 py-8">
      {back}
      <article className="space-y-4" aria-labelledby="question-title">
        <div className="flex flex-wrap items-center gap-2">
          <CategoryBadge category={data.category} />
          {data.university ? (
            <Link href={`/universities/${data.university.slug}`} className="text-sm text-muted-foreground hover:text-primary-ink hover:underline">
              {data.university.name}
            </Link>
          ) : null}
          {data.course ? <Badge variant="outline">{data.course.code}</Badge> : null}
          <StatusBadge status={data.status} />
        </div>
        {editing ? (
          <QuestionEditor question={data} onDone={() => setEditing(false)} />
        ) : (
          <>
            <h1 id="question-title" className="text-2xl font-semibold tracking-tight text-balance [overflow-wrap:anywhere] sm:text-3xl">
              {data.title}
            </h1>
            <div className="flex items-center gap-2.5 text-sm text-muted-foreground">
              <AuthorAvatar author={data.author} />
              <p className="min-w-0 flex-1">
                <AuthorLine
                  author={data.author}
                  compact={false}
                  lead="Asked by"
                  after={
                    <>
                      <RelativeTime value={data.created_at} className="whitespace-nowrap" />
                      <Edited at={data.edited_at} />
                    </>
                  }
                />
              </p>
            </div>
            <p className="leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{data.body}</p>
          </>
        )}
        {!editing ? (
          <div className="flex flex-wrap items-center gap-2">
            {signedIn ? (
              <Button
                variant="outline"
                size="sm"
                aria-pressed={viewer.is_saved}
                disabled={save.isPending}
                onClick={() => save.mutate(!viewer.is_saved, { onError: (error) => toast.error(errorMessage(error)) })}
              >
                {viewer.is_saved ? <BookmarkCheck /> : <Bookmark />} {viewer.is_saved ? "Saved" : "Save question"}
              </Button>
            ) : null}
            {viewer.can_edit ? (
              <>
                <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
                  <Pencil /> Edit question
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(true)}>
                  <Trash2 /> Delete question
                </Button>
              </>
            ) : null}
            {signedIn && !viewer.is_author ? (
              <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setReporting(true)}>
                <Flag /> Report question
              </Button>
            ) : null}
          </div>
        ) : null}
      </article>

      <Alert>
        <Info aria-hidden="true" />
        <AlertDescription>
          Answers come from students&apos; own experience. They aren&apos;t official information from the university, and an
          accepted answer is the one that helped the person who asked.
        </AlertDescription>
      </Alert>

      <section aria-labelledby="answers-heading" className="space-y-4">
        <h2 id="answers-heading" className="text-lg font-semibold">
          {count === 1 ? "1 answer" : `${count} answers`}
        </h2>
        {answers.length === 0 ? (
          <p className="text-sm text-muted-foreground">No answers yet. If you know something about this, you can be the first.</p>
        ) : (
          <div className="space-y-3">
            {answers.map((answer) => (
              <AnswerItem key={answer.id} question={data} answer={answer} signedIn={signedIn} />
            ))}
          </div>
        )}
        <MoreAnswers question={data} />
      </section>

      <section aria-labelledby="answer-form-heading" className="space-y-3">
        <h2 id="answer-form-heading" className="text-lg font-semibold">
          Answer this question
        </h2>
        {viewer.can_answer ? (
          <AnswerComposer question={data} onPosted={setFocusAnswer} />
        ) : !signedIn ? (
          <div className="space-y-2 text-sm text-muted-foreground">
            <p>
              <Link href={`/login?next=${encodeURIComponent(`/questions/${data.id}`)}`} className="font-medium text-primary-ink hover:underline">
                Sign in
              </Link>{" "}
              to answer. Answers need an account with a confirmed email.
            </p>
            {/* A next step from a helpful answer, without promising any particular member will reply. */}
            <p>
              New to UniBridge?{" "}
              <Link href={`/register?next=${encodeURIComponent(`/questions/${data.id}`)}`} className="font-medium text-primary-ink hover:underline">
                Create a free account
              </Link>{" "}
              to ask your own question, or ask to connect with the students who answer.
            </p>
          </div>
        ) : me && !me.email_verified ? (
          <p className="text-sm text-muted-foreground">Confirm your email address to answer questions.</p>
        ) : data.status !== "visible" ? (
          <p className="text-sm text-muted-foreground">This question is hidden by moderators, so it can&apos;t be answered.</p>
        ) : (
          <p className="text-sm text-muted-foreground">Your account can&apos;t post answers right now.</p>
        )}
      </section>

      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Delete your question?"
        description="It disappears for everyone, together with its answers. This can't be undone."
        confirmLabel="Delete question"
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          remove.mutate(undefined, {
            onSuccess: () => {
              toast.success("Question deleted.");
              router.push("/questions");
            },
            onError: (error) => toast.error(errorMessage(error)),
          })
        }
      />
      {reporting ? (
        <ReportDialog
          userId=""
          name={authorName}
          post={{ kind: "question", id: data.id, excerpt: `${data.title}\n\n${data.body}`.slice(0, 400) }}
          open
          onOpenChange={(open) => setReporting(open)}
        />
      ) : null}
    </Container>
  );
}
