import type { Metadata } from "next";

import { LegalPage } from "@/components/layout/legal-page";

export const metadata: Metadata = { title: "Terms" };

export default function TermsPage() {
  return (
    <LegalPage title="Terms of use" updated="October 2026">
      <h2>Who can join</h2>
      <p>
        During the pilot, UniBridge is open to people who are 18 or older. You confirm this when you
        create an account. One person, one account.
      </p>

      <h2>What UniBridge is and isn’t</h2>
      <ul>
        <li>UniBridge is an independent community. It is not affiliated with, operated by, or endorsed by any university.</li>
        <li>Student answers are personal experiences, not official university information. Always confirm important details (deadlines, requirements, costs) with the university.</li>
        <li>University facts shown on UniBridge are labelled with their source. Demo data is marked as such.</li>
      </ul>

      <h2>Your responsibilities</h2>
      <ul>
        <li>Be honest about your relationship with each university. Don’t impersonate anyone or misrepresent verification.</li>
        <li>Follow the community guidelines. Don’t harass, spam, or share other people’s private information.</li>
        <li>Keep your password private. You’re responsible for activity on your account.</li>
      </ul>

      <h2>Moderation</h2>
      <p>
        We may hide content, restrict or suspend accounts, or remove verification that violates these
        terms or the guidelines. Moderation actions are logged, and you can contact support if you
        believe we made a mistake.
      </p>

      <h2>Ending your account</h2>
      <p>You can delete your account at any time from Settings → Account.</p>
    </LegalPage>
  );
}
