import { z } from "@/lib/validation/zod";

/** Mirrors backend/app/schemas/profiles.py (ProfileUpdate / ProjectIn). */
export const MAX_CLUBS = 10;
export const MAX_PROJECTS = 5;

const optionalText = (max: number) => z.string().trim().max(max, `Use at most ${max} characters.`);

const httpsUrl = z
  .string()
  .trim()
  .max(2048)
  .refine((value) => {
    if (!value) return true;
    try {
      const url = new URL(value);
      return url.protocol === "https:" && !url.username && !url.password;
    } catch {
      return false;
    }
  }, "Use a full https:// link.");

export const projectSchema = z.object({
  name: z.string().trim().min(1, "Give the project a name.").max(80, "Use at most 80 characters."),
  description: optionalText(300),
  url: httpsUrl,
});

export const profileBasicsSchema = z.object({
  display_name: z.string().trim().min(1, "Enter the name other members will see.").max(60, "Use at most 60 characters."),
  headline: optionalText(120),
  pronouns: optionalText(30),
  bio: optionalText(1000),
  academic_year: z.string(),
  is_international: z.boolean(),
  mentorship: z.string(),
  available_to_help: z.boolean(),
  availability_note: optionalText(200),
  connection_goals: z.array(z.string()),
  clubs: z
    .string()
    .refine((value) => splitClubs(value).length <= MAX_CLUBS, `List up to ${MAX_CLUBS} clubs.`)
    .refine((value) => splitClubs(value).every((club) => club.length <= 60), "Each club name can be up to 60 characters."),
  career_goals: optionalText(500),
  projects: z.array(projectSchema).max(MAX_PROJECTS, `Add up to ${MAX_PROJECTS} projects.`),
});
export type ProfileBasicsValues = z.infer<typeof profileBasicsSchema>;

/** "Robotics Club, ACM" → ["Robotics Club", "ACM"] (deduplicated, blanks dropped). */
export function splitClubs(value: string): string[] {
  return [...new Set(value.split(",").map((club) => club.replace(/\s+/g, " ").trim()).filter(Boolean))];
}
