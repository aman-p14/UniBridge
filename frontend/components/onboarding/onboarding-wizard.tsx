"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { CoursePicker, MajorPicker, UniversityPicker, type UniversityOption } from "@/components/catalog/pickers";
import { InterestSelector } from "@/components/catalog/interest-selector";
import { SkillInput } from "@/components/catalog/skill-input";
import { ChoiceCards, choicesFrom } from "@/components/shared/choice-cards";
import { FormError } from "@/components/shared/form-error";
import { ErrorState, LineSkeleton } from "@/components/shared/states";
import { SwitchRow } from "@/components/shared/switch-row";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useMe } from "@/hooks/use-me";
import { api, unwrap } from "@/lib/api/client";
import { errorMessage } from "@/lib/api/errors";
import { qk } from "@/lib/api/query-keys";
import { takePostAuthPath } from "@/lib/post-auth-redirect";
import type {
  AcademicYear,
  ConnectionGoal,
  CourseOut,
  CourseStatus,
  MajorRef,
  Me,
  MembershipRelationship,
  MentorshipPreference,
  OnboardingComplete,
  OnboardingGoal,
  OwnProfile,
  ProfileVisibility,
} from "@/lib/api/types";
import {
  ACADEMIC_YEAR_LABELS,
  CONNECTION_GOAL_LABELS,
  COURSE_STATUS_LABELS,
  label,
  MENTORSHIP_LABELS,
  ONBOARDING_GOAL_LABELS,
  RELATIONSHIP_DESCRIPTIONS,
  RELATIONSHIP_LABELS,
  VISIBILITY_LABELS,
} from "@/lib/labels";

// --- Draft model ---------------------------------------------------------------------------

const EXPERIENCED: MembershipRelationship[] = ["enrolled", "alumni"];
const MAX_MEMBERSHIPS = 6;
const MAX_INTENDED_MAJORS = 5;
const MAX_COURSES = 60;

interface DraftMembership {
  university: UniversityOption;
  relationship: MembershipRelationship;
  major: MajorRef | null;
  graduation_year: string;
  is_transfer: boolean;
  is_primary: boolean;
  /** `null` = let the API apply its default (public only for a primary enrolled/alumni one). */
  is_public: boolean | null;
}

interface DraftCourse {
  course: { id: string; code: string; title: string; university_id: string };
  status: CourseStatus;
}

interface Draft {
  goals: OnboardingGoal[];
  memberships: DraftMembership[];
  intended_majors: MajorRef[];
  academic_year: AcademicYear | null;
  courses: DraftCourse[];
  interest_ids: string[];
  skills: string[];
  connection_goals: ConnectionGoal[];
  mentorship: MentorshipPreference;
  available_to_help: boolean;
  discoverable: boolean;
  profile_visibility: ProfileVisibility;
  accepts_connection_requests: boolean;
  accepts_prospective_questions: boolean;
  email_connection_requests: boolean;
  email_messages: boolean;
  email_answers: boolean;
}

function draftFromProfile(profile: OwnProfile): Draft {
  const prefs = profile.preferences;
  return {
    goals: profile.onboarding_goals,
    memberships: profile.memberships.map((m) => ({
      university: m.university,
      relationship: m.relationship,
      major: m.major ?? null,
      graduation_year: m.graduation_year ? String(m.graduation_year) : "",
      is_transfer: m.is_transfer ?? false,
      is_primary: m.is_primary,
      is_public: m.is_public ?? null,
    })),
    intended_majors: profile.intended_majors,
    academic_year: profile.academic_year ?? null,
    courses: profile.courses.map((c) => ({ course: c.course, status: c.status })),
    interest_ids: profile.interests.map((i) => i.id),
    skills: profile.skills.map((s) => s.name),
    connection_goals: profile.connection_goals,
    mentorship: profile.mentorship,
    available_to_help: profile.available_to_help,
    discoverable: prefs.discoverable,
    profile_visibility: prefs.profile_visibility,
    accepts_connection_requests: prefs.accepts_connection_requests,
    accepts_prospective_questions: prefs.accepts_prospective_questions,
    email_connection_requests: prefs.email_connection_requests,
    email_messages: prefs.email_messages,
    email_answers: prefs.email_answers,
  };
}

function defaultRelationship(goals: OnboardingGoal[]): MembershipRelationship {
  if (goals.includes("attending")) return "enrolled";
  if (goals.includes("alumni_mentoring")) return "alumni";
  if (goals.includes("preparing_to_enroll")) return "admitted";
  return "prospective";
}

