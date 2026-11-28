import type { Metadata } from "next";

import { LegalPage } from "@/components/layout/legal-page";
import { siteConfig } from "@/lib/site";

export const metadata: Metadata = { title: "Privacy" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy at UniBridge" updated="October 2026">
      <p>
        UniBridge helps students find the right person for a specific question and have a safe
        conversation. We collect as little as we can to do that, and we never sell personal data or
        monetize private conversations.
      </p>

      <h2>What we store</h2>
      <ul>
        <li>Your account email, a salted password hash (Argon2id), and the date you confirmed you are 18 or older.</li>
        <li>The profile details you choose to add: name, headline, bio, universities, majors, courses, interests, skills, projects and goals.</li>
        <li>Your connections, messages, questions, answers, saved items and notifications.</li>
        <li>One row per day you are active (no browsing history), used only for aggregate metrics such as weekly active members.</li>
      </ul>

      <h2>School email verification</h2>
      <p>
        When you verify a school email, we send a one-time code and link to that address. We
        keep only the email <em>domain</em> (for example, utdallas.edu), the date, and a one-way keyed
        fingerprint that stops one address from verifying several accounts. We never store or show the
        address itself. A badge means you confirmed access to an address at that domain on that date.
        It doesn&apos;t confirm that you are enrolled or graduated, or who you are, and it is not an
        endorsement by the university.
      </p>

      <h2>Who can see what</h2>
      <ul>
        <li>Your profile is visible to signed-in members, your university community, or only your connections, as you choose.</li>
        <li>You appear in student search only if you turn on discovery.</li>
        <li>Each university affiliation can be public or private. Private affiliations are never shown or used to match you.</li>
        <li>Your courses follow their own visibility setting, and course terms are never shown to others.</li>
        <li>Public questions and answers show your academic context only when you choose to share it on that post.</li>
        <li>Direct messages are visible only to the people in the conversation. Moderators can review specific messages only when a participant reports them and agrees to share them.</li>
      </ul>

      <h2>Retention and deletion</h2>
      <ul>
        <li>You can delete your account at any time in Settings. Your personal data is removed immediately. Messages you sent remain visible to the other person as from “Deleted user” unless the conversation has no remaining participants, in which case it is deleted.</li>
        <li>Email content is encrypted while queued and erased after delivery. Delivery records are deleted after 14 days.</li>
        <li>Deleted posts are fully purged after 30 days unless they are part of an open safety report. Report evidence is purged 12 months after resolution.</li>
        <li>If an account is deleted while under a safety restriction, we keep a one-way fingerprint of its email to prevent the restriction being evaded.</li>
      </ul>

      <h2>No AI on private data</h2>
      <p>
        UniBridge does not use AI on your private messages or sensitive information. Any future AI
        features will be opt-in, clearly labelled, and limited to public, consented content.
      </p>

      <h2>Contact</h2>
      <p>Questions or requests about your data: {siteConfig.supportEmail}.</p>
    </LegalPage>
  );
}
