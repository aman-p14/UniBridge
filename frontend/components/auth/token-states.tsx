import { LinkIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { AuthHeader } from "@/components/auth/auth-header";
import { LineSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";

/** Shown by token pages (`#token=` links) before hydration has read the fragment. */
export function TokenLoading() {
  return <LineSkeleton lines={4} />;
}

/** Shown when a token page was opened without a token, or the token was rejected. */
export function TokenProblem({
  title,
  description,
  action,
}: {
  title: string;
  description: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="space-y-6">
      <AuthHeader icon={LinkIcon} title={title} description={description} />
      <div className="flex flex-col gap-2 sm:flex-row">
        {action}
        <Button variant="outline" asChild>
          <Link href="/">Go home</Link>
        </Button>
      </div>
    </div>
  );
}