function effectivePublic(m: DraftMembership): boolean {
  return m.is_public ?? (m.is_primary && EXPERIENCED.includes(m.relationship));
}

function yearProblem(value: string): string | null {
  if (!value.trim()) return null;
  const year = Number(value);
  if (!Number.isInteger(year) || year < 1950 || year > 2100) return "Enter a year between 1950 and 2100.";
  return null;
}

function toPayload(draft: Draft): OnboardingComplete {
  const universityIds = new Set(draft.memberships.map((m) => m.university.id));
  return {
    goals: draft.goals,
    memberships: draft.memberships.map((m) => ({
      university_id: m.university.id,
      relationship: m.relationship,
      major_id: m.major?.id ?? null,
      graduation_year: m.graduation_year.trim() ? Number(m.graduation_year) : null,
      is_transfer: m.is_transfer,
      is_public: m.is_public,
      is_primary: m.is_primary,
    })),
    intended_major_ids: draft.intended_majors.map((m) => m.id),
    academic_year: draft.academic_year,
    courses: draft.courses
      .filter((c) => universityIds.has(c.course.university_id))
      .map((c) => ({ course_id: c.course.id, status: c.status })),
    interest_ids: draft.interest_ids,
    skills: draft.skills,
    connection_goals: draft.connection_goals,
    mentorship: draft.mentorship,
    available_to_help: draft.available_to_help,
    preferences: {
      discoverable: draft.discoverable,
      profile_visibility: draft.profile_visibility,
      accepts_connection_requests: draft.accepts_connection_requests,
      accepts_prospective_questions: draft.accepts_prospective_questions,
      email_connection_requests: draft.email_connection_requests,
      email_connection_accepted: draft.email_connection_requests,
      email_messages: draft.email_messages,
      email_answers: draft.email_answers,
    },
  };
}

type Update = (changes: Partial<Draft>) => void;

// --- Steps ---------------------------------------------------------------------------------

const STEPS = [
  { title: "What brings you to UniBridge?", description: "Choose everything that fits. This shapes what we suggest first." },
  { title: "Your universities", description: "Add the university you attend or attended, and any you're considering." },
  { title: "Academic information", description: "All optional. It helps us find people on a similar path." },
  { title: "Interests and skills", description: "Pick what you'd enjoy talking about or working on." },
  { title: "Who do you want to meet?", description: "Tell others what kind of connections you're open to." },
  { title: "Privacy and availability", description: "You're in control. You can change all of this later in Settings." },
] as const;

function GoalsStep({ draft, update }: { draft: Draft; update: Update }) {
  return (
    <ChoiceCards<OnboardingGoal>
      label="Goals"
      choices={choicesFrom(ONBOARDING_GOAL_LABELS)}
      value={draft.goals}
      onChange={(goals) => update({ goals })}
    />
  );
}

