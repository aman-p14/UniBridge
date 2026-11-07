import { redirect } from "next/navigation";

/** `/settings` (user menu link) opens the first section. */
export default function SettingsPage() {
  redirect("/settings/account");
}
