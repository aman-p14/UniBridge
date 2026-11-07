import type { FieldValues, Path, UseFormReturn } from "react-hook-form";
import { toast } from "sonner";

import { errorMessage, isApiError } from "@/lib/api/errors";

/**
 * Map an API `validation_error` onto form fields. Returns true when at least one field error was
 * applied; otherwise sets a root error (shown by <FormError />) and returns false.
 */
export function applyApiErrors<T extends FieldValues>(
  form: UseFormReturn<T>,
  error: unknown,
  fallback = "We couldn't save that. Please try again.",
): boolean {
  if (isApiError(error)) {
    const fields = error.fieldErrors;
    const known = Object.keys(form.getValues());
    let applied = false;
    for (const [field, message] of Object.entries(fields)) {
      const name = field.split(".")[0] ?? field;
      if (known.includes(name)) {
        form.setError(name as Path<T>, { type: "server", message });
        applied = true;
      }
    }
    if (applied) return true;
    form.setError("root", { type: "server", message: errorMessage(error, fallback) });
    return false;
  }
  form.setError("root", { type: "server", message: fallback });
  return false;
}

/** Toast a friendly message for a failed mutation (non-form actions). */
export function toastError(error: unknown, fallback?: string) {
  toast.error(errorMessage(error, fallback));
}
