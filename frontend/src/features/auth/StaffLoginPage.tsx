import React, { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import { ApiError } from "@/api/client";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/context/AuthContext";
import { AuthShell } from "@/features/auth/AuthShell";

export function StaffLoginPage() {
  const { user, isStaff, loginStaff } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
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
      await loginStaff(email.trim(), password);
      navigate("/staff");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Staff authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      title="Staff sign in"
      subtitle="Reception, nursing, doctors and administration."
      crossLink={{ to: "/login", label: "Patient sign in" }}
    >
      <div className="space-y-4">
        <ErrorAlert message={error} />
        <form onSubmit={handleSubmit} className="space-y-4">
          <Field id="staff-email" label="Work email" required>
            <Input
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@hospital.org"
            />
          </Field>
          <Field id="staff-password" label="Password" required>
            <Input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Button type="submit" size="lg" disabled={submitting} className="w-full">
            {submitting ? "Authenticating..." : "Sign In to Staff Console"}
          </Button>
        </form>
      </div>
    </AuthShell>
  );
}
