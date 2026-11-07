import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/errors";
import { registerSchema, resetPasswordSchema } from "@/lib/validation/auth";
import { profileBasicsSchema, splitClubs } from "@/lib/validation/profile";

const validRegistration = {
  display_name: "Sam",
  email: "sam@example.com",
  password: "a-long-enough-passphrase",
  age_confirmed: true,
  terms_accepted: true,
};

describe("registerSchema", () => {
  it("accepts a complete registration", () => {
    expect(registerSchema.safeParse(validRegistration).success).toBe(true);
  });

  it("requires the 18+ attestation and terms acceptance", () => {
    const result = registerSchema.safeParse({ ...validRegistration, age_confirmed: false, terms_accepted: false });
    expect(result.success).toBe(false);
    const fields = result.error?.issues.map((issue) => issue.path.join("."));
    expect(fields).toEqual(expect.arrayContaining(["age_confirmed", "terms_accepted"]));
  });

  it("mirrors the API's 10-character password minimum", () => {
    expect(registerSchema.safeParse({ ...validRegistration, password: "short" }).success).toBe(false);
  });
});

describe("resetPasswordSchema", () => {
  it("flags mismatched confirmation on the confirm field", () => {
    const result = resetPasswordSchema.safeParse({ password: "a-long-enough-passphrase", confirm: "different-passphrase" });
    expect(result.success).toBe(false);
    expect(result.error?.issues[0]?.path).toEqual(["confirm"]);
  });
});

describe("profileBasicsSchema", () => {
  const base = {
    display_name: "Sam",
    headline: "",
    pronouns: "",
    bio: "",
    academic_year: "none",
    is_international: false,
    mentorship: "none",
    available_to_help: false,
    availability_note: "",
    connection_goals: [],
    clubs: "",
    career_goals: "",
    projects: [],
  };

  it("only accepts https project links (the API rejects others)", () => {
    const project = (url: string) => ({ ...base, projects: [{ name: "Robot", description: "", url }] });
    expect(profileBasicsSchema.safeParse(project("https://example.com/robot")).success).toBe(true);
    expect(profileBasicsSchema.safeParse(project("")).success).toBe(true);
    expect(profileBasicsSchema.safeParse(project("http://example.com")).success).toBe(false);
    expect(profileBasicsSchema.safeParse(project("https://user:pw@example.com")).success).toBe(false);
  });

  it("limits clubs to 10", () => {
    const clubs = Array.from({ length: 11 }, (_, i) => `Club ${i}`).join(", ");
    expect(profileBasicsSchema.safeParse({ ...base, clubs }).success).toBe(false);
  });
});

describe("splitClubs", () => {
  it("trims, collapses whitespace, drops blanks and duplicates", () => {
    expect(splitClubs(" Robotics  Club, ACM,, ACM ,")).toEqual(["Robotics Club", "ACM"]);
  });
});

describe("ApiError.fieldErrors", () => {
  it("maps validation details onto form field names", () => {
    const error = new ApiError(422, {
      error: {
        code: "validation_error",
        message: "Check the highlighted fields.",
        details: [
          { field: "body.password", message: "Choose a less common password." },
          { field: "body.email", message: "Enter a valid email address." },
        ],
      },
    });
    expect(error.fieldErrors).toEqual({
      password: "Choose a less common password.",
      email: "Enter a valid email address.",
    });
  });

  it("returns nothing for non-validation errors", () => {
    expect(new ApiError(401, { error: { code: "invalid_credentials", message: "x" } }).fieldErrors).toEqual({});
  });
});
