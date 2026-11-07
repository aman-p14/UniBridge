import type { Metadata } from "next";

import { AffiliationsSettings } from "@/components/settings/affiliations-settings";

export const metadata: Metadata = {
  title: "Universities & verification",
};

export default function AffiliationsSettingsPage() {
  return <AffiliationsSettings />;
}
