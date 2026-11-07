import type { Metadata } from "next";

import { PrivacySettings } from "@/components/settings/preference-settings";

export const metadata: Metadata = {
  title: "Privacy settings",
};

export default function PrivacySettingsPage() {
  return <PrivacySettings />;
}
