import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "@/lib/api/errors";

/**
 * Push a 422's field errors into react-hook-form. `mapPath` translates API paths to form field
 * names, returning `null` for paths with no matching input. Returns the messages that couldn't be
 * attached to a field, so the caller can show them in a form-level alert.
 */
export function applyServerErrors<T extends FieldValues>(
  error: ApiError,
  setError: UseFormSetError<T>,
  mapPath: (apiPath: string) => string | null = (p) => p,
): string[] {
  const unmatched: string[] = [];
  for (const [apiPath, message] of Object.entries(error.fieldErrors)) {
    const field = apiPath ? mapPath(apiPath) : null;
    if (field) {
      setError(field as Path<T>, { type: "server", message });
    } else {
      unmatched.push(apiPath ? `${apiPath}: ${message}` : message);
    }
  }
  return unmatched;
}

/**
 * Turn a failed save into form-level messages. Validation errors are first offered to
 * `attachFieldErrors` (which returns the ones it couldn't place on a field).
 */
export function describeSaveError(
  error: unknown,
  attachFieldErrors: (error: ApiError) => string[],
): string[] {
  if (error instanceof ApiError && error.code === "validation_error") {
    const unmatched = attachFieldErrors(error);
    return unmatched.length ? unmatched : ["Some fields need attention."];
  }
  return [error instanceof ApiError ? error.message : "Couldn't save. Please try again."];
}
