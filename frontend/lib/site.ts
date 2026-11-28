import { DEFAULT_SUPPORT_EMAIL } from "@/lib/deploy-config";

/**
 * Product identity in one place. "UniBridge" is a working name: change it here.
 */
export const siteConfig = {
  name: "UniBridge",
  tagline: "Discover Your University. Find Your People.",
  description:
    "Connect with real students, explore authentic university experiences, and build meaningful connections before and after you enroll.",
  // Set NEXT_PUBLIC_SUPPORT_EMAIL for deployments (required when ENVIRONMENT=production; see
  // lib/deploy-config.ts). The .example default is for local development only.
  supportEmail: process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim() || DEFAULT_SUPPORT_EMAIL,
} as const;
