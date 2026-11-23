"use client";

import { type FormEvent, useId, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api/errors";
import type { LoginInput, RegisterInput } from "@/features/auth/api";

export type AuthMode = "login" | "register";

// Mirrors backend validation (app/schemas/auth.py) for instant feedback; the server stays the
// authority and its 422 field errors are shown too.
const USERNAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$/;
export const MIN_PASSWORD_LENGTH = 12;

type Field = "username" | "full_name" | "password";
type FieldErrors = Partial<Record<Field, string>>;

export function validate(mode: AuthMode, values: Record<Field, string>): FieldErrors {
  const errors: FieldErrors = {};
  if (mode === "register") {
    if (!USERNAME_PATTERN.test(values.username.trim())) {
      errors.username = "3–64 characters: letters, numbers, dot, dash or underscore.";
    }
    if (!values.full_name.trim()) errors.full_name = "Enter your name.";
    if (values.password.length < MIN_PASSWORD_LENGTH) {
      errors.password = `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
    }
  } else {
    if (!values.username.trim()) errors.username = "Enter your username.";
    if (!values.password) errors.password = "Enter your password.";
  }
  return errors;
}

interface AuthFormProps {
  mode: AuthMode;
  onLogin: (input: LoginInput) => Promise<unknown>;
  onRegister: (input: RegisterInput) => Promise<unknown>;
  onSuccess: () => void;
}

export function AuthForm({ mode, onLogin, onRegister, onSuccess }: AuthFormProps) {
  const id = useId();
  const [values, setValues] = useState<Record<Field, string>>({
    username: "",
    full_name: "",
    password: "",
  });
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const isRegister = mode === "register";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    const errors = validate(mode, values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setSubmitting(true);
    try {
      if (isRegister) {
        await onRegister({
          username: values.username.trim(),
          full_name: values.full_name.trim(),
          password: values.password,
        });
      } else {
        await onLogin({ username: values.username.trim(), password: values.password });
      }
      onSuccess();
    } catch (err) {
      if (err instanceof ApiError) {
        setFieldErrors(err.fieldErrors as FieldErrors);
        setFormError(err.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
      setValues((v) => ({ ...v, password: "" }));
    } finally {
      setSubmitting(false);
    }
  }

  const field = (name: Field, label: string, props: React.ComponentProps<typeof Input>) => {
    const inputId = `${id}-${name}`;
    const errorId = `${inputId}-error`;
    return (
      <div className="grid gap-2">
        <Label htmlFor={inputId}>{label}</Label>
        <Input
          id={inputId}
          name={name}
          value={values[name]}
          onChange={(e) => setValues((v) => ({ ...v, [name]: e.target.value }))}
          aria-invalid={fieldErrors[name] ? true : undefined}
          aria-describedby={fieldErrors[name] ? errorId : undefined}
          disabled={submitting}
          {...props}
        />
        {fieldErrors[name] && (
          <p id={errorId} className="text-destructive text-sm">
            {fieldErrors[name]}
          </p>
        )}
      </div>
    );
  };

  return (
    <Card className="w-full max-w-sm">
      <CardHeader>
        <CardTitle className="text-xl">
          {isRegister ? "Create your local account" : "Sign in to MeetMind"}
        </CardTitle>
        <CardDescription>
          {isRegister
            ? "MeetMind runs on your machine. This account protects your profile and project data."
            : "Welcome back."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form noValidate onSubmit={handleSubmit} className="grid gap-4">
          {formError && (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}
          {field("username", "Username", { autoComplete: "username", autoFocus: true })}
          {isRegister && field("full_name", "Full name", { autoComplete: "name" })}
          {field("password", "Password", {
            type: "password",
            autoComplete: isRegister ? "new-password" : "current-password",
          })}
          <Button type="submit" disabled={submitting}>
            {submitting ? "Please wait…" : isRegister ? "Create account" : "Sign in"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
