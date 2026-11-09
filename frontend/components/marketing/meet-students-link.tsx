"use client";

import Link from "next/link";
import type { ComponentProps } from "react";

import { useMeAfterHydration } from "@/hooks/use-me";

/** Sign-up, then on to student search once the account is ready. */
export const REGISTER_THEN_STUDENTS = `/register?next=${encodeURIComponent("/students")}`;

/**
 * A link to student search, which needs an account: signed-out visitors go to sign-up (not to
 * a "Welcome back" sign-in screen), members go straight there. Visitors are the default until
 * the session is known, because marketing pages render before it is.
 */
export function MeetStudentsLink(props: Omit<ComponentProps<typeof Link>, "href">) {
  const { data: me } = useMeAfterHydration();
  return <Link {...props} href={me ? "/students" : REGISTER_THEN_STUDENTS} />;
}