function UniversitiesStep({ draft, update, showErrors }: { draft: Draft; update: Update; showErrors: boolean }) {
  const memberships = draft.memberships;

  function patch(index: number, changes: Partial<DraftMembership>) {
    update({ memberships: memberships.map((m, i) => (i === index ? { ...m, ...changes } : m)) });
  }
  function add(university: UniversityOption) {
    const relationship = defaultRelationship(draft.goals);
    update({
      memberships: [
        ...memberships,
        {
          university,
          relationship,
          major: null,
          graduation_year: "",
          is_transfer: false,
          is_primary: memberships.length === 0,
          is_public: null,
        },
      ],
    });
  }
  function remove(index: number) {
    const removed = memberships[index];
    let next = memberships.filter((_, i) => i !== index);
    if (removed?.is_primary && next.length > 0) next = next.map((m, i) => ({ ...m, is_primary: i === 0 }));
    update({
      memberships: next,
      courses: draft.courses.filter((c) => c.course.university_id !== removed?.university.id),
    });
  }

  return (
    <div className="space-y-6">
      {memberships.length > 0 ? (
        <RadioGroup
          value={memberships.find((m) => m.is_primary)?.university.id ?? ""}
          onValueChange={(id) => update({ memberships: memberships.map((m) => ({ ...m, is_primary: m.university.id === id })) })}
          className="gap-4"
          aria-label="Primary university"
        >
          {memberships.map((m, index) => {
            const yearError = showErrors ? yearProblem(m.graduation_year) : null;
            const prefix = `membership-${m.university.id}`;
            return (
              // The legend sits in a layout row (not the fieldset's first child), so name the
              // group explicitly for assistive technology.
              <FieldSet key={m.university.id} aria-labelledby={`${prefix}-legend`} className="rounded-xl border bg-card p-4 sm:p-5">
                <div className="flex items-start justify-between gap-3">
                  <FieldLegend id={`${prefix}-legend`} className="mb-0 font-heading">
                    {m.university.name}
                  </FieldLegend>
                  <Button type="button" variant="ghost" size="icon-sm" aria-label={`Remove ${m.university.name}`} onClick={() => remove(index)}>
                    <Trash2 />
                  </Button>
                </div>
                <FieldGroup className="gap-4">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <Field>
                      <FieldLabel htmlFor={`${prefix}-relationship`}>Your relationship</FieldLabel>
                      <Select value={m.relationship} onValueChange={(value) => patch(index, { relationship: value as MembershipRelationship })}>
                        <SelectTrigger id={`${prefix}-relationship`} className="h-9 w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {Object.entries(RELATIONSHIP_LABELS).map(([value, text]) => (
                            <SelectItem key={value} value={value}>
                              {text}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <FieldDescription>{RELATIONSHIP_DESCRIPTIONS[m.relationship]}</FieldDescription>
                    </Field>
                    <Field>
                      <FieldLabel htmlFor={`${prefix}-major`}>
                        {EXPERIENCED.includes(m.relationship) ? "Major" : "Intended major here"} <span className="font-normal text-muted-foreground">(optional)</span>
                      </FieldLabel>
                      <MajorPicker id={`${prefix}-major`} value={m.major} onChange={(major) => patch(index, { major })} placeholder="Choose a major" />
                    </Field>
                    <Field data-invalid={Boolean(yearError) || undefined}>
                      <FieldLabel htmlFor={`${prefix}-year`}>
                        Graduation year <span className="font-normal text-muted-foreground">(optional)</span>
                      </FieldLabel>
                      <Input
                        id={`${prefix}-year`}
                        inputMode="numeric"
                        maxLength={4}
                        value={m.graduation_year}
                        aria-invalid={Boolean(yearError) || undefined}
                        onChange={(event) => patch(index, { graduation_year: event.target.value.replace(/\D/g, "") })}
                        placeholder="e.g. 2028"
                      />
                      <FieldError>{yearError}</FieldError>
                    </Field>
                    <div className="flex flex-col justify-end gap-3 pb-1">
                      <Field orientation="horizontal">
                        <Checkbox id={`${prefix}-transfer`} checked={m.is_transfer} onCheckedChange={(checked) => patch(index, { is_transfer: checked === true })} />
                        <FieldLabel htmlFor={`${prefix}-transfer`} className="font-normal">I transferred here</FieldLabel>
                      </Field>
                      <Field orientation="horizontal">
                        <RadioGroupItem id={`${prefix}-primary`} value={m.university.id} />
                        <FieldLabel htmlFor={`${prefix}-primary`} className="font-normal">My primary university</FieldLabel>
                      </Field>
                    </div>
                  </div>
                </FieldGroup>
              </FieldSet>
            );
          })}
        </RadioGroup>
      ) : (
        <p className="rounded-xl border border-dashed bg-card/40 p-6 text-center text-sm text-muted-foreground">
          No universities yet. Search below to add one, or continue and add them later.
        </p>
      )}
      {memberships.length < MAX_MEMBERSHIPS ? (
        <Field>
          <FieldLabel htmlFor="add-university">
            <Plus className="size-4" aria-hidden="true" /> Add a university
          </FieldLabel>
          <UniversityPicker
            id="add-university"
            value={null}
            clearable={false}
            placeholder="Search and select to add"
            onChange={(university) => university && add(university)}
            exclude={memberships.map((m) => m.university.id)}
          />
          <FieldDescription>Considering several? Add each one. We&apos;ll also save them to your list.</FieldDescription>
        </Field>
      ) : (
        <p className="text-sm text-muted-foreground">You can add up to {MAX_MEMBERSHIPS} universities.</p>
      )}
    </div>
  );
}

