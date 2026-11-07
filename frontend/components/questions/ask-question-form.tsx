"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { toast } from "sonner";

import { UniversityPicker, type UniversityOption } from "@/components/catalog/pickers";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { FormError } from "@/components/shared/form-error";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { BODY_MAX, BODY_MIN, TITLE_MAX, TITLE_MIN, useAskQuestion } from "@/hooks/use-questions";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage, isApiError } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import type { QuestionCategory } from "@/lib/api/types";
import { QUESTION_CATEGORY_LABELS } from "@/lib/labels";

/**
 * `/questions/ask`. Arriving from a university page (`?university=<slug>`) preselects it. The
 * fields keep their values after any error; success is shown only once the API stored the
 * question, and then the new question opens.
 */
export function AskQuestionForm() {
  const id = useId();
  const router = useRouter();
  const searchParams = useSearchParams();
  const slug = searchParams.get("university") ?? "";
  const ask = useAskQuestion();
  const preset = useQuery({
    queryKey: qk.universities.detail(slug),
    enabled: Boolean(slug),
    queryFn: () => unwrap(api.GET("/api/v1/universities/{slug}", { params: { path: { slug } } })),
  });
  const preferences = useQuery({ queryKey: qk.preferences, queryFn: () => unwrap(api.GET("/api/v1/preferences")) });
  // `undefined` until the member picks: until then the university from the link is used.
  const [picked, setPicked] = useState<UniversityOption | null | undefined>(undefined);
  const university = picked === undefined ? ((preset.data as UniversityOption | undefined) ?? null) : picked;
  const [category, setCategory] = useState<QuestionCategory | "">("");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [share, setShare] = useState<boolean | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const shareValue = share ?? Boolean(preferences.data?.show_academic_context);
  const errors = {
    university: !university ? "Choose the university your question is about." : null,
    category: !category ? "Choose a category." : null,
    title: title.trim().length < TITLE_MIN ? `Write a title of at least ${TITLE_MIN} characters.` : null,
    body: body.trim().length < BODY_MIN ? `Add a few details (at least ${BODY_MIN} characters).` : null,
  };
  const show = (key: keyof typeof errors) => (submitted ? errors[key] : null);
  const duplicateId =
    isApiError(ask.error) && ask.error.code === "duplicate_question"
      ? ((ask.error.details as { question_id?: string } | null)?.question_id ?? null)
      : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (Object.values(errors).some(Boolean) || ask.isPending || !university || !category) return;
    ask.mutate(
      {
        university_id: university.id,
        category,
        title: title.trim(),
        body: body.trim(),
        share_academic_context: shareValue,
      },
      {
        onSuccess: (question) => {
          toast.success("Your question was posted.");
          router.push(`/questions/${question.id}`);
        },
      },
    );
  }

  return (
    <Container size="narrow" className="py-8 sm:py-10">
      <PageHeader
        title="Ask a question"
        description="Ask about a university: admissions, programs, courses, campus life, costs and more. Students answer from their own experience."
      />
      <form onSubmit={submit} noValidate className="space-y-6 rounded-xl border bg-card p-5 shadow-xs sm:p-6">
        <FieldGroup className="gap-5">
          <Field data-invalid={Boolean(show("university")) || undefined}>
            <FieldLabel htmlFor={`${id}-university`}>University</FieldLabel>
            <UniversityPicker
              id={`${id}-university`}
              ariaLabel="University"
              value={university}
              invalid={Boolean(show("university"))}
              onChange={setPicked}
            />
            <FieldDescription>You don&apos;t need to attend it to ask.</FieldDescription>
            <FieldError>{show("university")}</FieldError>
          </Field>
          <Field data-invalid={Boolean(show("category")) || undefined}>
            <FieldLabel htmlFor={`${id}-category`}>Category</FieldLabel>
            <Select value={category} onValueChange={(value) => setCategory(value as QuestionCategory)}>
              <SelectTrigger id={`${id}-category`} className="h-9 w-full sm:max-w-xs" aria-invalid={Boolean(show("category")) || undefined}>
                <SelectValue placeholder="Choose a category" />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(QUESTION_CATEGORY_LABELS).map(([value, text]) => (
                  <SelectItem key={value} value={value}>
                    {text}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <FieldError>{show("category")}</FieldError>
          </Field>
          <Field data-invalid={Boolean(show("title")) || undefined}>
            <FieldLabel htmlFor={`${id}-title`}>Question</FieldLabel>
            <Input
              id={`${id}-title`}
              value={title}
              maxLength={TITLE_MAX}
              placeholder="e.g. How demanding is the Computer Science curriculum?"
              aria-invalid={Boolean(show("title")) || undefined}
              onChange={(event) => setTitle(event.target.value)}
            />
            <FieldDescription>
              {title.length}/{TITLE_MAX} characters.
            </FieldDescription>
            <FieldError>{show("title")}</FieldError>
          </Field>
          <Field data-invalid={Boolean(show("body")) || undefined}>
            <FieldLabel htmlFor={`${id}-body`}>Details</FieldLabel>
            <Textarea
              id={`${id}-body`}
              value={body}
              rows={7}
              maxLength={BODY_MAX}
              placeholder="What do you want to know, and what's your situation? Don't include anyone's private information."
              aria-invalid={Boolean(show("body")) || undefined}
              onChange={(event) => setBody(event.target.value)}
            />
            <FieldDescription>
              {body.length.toLocaleString()}/{BODY_MAX.toLocaleString()} characters. Questions are public.
            </FieldDescription>
            <FieldError>{show("body")}</FieldError>
          </Field>
          <div className="flex items-start gap-2">
            <Checkbox id={`${id}-share`} checked={shareValue} onCheckedChange={(value) => setShare(value === true)} />
            <FieldLabel htmlFor={`${id}-share`} className="font-normal">
              Show my public affiliation with this university next to my question
            </FieldLabel>
          </div>
        </FieldGroup>
        {duplicateId ? (
          <p role="alert" className="text-sm">
            You just asked this.{" "}
            <Link href={`/questions/${duplicateId}`} className="font-medium text-primary-ink hover:underline">
              Open your question
            </Link>
          </p>
        ) : (
          <FormError message={ask.isError ? errorMessage(ask.error) : undefined} />
        )}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={ask.isPending}>
            {ask.isPending ? <Spinner /> : null}
            Post question
          </Button>
          <Button type="button" variant="ghost" disabled={ask.isPending} onClick={() => router.back()}>
            Cancel
          </Button>
        </div>
      </form>
    </Container>
  );
}
