import { z } from "@/lib/validation/zod";

/**
 * Client-side checks that mirror the API's limits (backend/app/schemas/auth.py and
 * app/core/passwords.py). The API stays the authority: e.g. the common-password and
 * "contains your email" rules are only enforced server-side and come back as field errors.
 */
export const PASSWORD_MIN = 10;
export const PASSWORD_MAX = 128;

const email = z.string().trim().min(1, "Enter your email address.").max(320).pipe(z.email("Enter a valid email address."));

const newPassword = z
  .string()
  .min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters.`)
  .max(PASSWORD_MAX, `Use at most ${PASSWORD_MAX} characters.`);

export const loginSchema = z.object({
  email,
  password: z.string().min(1, "Enter your password.").max(1024),
});
export type LoginValues = z.infer<typeof loginSchema>;

export const registerSchema = z.object({
  display_name: z.string().trim().min(1, "Enter the name other members will see.").max(60, "Use at most 60 characters."),
  email,
  password: newPassword,
  age_confirmed: z.boolean().refine((value) => value, { error: "You must be 18 or older to join the pilot." }),
  terms_accepted: z.boolean().refine((value) => value, { error: "Please accept the terms and community guidelines." }),
});
export type RegisterValues = z.infer<typeof registerSchema>;

export const forgotPasswordSchema = z.object({ email });
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;

export const resetPasswordSchema = z
  .object({ password: newPassword, confirm: z.string() })
  .refine((values) => values.password === values.confirm, {
    error: "The passwords don't match.",
    path: ["confirm"],
  });
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;

export const changePasswordSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password.").max(1024),
    new_password: newPassword,
    confirm: z.string(),
  })
  .refine((values) => values.new_password === values.confirm, {
    error: "The passwords don't match.",
    path: ["confirm"],
  });
export type ChangePasswordValues = z.infer<typeof changePasswordSchema>;

export const changeEmailSchema = z.object({
  new_email: email,
  password: z.string().min(1, "Confirm with your password.").max(1024),
});
export type ChangeEmailValues = z.infer<typeof changeEmailSchema>;

export const deleteAccountSchema = z.object({
  password: z.string().min(1, "Confirm with your password.").max(1024),
  delete_content: z.boolean(),
});
export type DeleteAccountValues = z.infer<typeof deleteAccountSchema>;