function AcademicStep({ draft, update }: { draft: Draft; update: Update }) {
  const [majorPick, setMajorPick] = useState<MajorRef | null>(null);
  const exploring = draft.memberships.length === 0 || draft.memberships.some((m) => !EXPERIENCED.includes(m.relationship));
  return (
    <FieldGroup>
      <Field>
        <FieldLabel htmlFor="academic-year">Academic year</FieldLabel>
        <Select value={draft.academic_year ?? "none"} onValueChange={(value) => update({ academic_year: value === "none" ? null : (value as AcademicYear) })}>
          <SelectTrigger id="academic-year" className="h-9 w-full sm:w-72">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none">Prefer not to say</SelectItem>
            {Object.entries(ACADEMIC_YEAR_LABELS).map(([value, text]) => (
              <SelectItem key={value} value={value}>
                {text}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      {exploring ? (
        <Field>
          <FieldLabel htmlFor="intended-major">Majors you&apos;re interested in</FieldLabel>
          {draft.intended_majors.length > 0 ? (
            <ul className="flex flex-wrap gap-2">
              {draft.intended_majors.map((major) => (
                <li key={major.id}>
                  <Badge variant="secondary" className="h-7 gap-1 pr-1 pl-2.5 text-sm">
                    {major.name}
                    <button
                      type="button"
                      aria-label={`Remove ${major.name}`}
                      className="rounded-full p-0.5 hover:bg-muted-foreground/15"
                      onClick={() => update({ intended_majors: draft.intended_majors.filter((m) => m.id !== major.id) })}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </Badge>
                </li>
              ))}
            </ul>
          ) : null}
          {draft.intended_majors.length < MAX_INTENDED_MAJORS ? (
            <MajorPicker
              id="intended-major"
              value={majorPick}
              clearable={false}
              exclude={draft.intended_majors.map((m) => m.id)}
              placeholder="Add a major"
              onChange={(major) => {
                if (major) update({ intended_majors: [...draft.intended_majors, major] });
                setMajorPick(null);
              }}
            />
          ) : null}
          <FieldDescription>Up to {MAX_INTENDED_MAJORS}. Used to suggest students in those majors.</FieldDescription>
        </Field>
      ) : null}
      {draft.memberships.map((m) => (
        <CourseSection key={m.university.id} membership={m} draft={draft} update={update} />
      ))}
    </FieldGroup>
  );
}

function CourseSection({ membership, draft, update }: { membership: DraftMembership; draft: Draft; update: Update }) {
  const [pick, setPick] = useState<CourseOut | null>(null);
  const experienced = EXPERIENCED.includes(membership.relationship);
  const mine = draft.courses.filter((c) => c.course.university_id === membership.university.id);
  const id = `courses-${membership.university.id}`;
  return (
    <Field>
      <FieldLabel htmlFor={id}>Courses at {membership.university.short_name || membership.university.name}</FieldLabel>
      {mine.length > 0 ? (
        <ul className="divide-y rounded-lg border bg-card">
          {mine.map((entry) => (
            <li key={entry.course.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <span className="min-w-0 flex-1 text-sm">
                <span className="font-medium">{entry.course.code}</span> <span className="text-muted-foreground">{entry.course.title}</span>
              </span>
              <Select
                value={entry.status}
                onValueChange={(status) =>
                  update({ courses: draft.courses.map((c) => (c.course.id === entry.course.id ? { ...c, status: status as CourseStatus } : c)) })
                }
              >
                <SelectTrigger size="sm" aria-label={`Status for ${entry.course.code}`}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(COURSE_STATUS_LABELS).map(([value, text]) => (
                    <SelectItem key={value} value={value}>
                      {text}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`Remove ${entry.course.code}`}
                onClick={() => update({ courses: draft.courses.filter((c) => c.course.id !== entry.course.id) })}
              >
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {draft.courses.length < MAX_COURSES ? (
        <CoursePicker
          id={id}
          universityId={membership.university.id}
          value={pick}
          clearable={false}
          exclude={mine.map((c) => c.course.id)}
          placeholder="Add a course by code or title"
          onChange={(course) => {
            if (course) {
              update({ courses: [...draft.courses, { course, status: experienced ? "completed" : "planned" }] });
            }
            setPick(null);
          }}
        />
      ) : null}
    </Field>
  );
}

function InterestsStep({ draft, update }: { draft: Draft; update: Update }) {
  return (
    <FieldGroup>
      <FieldSet>
        <FieldLegend variant="label">Interests</FieldLegend>
        <InterestSelector value={draft.interest_ids} onChange={(interest_ids) => update({ interest_ids })} />
      </FieldSet>
      <Field>
        <FieldLabel htmlFor="skills">Skills</FieldLabel>
        <SkillInput id="skills" value={draft.skills} onChange={(skills) => update({ skills })} />
      </Field>
    </FieldGroup>
  );
}

function ConnectionsStep({ draft, update }: { draft: Draft; update: Update }) {
  return (
    <FieldGroup>
      <FieldSet>
        <FieldLegend variant="label">I&apos;d like to…</FieldLegend>
        <ChoiceCards<ConnectionGoal>
          label="Connection goals"
          choices={choicesFrom(CONNECTION_GOAL_LABELS)}
          value={draft.connection_goals}
          onChange={(connection_goals) => update({ connection_goals })}
        />
      </FieldSet>
      <FieldSet>
        <FieldLegend variant="label">Mentorship</FieldLegend>
        <ChoiceCards<MentorshipPreference>
          label="Mentorship"
          multiple={false}
          choices={choicesFrom(MENTORSHIP_LABELS)}
          value={[draft.mentorship]}
          onChange={([mentorship]) => {
            if (mentorship) update({ mentorship });
          }}
        />
      </FieldSet>
      <SwitchRow
        id="available-to-help"
        label="I'm available to help"
        description="Shows prospective students you're happy to answer questions right now."
        checked={draft.available_to_help}
        onCheckedChange={(available_to_help) => update({ available_to_help })}
      />
    </FieldGroup>
  );
}

function PrivacyStep({ draft, update }: { draft: Draft; update: Update }) {
  return (
    <FieldGroup>
      <SwitchRow
        id="discoverable"
        label="Show me in student search and recommendations"
        description="Off by default. When off, only people you contact can find your profile."
        checked={draft.discoverable}
        onCheckedChange={(discoverable) => update({ discoverable })}
      />
      <FieldSet>
        <FieldLegend variant="label">Who can view my profile</FieldLegend>
        <RadioGroup value={draft.profile_visibility} onValueChange={(value) => update({ profile_visibility: value as ProfileVisibility })}>
          {Object.entries(VISIBILITY_LABELS).map(([value, option]) => (
            <Field key={value} orientation="horizontal" className="items-start rounded-lg border bg-card p-3">
              <RadioGroupItem id={`visibility-${value}`} value={value} className="mt-0.5" />
              <div>
                <FieldLabel htmlFor={`visibility-${value}`}>{option.label}</FieldLabel>
                <FieldDescription>{option.description}</FieldDescription>
              </div>
            </Field>
          ))}
        </RadioGroup>
      </FieldSet>
      {draft.memberships.length > 0 ? (
        <FieldSet>
          <FieldLegend variant="label">Affiliations shown on my profile</FieldLegend>
          <FieldDescription>Hidden affiliations are never shown and never used to match you.</FieldDescription>
          {draft.memberships.map((m, index) => (
            <SwitchRow
              key={m.university.id}
              id={`public-${m.university.id}`}
              label={`${m.university.name} · ${label(RELATIONSHIP_LABELS, m.relationship)}`}
              checked={effectivePublic(m)}
              onCheckedChange={(checked) =>
                update({ memberships: draft.memberships.map((item, i) => (i === index ? { ...item, is_public: checked } : item)) })
              }
            />
          ))}
        </FieldSet>
      ) : null}
      <SwitchRow
        id="accepts-requests"
        label="Accept connection requests"
        description="You can pause requests at any time."
        checked={draft.accepts_connection_requests}
        onCheckedChange={(accepts_connection_requests) => update({ accepts_connection_requests })}
      />
      <SwitchRow
        id="accepts-prospective"
        label="Accept questions from prospective students"
        checked={draft.accepts_prospective_questions}
        onCheckedChange={(accepts_prospective_questions) => update({ accepts_prospective_questions })}
      />
      <FieldSet>
        <FieldLegend variant="label">Email me about</FieldLegend>
        <SwitchRow
          id="email-requests"
          label="Connection requests and acceptances"
          checked={draft.email_connection_requests}
          onCheckedChange={(email_connection_requests) => update({ email_connection_requests })}
        />
        <SwitchRow
          id="email-messages"
          label="New messages"
          description="At most one email per conversation every 6 hours."
          checked={draft.email_messages}
          onCheckedChange={(email_messages) => update({ email_messages })}
        />
        <SwitchRow
          id="email-answers"
          label="Answers to my questions"
          checked={draft.email_answers}
          onCheckedChange={(email_answers) => update({ email_answers })}
        />
      </FieldSet>
    </FieldGroup>
  );
}

// --- Wizard --------------------------------------------------------------------------------

function Wizard({ profile }: { profile: OwnProfile }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Draft>(() => draftFromProfile(profile));
  const [step, setStep] = useState(0);
  const [showErrors, setShowErrors] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const update: Update = (changes) => setDraft((current) => ({ ...current, ...changes }));

  const complete = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/onboarding/complete", { body: toPayload(draft) })),
    onSuccess: (saved) => {
      queryClient.setQueryData(qk.profile.me, saved);
      // Marking onboarding done lets OnboardingWizard (the only place that navigates away)
      // send the member on; the refetch then brings the rest of `me` up to date.
      queryClient.setQueryData<Me | null>(qk.me, (old) => (old ? { ...old, onboarding_completed: true } : old));
      void queryClient.invalidateQueries({ queryKey: qk.me });
      void queryClient.invalidateQueries({ queryKey: qk.memberships });
      toast.success("You're all set. Welcome to UniBridge!");
    },
  });

  useEffect(() => {
    headingRef.current?.focus();
  }, [step]);

  const stepProblem =
    step === 0 && draft.goals.length === 0
      ? "Choose at least one option to continue."
      : step === 1 && draft.memberships.some((m) => yearProblem(m.graduation_year))
        ? "Check the graduation years above."
        : null;

  function next() {
    if (stepProblem) {
      setShowErrors(true);
      return;
    }
    setShowErrors(false);
    if (step < STEPS.length - 1) {
      setStep(step + 1);
      window.scrollTo({ top: 0 });
    } else {
      complete.mutate();
    }
  }

  const current = STEPS[step]!;
  const last = step === STEPS.length - 1;
  const busy = complete.isPending || complete.isSuccess;
  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            Step {step + 1} of {STEPS.length}
          </span>
          <span>{Math.round(((step + 1) / STEPS.length) * 100)}%</span>
        </div>
        <Progress value={((step + 1) / STEPS.length) * 100} aria-label="Onboarding progress" />
      </div>
      <div className="space-y-2">
        <h1 ref={headingRef} tabIndex={-1} className="text-2xl font-semibold tracking-tight outline-none sm:text-3xl">
          {current.title}
        </h1>
        <p className="text-muted-foreground">{current.description}</p>
      </div>
      {step === 0 ? <GoalsStep draft={draft} update={update} /> : null}
      {step === 1 ? <UniversitiesStep draft={draft} update={update} showErrors={showErrors} /> : null}
      {step === 2 ? <AcademicStep draft={draft} update={update} /> : null}
      {step === 3 ? <InterestsStep draft={draft} update={update} /> : null}
      {step === 4 ? <ConnectionsStep draft={draft} update={update} /> : null}
      {step === 5 ? <PrivacyStep draft={draft} update={update} /> : null}
      {showErrors && stepProblem ? <FormError message={stepProblem} /> : null}
      <FormError message={complete.isError ? errorMessage(complete.error, "We couldn't save your answers. Please try again.") : undefined} />
      <div className="flex items-center justify-between gap-3 border-t pt-6">
        <Button type="button" variant="ghost" disabled={step === 0 || busy} onClick={() => setStep(step - 1)}>
          <ArrowLeft /> Back
        </Button>
        <Button type="button" size="lg" disabled={busy} onClick={next}>
          {busy ? <Spinner /> : null}
          {last ? "Finish and go to my dashboard" : "Continue"}
          {!last ? <ArrowRight /> : null}
        </Button>
      </div>
    </div>
  );
}

/** `/onboarding`: six steps, saved in one request at the end (`POST /onboarding/complete`). */
export function OnboardingWizard() {
  const router = useRouter();
  const { data: me } = useMe();
  const done = Boolean(me?.onboarding_completed);
  const profile = useQuery({
    queryKey: qk.profile.me,
    queryFn: () => unwrap(api.GET("/api/v1/profiles/me")),
    enabled: Boolean(me) && !done,
  });

  // Finished (just now, or earlier and revisiting /onboarding): continue to where the member was
  // headed (remembered at registration), else the dashboard. Resolved once: the remembered path
  // is consumed on read.
  const destination = useRef<string | null>(null);
  useEffect(() => {
    if (!done) return;
    destination.current ??= takePostAuthPath();
    router.replace(destination.current);
  }, [done, router]);

  if (done || profile.isLoading || !me) return <LineSkeleton lines={6} />;
  if (profile.isError) return <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />;
  if (!profile.data) return <LineSkeleton lines={6} />;
  return <Wizard profile={profile.data} />;
}
