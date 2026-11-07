import type { Metadata } from "next";

import { ConfirmEmailChangeView } from "@/components/auth/confirm-email-change-view";

export const metadata: Metadata = {
  title: "Confirm your new email",
  robots: { index: false },
};

export default function ConfirmEmailChangePage() {
  return <ConfirmEmailChangeView />;
}
