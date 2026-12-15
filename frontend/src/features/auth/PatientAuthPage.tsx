import React, { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { AuthShell } from "@/features/auth/AuthShell";

export function PatientAuthPage() {
  const { user, isStaff, loginPatient, registerPatient } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) {
    return <Navigate to={isStaff ? "/staff" : "/patient"} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        const loggedIn = await loginPatient(email.trim(), password);
        navigate(loggedIn.role === "patient" ? "/patient" : "/staff");
      } else {
        const fullName = `${firstName.trim()} ${lastName.trim()}`.trim();
        await registerPatient({
          email: email.trim(),
          password,
          full_name: fullName,
        });
        // Create the initial patient profile linked to the new account
        await api.patients.create({
          first_name: firstName.trim(),
          last_name: lastName.trim(),
          email: email.trim(),
          preferred_language: preferredLanguage,
        });
        navigate("/patient");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      title={mode === "login" ? "Welcome back" : "Create your account"}
      subtitle={
        mode === "login"
          ? "Sign in to see your appointments, queue and care updates."
          : "Register once to book visits and follow your care."
      }
      crossLink={{ to: "/staff/login", label: "Hospital staff sign in" }}
    >
      <div className="space-y-5">
        <div role="group" aria-label="Sign in or register" className="grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1">
          {(["login", "register"] as const).map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={mode === m}
              onClick={() => {
                setMode(m);
                setError(null);
              }}
              className={`h-9 cursor-pointer rounded-md text-sm font-semibold transition-colors ${
                mode === m ? "bg-surface text-brand-800 shadow-e1" : "text-ink-2 hover:text-ink"
              }`}
            >
              {m === "login" ? "Sign In" : "Register"}
            </button>
          ))}
        </div>

        <ErrorAlert message={error} />

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "register" && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <Field id="first-name" label="First name" required>
                  <Input
                    required
                    autoComplete="given-name"
                    value={firstName}
                    onChange={(e) => setFirstName(e.target.value)}
                  />
                </Field>
                <Field id="last-name" label="Last name" required>
                  <Input
                    required
                    autoComplete="family-name"
                    value={lastName}
                    onChange={(e) => setLastName(e.target.value)}
                  />
                </Field>
              </div>
              <Field id="pref-lang" label="Preferred language">
                <Select value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value)}>
                  <option value="en">English (EN)</option>
                  <option value="es">Español (ES)</option>
                  <option value="hi">हिन्दी (HI)</option>
                </Select>
              </Field>
            </>
          )}

          <Field id="patient-email" label="Email address" required>
            <Input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
            />
          </Field>

          <Field
            id="patient-password"
            label="Password"
            required
            hint={mode === "register" ? "At least 8 characters." : undefined}
          >
            <Input
              type="password"
              autoComplete={mode === "register" ? "new-password" : "current-password"}
              required
              minLength={mode === "register" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>

          <Button type="submit" size="lg" disabled={submitting} className="w-full">
            {submitting
              ? "Please wait..."
              : mode === "login"
                ? "Sign In to Patient Portal"
                : "Create Patient Account"}
          </Button>
        </form>
      </div>
    </AuthShell>
  );
}
