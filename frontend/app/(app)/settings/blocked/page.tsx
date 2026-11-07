import type { Metadata } from "next";

import { BlockedSettings } from "@/components/settings/blocked-settings";

export const metadata: Metadata = {
  title: "Blocked members",
};

export default function BlockedSettingsPage() {
  return <BlockedSettings />;
}
