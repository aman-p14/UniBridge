import { DomainsNav } from "@/components/admin/domains/domain-ui";

/** Email domains (D4b-1): Domains, Requests, Reviews (administrators) and Groups. */
export default function AdminDomainsLayout({ children }: LayoutProps<"/admin/domains">) {
  return (
    <div className="space-y-5">
      <DomainsNav />
      {children}
    </div>
  );
}
