import type { Metadata } from "next";

import { LegalPage } from "@/components/layout/legal-page";

export const metadata: Metadata = { title: "Community guidelines" };

export default function GuidelinesPage() {
  return (
    <LegalPage title="Community guidelines" updated="October 2026">
      <p>
        UniBridge works when students can trust each other. These guidelines keep conversations
        useful, honest and safe.
      </p>

      <h2>Be genuinely helpful</h2>
      <ul>
        <li>Share your own experience and say when it is just that: your experience.</li>
        <li>Don’t present opinions as official facts. Point people to official sources for requirements, deadlines and costs.</li>
        <li>Answer the question that was asked, and be kind to newcomers.</li>
      </ul>

      <h2>Be respectful</h2>
      <ul>
        <li>No harassment, bullying, hate, or discrimination.</li>
        <li>No unwanted romantic or sexual messages. UniBridge is for academic and professional connections.</li>
        <li>Respect “no”. If someone declines a request or stops replying, move on.</li>
      </ul>

      <h2>Be honest</h2>
      <ul>
        <li>Represent your relationship with each university accurately.</li>
        <li>Don’t impersonate students, staff, the university, or UniBridge.</li>
        <li>No spam, scams, selling, or recruiting without clear disclosure.</li>
      </ul>

      <h2>Protect privacy</h2>
      <ul>
        <li>Don’t share other people’s personal information or private messages without their consent.</li>
        <li>Never ask for passwords, verification codes, or financial information.</li>
      </ul>

      <h2>If something feels wrong</h2>
      <p>
        Use <strong>Block</strong> to stop someone contacting you, and <strong>Report</strong> to let our
        moderators know. For message reports, you choose exactly which messages to share with
        moderators. If you are ever in danger, contact local emergency services first.
      </p>
    </LegalPage>
  );
}
