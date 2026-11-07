import type { Metadata } from "next";

import { ProfileEditView } from "@/components/profile/profile-edit-view";

export const metadata: Metadata = {
  title: "Edit profile",
};

export default function ProfileEditPage() {
  return <ProfileEditView />;
}
