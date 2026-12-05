import { DirectoryNav } from "@/components/admin/directory/directory-ui";

/** D5: imports, review and publication of the institution directory (administrators). */
export default function AdminDirectoryLayout({ children }: LayoutProps<"/admin/directory">) {
  return (
    <div className="space-y-5">
      <DirectoryNav />
      {children}
    </div>
  );
}
