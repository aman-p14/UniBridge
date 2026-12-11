import type { Metadata } from "next";

import { LegalPage } from "@/components/layout/legal-page";
import { siteConfig } from "@/lib/site";

export const metadata: Metadata = { title: "Privacy" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy at UniBridge" updated="December 2026">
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
        <li>A short request log for running the service and investigating problems: the page or API address, time, result and, when you are signed in, your account ID. It doesn&apos;t include your IP address or anything you typed. We keep it for up to 30 days.</li>
        <li>To limit abuse, such as repeated sign-in attempts, we count requests per IP address. These counters hold your IP address for up to two days.</li>
      </ul>

      <h2>Cookies and storage in your browser</h2>
      <ul>
        <li>We use only the cookies the site needs to work: a session cookie that keeps you signed in (it expires after 14 days without use, and after 30 days at most) and a security token that protects your requests. Staff accounts get a separate staff session that lasts up to 8 hours.</li>
        <li>No advertising or analytics cookies, and no third-party trackers.</li>
        <li>Your browser also remembers your light or dark theme, the page to return to after signing in, and, in the current tab only, unfinished onboarding answers.</li>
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
        <li>UniBridge staff (moderators and administrators) see what they need to handle reports and keep members safe, such as reported content and a reported member&apos;s moderation history. Every staff action is recorded in an audit log.</li>
      </ul>

      <h2>Service providers</h2>
      <p>
        UniBridge runs on outside services: a hosting provider for the website, servers and database,
        and an email provider that delivers our emails (sign-up, password reset, verification codes and
        notifications). They process data only to provide those services to us.{" "}
        <strong>To be confirmed before launch:</strong> the planned providers are Render (hosting and
        database, in the United States) and Postmark (email delivery).
      </p>

      <h2>Retention and deletion</h2>
      <ul>
        <li>You can delete your account at any time in Settings. Your account, profile, affiliations, connections and saved items are deleted immediately, and we email you a confirmation.</li>
        <li>Messages you sent remain visible to the other person as from “Deleted user”, unless the conversation has no remaining participants, in which case it is deleted.</li>
        <li>Your public questions and answers stay up without your name, unless you choose to delete them when you delete your account.</li>
        <li>Deleted data can remain in our backups until those backups expire, up to 7 days later (to be confirmed with our hosting plan).</li>
        <li>Email content is encrypted while queued and erased after delivery. Delivery records are deleted after 14 days.</li>
        <li>The text of posts you delete is to be erased 30 days later, unless it is part of an open safety report, and staff copies of reported content 12 months after the report is resolved. <strong>Draft:</strong> this automatic erasure isn&apos;t switched on yet; until it is, that content is kept.</li>
        <li>If an account is deleted while under a safety restriction, we keep a one-way fingerprint of its email for one year to prevent the restriction being evaded. A record that an account was deleted, without personal details, stays in our audit log.</li>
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
