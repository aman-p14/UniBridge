"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Controller, useFieldArray, useForm } from "react-hook-form";
import { toast } from "sonner";

import { CoursePicker, MajorPicker } from "@/components/catalog/pickers";
import { InterestSelector } from "@/components/catalog/interest-selector";
import { SkillInput } from "@/components/catalog/skill-input";
import { Container } from "@/components/layout/container";
import { PageHeader } from "@/components/layout/page-header";
import { useOwnProfile } from "@/components/profile/own-profile-view";
import { ChoiceCards, choicesFrom } from "@/components/shared/choice-cards";
import { FormError, SubmitButton } from "@/components/shared/form-error";
import { CardListSkeleton, ErrorState } from "@/components/shared/states";
import { SwitchRow } from "@/components/shared/switch-row";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";
import { api, unwrap } from "@/lib/api/client";
import { qk } from "@/lib/api/query-keys";
import type {
  AcademicYear,
  ConnectionGoal,
  CourseOut,
  CourseStatus,
  MajorRef,
  MentorshipPreference,
  OwnProfile,
} from "@/lib/api/types";
import { applyApiErrors, toastError } from "@/lib/forms";
import {
  ACADEMIC_YEAR_LABELS,
  CONNECTION_GOAL_LABELS,
  COURSE_STATUS_LABELS,
  MENTORSHIP_LABELS,
} from "@/lib/labels";
import { MAX_PROJECTS, profileBasicsSchema, splitClubs, type ProfileBasicsValues } from "@/lib/validation/profile";

const NONE = "none";

function useProfileSaved() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: qk.profile.me });
    void queryClient.invalidateQueries({ queryKey: qk.me });
  };
}

function SectionCard({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        {description ? <CardDescription>{description}</CardDescription> : null}
      </CardHeader>
      <CardContent>{children}</CardContent>
      {footer ? <CardFooter className="justify-end border-t py-3">{footer}</CardFooter> : null}
    </Card>
  );
}

function basicsDefaults(profile: OwnProfile): ProfileBasicsValues {
  return {
    display_name: profile.display_name,
    headline: profile.headline ?? "",
    pronouns: profile.pronouns ?? "",
    bio: profile.bio ?? "",
    academic_year: profile.academic_year ?? NONE,
    is_international: profile.is_international ?? false,
    mentorship: profile.mentorship,
    available_to_help: profile.available_to_help,
    availability_note: profile.availability_note ?? "",
    connection_goals: profile.connection_goals,
    clubs: profile.clubs.join(", "),
    career_goals: profile.career_goals ?? "",
    projects: profile.projects.map((p) => ({ name: p.name, description: p.description ?? "", url: p.url ?? "" })),
  };
}

