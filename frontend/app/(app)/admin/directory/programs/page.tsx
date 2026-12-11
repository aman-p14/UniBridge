import type { Metadata } from "next";

import { ProgramImportsView } from "@/components/admin/directory/program-imports";

export const metadata: Metadata = { title: "Program imports" };

export default function AdminProgramImportsPage() {
  return <ProgramImportsView />;
}
