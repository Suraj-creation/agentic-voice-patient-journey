import { Activity, ArrowLeft } from "lucide-react";
import React, { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { ApiError, api } from "@/api/client";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";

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
        // Create initial synthetic patient profile linked to the new account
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
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 py-10">
      <div className="mb-6 flex w-full max-w-md items-center justify-between">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Home
        </Link>
        <Link
          to="/staff/login"
          className="text-xs font-medium text-primary hover:underline"
        >
          Hospital Staff Login
        </Link>
      </div>

      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-primary/10">
            <Activity className="h-5 w-5 text-primary" />
          </div>
          <CardTitle className="text-lg">Patient Portal Access</CardTitle>
          <div className="flex justify-center">
            <Badge variant="secondary">Synthetic Data Only</Badge>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          <div className="grid grid-cols-2 gap-2 rounded-md bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`rounded py-1.5 text-xs font-semibold transition-colors ${
                mode === "login" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`rounded py-1.5 text-xs font-semibold transition-colors ${
                mode === "register" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
              }`}
            >
              Register
            </button>
          </div>

          <ErrorAlert message={error} />

          <form onSubmit={handleSubmit} className="space-y-3">
            {mode === "register" && (
              <>
                <div className="grid grid-cols-2 gap-2">
                  <div className="space-y-1">
                    <Label htmlFor="first-name">First Name</Label>
                    <Input
                      id="first-name"
                      required
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      placeholder="Alice"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="last-name">Last Name</Label>
                    <Input
                      id="last-name"
                      required
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      placeholder="Patient"
                    />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="pref-lang">Preferred Language</Label>
                  <select
                    id="pref-lang"
                    value={preferredLanguage}
                    onChange={(e) => setPreferredLanguage(e.target.value)}
                    className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                  >
                    <option value="en">English (EN)</option>
                    <option value="es">Español (ES)</option>
                    <option value="hi">हिन्दी (HI)</option>
                  </select>
                </div>
              </>
            )}

            <div className="space-y-1">
              <Label htmlFor="patient-email">Email Address</Label>
              <Input
                id="patient-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="alice@example.com"
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="patient-password">Password</Label>
              <Input
                id="patient-password"
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "Minimum 8 characters" : "Enter password"}
              />
            </div>

            <Button type="submit" disabled={submitting} className="w-full">
              {submitting
                ? "Please wait..."
                : mode === "login"
                  ? "Sign In to Patient Portal"
                  : "Create Patient Account"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