function BasicsForm({ profile }: { profile: OwnProfile }) {
  const queryClient = useQueryClient();
  const form = useForm<ProfileBasicsValues>({
    resolver: zodResolver(profileBasicsSchema),
    defaultValues: basicsDefaults(profile),
  });
  const projects = useFieldArray({ control: form.control, name: "projects" });
  const save = useMutation({
    mutationFn: (values: ProfileBasicsValues) =>
      unwrap(
        api.PATCH("/api/v1/profiles/me", {
          body: {
            display_name: values.display_name,
            headline: values.headline || null,
            pronouns: values.pronouns || null,
            bio: values.bio || null,
            academic_year: values.academic_year === NONE ? null : (values.academic_year as AcademicYear),
            is_international: values.is_international,
            mentorship: values.mentorship as MentorshipPreference,
            available_to_help: values.available_to_help,
            availability_note: values.availability_note || null,
            connection_goals: values.connection_goals as ConnectionGoal[],
            clubs: splitClubs(values.clubs),
            career_goals: values.career_goals || null,
            projects: values.projects.map((p) => ({ name: p.name, description: p.description || null, url: p.url || null })),
          },
        }),
      ),
    onSuccess: (saved) => {
      queryClient.setQueryData(qk.profile.me, saved);
      void queryClient.invalidateQueries({ queryKey: qk.me });
      form.reset(basicsDefaults(saved));
      toast.success("Profile saved.");
    },
    onError: (error) => applyApiErrors(form, error, "We couldn't save your profile."),
  });
  const { errors } = form.formState;
  const text = (name: "display_name" | "headline" | "pronouns" | "availability_note", labelText: string, hint?: string) => (
    <Field data-invalid={Boolean(errors[name]) || undefined}>
      <FieldLabel htmlFor={`profile-${name}`}>{labelText}</FieldLabel>
      <Input id={`profile-${name}`} aria-invalid={Boolean(errors[name]) || undefined} {...form.register(name)} />
      {hint ? <FieldDescription>{hint}</FieldDescription> : null}
      <FieldError errors={[errors[name]]} />
    </Field>
  );

  return (
    <form noValidate onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <SectionCard
        title="About you"
        description="Everything here is optional except your name."
        footer={
          <SubmitButton pending={save.isPending} disabled={!form.formState.isDirty}>
            Save changes
          </SubmitButton>
        }
      >
        <FieldGroup>
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            {text("display_name", "Name", "Shown to other members.")}
            {text("pronouns", "Pronouns")}
          </div>
          {text("headline", "Headline", "One line, e.g. “CS junior interested in AI research”.")}
          <Field data-invalid={Boolean(errors.bio) || undefined}>
            <FieldLabel htmlFor="profile-bio">Bio</FieldLabel>
            <Textarea id="profile-bio" rows={4} aria-invalid={Boolean(errors.bio) || undefined} {...form.register("bio")} />
            <FieldError errors={[errors.bio]} />
          </Field>
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <Controller
              control={form.control}
              name="academic_year"
              render={({ field }) => (
                <Field>
                  <FieldLabel htmlFor="profile-academic-year">Academic year</FieldLabel>
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="profile-academic-year" className="h-9 w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NONE}>Prefer not to say</SelectItem>
                      {Object.entries(ACADEMIC_YEAR_LABELS).map(([value, text]) => (
                        <SelectItem key={value} value={value}>
                          {text}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
              )}
            />
            <Controller
              control={form.control}
              name="mentorship"
              render={({ field }) => (
                <Field>
                  <FieldLabel htmlFor="profile-mentorship">Mentorship</FieldLabel>
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="profile-mentorship" className="h-9 w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {Object.entries(MENTORSHIP_LABELS).map(([value, text]) => (
                        <SelectItem key={value} value={value}>
                          {text}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
              )}
            />
          </div>
          <Controller
            control={form.control}
            name="is_international"
            render={({ field }) => (
              <SwitchRow
                id="profile-international"
                label="I'm an international student"
                description="Shown on your profile only when on."
                checked={field.value}
                onCheckedChange={field.onChange}
              />
            )}
          />
          <Controller
            control={form.control}
            name="available_to_help"
            render={({ field }) => (
              <SwitchRow
                id="profile-available"
                label="Available to help"
                description="Let prospective students know you're happy to answer questions."
                checked={field.value}
                onCheckedChange={field.onChange}
              />
            )}
          />
          {text("availability_note", "Availability note", "e.g. “Weekday evenings, happy to talk about transferring”.")}
          <Controller
            control={form.control}
            name="connection_goals"
            render={({ field }) => (
              <FieldSet>
                <FieldLegend variant="label">Open to</FieldLegend>
                <ChoiceCards<ConnectionGoal>
                  label="Connection goals"
                  choices={choicesFrom(CONNECTION_GOAL_LABELS)}
                  value={field.value as ConnectionGoal[]}
                  onChange={field.onChange}
                />
              </FieldSet>
            )}
          />
          <Field data-invalid={Boolean(errors.clubs) || undefined}>
            <FieldLabel htmlFor="profile-clubs">Clubs</FieldLabel>
            <Input id="profile-clubs" aria-invalid={Boolean(errors.clubs) || undefined} {...form.register("clubs")} placeholder="Robotics Club, ACM" />
            <FieldDescription>Separate with commas. Up to 10.</FieldDescription>
            <FieldError errors={[errors.clubs]} />
          </Field>
          <Field data-invalid={Boolean(errors.career_goals) || undefined}>
            <FieldLabel htmlFor="profile-career">Career goals</FieldLabel>
            <Textarea id="profile-career" rows={3} aria-invalid={Boolean(errors.career_goals) || undefined} {...form.register("career_goals")} />
            <FieldError errors={[errors.career_goals]} />
          </Field>
          <FieldSet>
            <FieldLegend variant="label">Projects</FieldLegend>
            {projects.fields.map((project, index) => {
              const projectErrors = errors.projects?.[index];
              return (
                <div key={project.id} className="space-y-3 rounded-lg border p-4">
                  <div className="flex items-start gap-2">
                    <Field data-invalid={Boolean(projectErrors?.name) || undefined}>
                      <FieldLabel htmlFor={`project-${index}-name`}>Project name</FieldLabel>
                      <Input id={`project-${index}-name`} aria-invalid={Boolean(projectErrors?.name) || undefined} {...form.register(`projects.${index}.name`)} />
                      <FieldError errors={[projectErrors?.name]} />
                    </Field>
                    <Button type="button" variant="ghost" size="icon" className="mt-6" aria-label="Remove project" onClick={() => projects.remove(index)}>
                      <Trash2 />
                    </Button>
                  </div>
                  <Field data-invalid={Boolean(projectErrors?.description) || undefined}>
                    <FieldLabel htmlFor={`project-${index}-description`}>Description</FieldLabel>
                    <Textarea id={`project-${index}-description`} rows={2} {...form.register(`projects.${index}.description`)} />
                    <FieldError errors={[projectErrors?.description]} />
                  </Field>
                  <Field data-invalid={Boolean(projectErrors?.url) || undefined}>
                    <FieldLabel htmlFor={`project-${index}-url`}>Link (optional)</FieldLabel>
                    <Input id={`project-${index}-url`} type="url" placeholder="https://" aria-invalid={Boolean(projectErrors?.url) || undefined} {...form.register(`projects.${index}.url`)} />
                    <FieldError errors={[projectErrors?.url]} />
                  </Field>
                </div>
              );
            })}
            {projects.fields.length < MAX_PROJECTS ? (
              <Button type="button" variant="outline" className="self-start" onClick={() => projects.append({ name: "", description: "", url: "" })}>
                <Plus /> Add project
              </Button>
            ) : null}
          </FieldSet>
          <FormError message={errors.root?.message} />
        </FieldGroup>
      </SectionCard>
    </form>
  );
}

/** Save button for the list sections (interests, skills, majors, courses). */
function SaveListButton({ pending, dirty, onClick }: { pending: boolean; dirty: boolean; onClick: () => void }) {
  return (
    <Button type="button" disabled={pending || !dirty} onClick={onClick}>
      {pending ? <Spinner /> : null} Save
    </Button>
  );
}

function InterestsCard({ profile }: { profile: OwnProfile }) {
  const initial = profile.interests.map((i) => i.id);
  const [value, setValue] = useState(initial);
  const onSaved = useProfileSaved();
  const save = useMutation({
    mutationFn: () => unwrap(api.PUT("/api/v1/profiles/me/interests", { body: { interest_ids: value } })),
    onSuccess: (saved) => {
      setValue(saved.map((i) => i.id));
      onSaved();
      toast.success("Interests saved.");
    },
    onError: (error) => toastError(error, "We couldn't save your interests."),
  });
  const dirty = value.length !== initial.length || value.some((id) => !initial.includes(id));
  return (
    <SectionCard title="Interests" footer={<SaveListButton pending={save.isPending} dirty={dirty} onClick={() => save.mutate()} />}>
      <InterestSelector value={value} onChange={setValue} />
    </SectionCard>
  );
}

function SkillsCard({ profile }: { profile: OwnProfile }) {
  const initial = profile.skills.map((s) => s.name);
  const [value, setValue] = useState(initial);
  const onSaved = useProfileSaved();
  const save = useMutation({
    mutationFn: () => unwrap(api.PUT("/api/v1/profiles/me/skills", { body: { skills: value } })),
    onSuccess: (saved) => {
      // The API may normalize names (e.g. to a curated skill's spelling).
      setValue(saved.map((s) => s.name));
      onSaved();
      toast.success("Skills saved.");
    },
    onError: (error) => toastError(error, "We couldn't save your skills."),
  });
  const dirty = value.join("\n") !== initial.join("\n");
  return (
    <SectionCard title="Skills" footer={<SaveListButton pending={save.isPending} dirty={dirty} onClick={() => save.mutate()} />}>
      <SkillInput id="profile-skills" ariaLabel="Add a skill" value={value} onChange={setValue} />
    </SectionCard>
  );
}

function IntendedMajorsCard({ profile }: { profile: OwnProfile }) {
  const [value, setValue] = useState<MajorRef[]>(profile.intended_majors);
  const [pick, setPick] = useState<MajorRef | null>(null);
  const onSaved = useProfileSaved();
  const save = useMutation({
    mutationFn: () => unwrap(api.PUT("/api/v1/profiles/me/intended-majors", { body: { major_ids: value.map((m) => m.id) } })),
    onSuccess: (saved) => {
      setValue(saved);
      onSaved();
      toast.success("Intended majors saved.");
    },
    onError: (error) => toastError(error, "We couldn't save your majors."),
  });
  const dirty = value.map((m) => m.id).join() !== profile.intended_majors.map((m) => m.id).join();
  return (
    <SectionCard
      title="Majors you're interested in"
      description="Used to suggest students in those majors. Your current major lives on each university affiliation."
      footer={<SaveListButton pending={save.isPending} dirty={dirty} onClick={() => save.mutate()} />}
    >
      <div className="space-y-3">
        {value.length > 0 ? (
          <ul className="flex flex-wrap gap-2">
            {value.map((major) => (
              <li key={major.id}>
                <Badge variant="secondary" className="h-7 gap-1 pr-1 pl-2.5 text-sm">
                  {major.name}
                  <button
                    type="button"
                    aria-label={`Remove ${major.name}`}
                    className="rounded-full p-0.5 hover:bg-muted-foreground/15"
                    onClick={() => setValue(value.filter((m) => m.id !== major.id))}
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </Badge>
              </li>
            ))}
          </ul>
        ) : null}
        {value.length < 5 ? (
          <MajorPicker
            ariaLabel="Add a major you're interested in"
            value={pick}
            clearable={false}
            exclude={value.map((m) => m.id)}
            placeholder="Add a major"
            onChange={(major) => {
              if (major) setValue([...value, major]);
              setPick(null);
            }}
          />
        ) : null}
      </div>
    </SectionCard>
  );
}

interface CourseEntry {
  id: string;
  code: string;
  title: string;
  university_id: string;
  status: CourseStatus;
}

function CoursesCard({ profile }: { profile: OwnProfile }) {
  const initial: CourseEntry[] = profile.courses.map(({ course, status }) => ({
    id: course.id,
    code: course.code,
    title: course.title,
    university_id: course.university_id,
    status,
  }));
  const [value, setValue] = useState(initial);
  const [picks, setPicks] = useState<Record<string, CourseOut | null>>({});
  const onSaved = useProfileSaved();
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      unwrap(api.PUT("/api/v1/profiles/me/courses", { body: { courses: value.map((c) => ({ course_id: c.id, status: c.status })) } })),
    onSuccess: (saved) => {
      setValue(
        saved.map(({ course, status }) => ({
          id: course.id,
          code: course.code,
          title: course.title,
          university_id: course.university_id,
          status,
        })),
      );
      onSaved();
      void queryClient.invalidateQueries({ queryKey: qk.profile.myCourses });
      toast.success("Courses saved.");
    },
    onError: (error) => toastError(error, "We couldn't save your courses."),
  });
  const dirty = JSON.stringify(value.map((c) => [c.id, c.status])) !== JSON.stringify(initial.map((c) => [c.id, c.status]));

  return (
    <SectionCard
      title="Courses"
      description="Who can see your courses is set in privacy settings. Terms are never shown."
      footer={<SaveListButton pending={save.isPending} dirty={dirty} onClick={() => save.mutate()} />}
    >
      {profile.memberships.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Add a university affiliation first. <Link href="/settings/affiliations" className="font-medium text-primary-ink hover:underline">Manage affiliations</Link>
        </p>
      ) : (
        <div className="space-y-6">
          {profile.memberships.map((m) => {
            const mine = value.filter((c) => c.university_id === m.university.id);
            return (
              <div key={m.id} className="space-y-2">
                <p className="text-sm font-medium">{m.university.name}</p>
                {mine.length > 0 ? (
                  <ul className="divide-y rounded-lg border">
                    {mine.map((entry) => (
                      <li key={entry.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
                        <span className="min-w-0 flex-1 text-sm">
                          <span className="font-medium">{entry.code}</span> <span className="text-muted-foreground">{entry.title}</span>
                        </span>
                        <Select
                          value={entry.status}
                          onValueChange={(status) => setValue(value.map((c) => (c.id === entry.id ? { ...c, status: status as CourseStatus } : c)))}
                        >
                          <SelectTrigger size="sm" aria-label={`Status for ${entry.code}`}>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {Object.entries(COURSE_STATUS_LABELS).map(([status, text]) => (
                              <SelectItem key={status} value={status}>
                                {text}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Remove ${entry.code}`}
                          onClick={() => setValue(value.filter((c) => c.id !== entry.id))}
                        >
                          <Trash2 />
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : null}
                <CoursePicker
                  ariaLabel={`Add a course at ${m.university.name}`}
                  universityId={m.university.id}
                  value={picks[m.university.id] ?? null}
                  clearable={false}
                  exclude={mine.map((c) => c.id)}
                  placeholder="Add a course by code or title"
                  onChange={(course) => {
                    if (course) {
                      setValue([
                        ...value,
                        {
                          id: course.id,
                          code: course.code,
                          title: course.title,
                          university_id: course.university_id,
                          status: m.relationship === "enrolled" || m.relationship === "alumni" ? "completed" : "planned",
                        },
                      ]);
                    }
                    setPicks({ ...picks, [m.university.id]: null });
                  }}
                />
              </div>
            );
          })}
        </div>
      )}
    </SectionCard>
  );
}

export function ProfileEditView() {
  const profile = useOwnProfile();
  return (
    <Container size="narrow" className="space-y-6 py-8 sm:py-10">
      <Button variant="ghost" size="sm" asChild className="-ml-2">
        <Link href="/profile">
          <ArrowLeft /> My profile
        </Link>
      </Button>
      <PageHeader title="Edit profile" description="Each section saves on its own." />
      {profile.isLoading ? (
        <CardListSkeleton count={3} />
      ) : profile.isError || !profile.data ? (
        <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />
      ) : (
        <div className="space-y-6">
          <BasicsForm profile={profile.data} />
          <InterestsCard profile={profile.data} />
          <SkillsCard profile={profile.data} />
          <IntendedMajorsCard profile={profile.data} />
          <CoursesCard profile={profile.data} />
        </div>
      )}
    </Container>
  );
}
