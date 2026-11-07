import type { ReactNode } from "react";

import { Container } from "@/components/layout/container";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

/** Shared layout for policy pages, which ship as clearly marked drafts for the pilot. */
export function LegalPage({
  title,
  updated,
  children,
}: {
  title: string;
  updated: string;
  children: ReactNode;
}) {
  return (
    <Container size="narrow" className="py-12 sm:py-16">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h1>
      <p className="mt-2 text-sm text-muted-foreground">Last updated {updated}</p>
      <Alert className="mt-6 border-warning/40 bg-warning/10">
        <AlertTitle>Draft for the pilot</AlertTitle>
        <AlertDescription>
          This document is a working draft for our pilot and has not yet been reviewed by legal
          counsel. It describes how the product works today and does not claim compliance with any
          specific regulation.
        </AlertDescription>
      </Alert>
      <div className="mt-8 space-y-6 text-[0.95rem] leading-7 [&_h2]:mt-10 [&_h2]:text-xl [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-2">
        {children}
      </div>
    </Container>
  );
}
