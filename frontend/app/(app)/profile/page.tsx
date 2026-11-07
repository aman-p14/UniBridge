import type { Metadata } from "next";

import { OwnProfileView } from "@/components/profile/own-profile-view";

export const metadata: Metadata = {
  title: "My profile",
};

export default function ProfilePage() {
  return <OwnProfileView />;
}
