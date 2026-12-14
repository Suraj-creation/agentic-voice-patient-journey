import { ArrowLeft, ShieldCheck } from "lucide-react";
import React, { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { ApiError } from "@/api/client";
import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";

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
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 py-10">
      <div className="mb-6 flex w-full max-w-md items-center justify-between">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Home
        </Link>
        <Link to="/login" className="text-xs font-medium text-primary hover:underline">
          Patient Portal Login
        </Link>
      </div>

      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-primary/10">
            <ShieldCheck className="h-5 w-5 text-primary" />
          </div>
          <CardTitle className="text-lg">Hospital Staff Dashboard Login</CardTitle>
          <div className="flex justify-center">
            <Badge variant="outline">Reception · Nurse · Doctor · Admin</Badge>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          <ErrorAlert message={error} />

          <form onSubmit={handleSubmit} className="space-y-3">
            <div className="space-y-1">
              <Label htmlFor="staff-email">Staff Email</Label>
              <Input
                id="staff-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="reception@hospital.example.com"
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="staff-password">Password</Label>
              <Input
                id="staff-password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter staff password"
              />
            </div>

            <Button type="submit" disabled={submitting} className="w-full">
              {submitting ? "Authenticating..." : "Sign In to Staff Console"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
