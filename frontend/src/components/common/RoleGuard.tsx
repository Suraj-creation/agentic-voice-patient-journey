import React from "react";
import { Navigate, useLocation } from "react-router-dom";

import { LoadingState } from "@/components/common/FeedbackStates";
import { useAuth } from "@/context/AuthContext";
import type { UserRole } from "@/types/api";

export function RoleGuard({
  allowedRoles,
  redirectTo,
  children,
}: {
  allowedRoles: UserRole[];
  redirectTo: string;
  children: React.ReactNode;
}) {
  const { user, loading, isStaff } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <LoadingState message="Verifying session..." />
      </div>
    );
  }

  if (!user) {
    return <Navigate to={redirectTo} state={{ from: location }} replace />;
  }

  if (!allowedRoles.includes(user.role)) {
    return <Navigate to={isStaff ? "/staff" : "/patient"} replace />;
  }

  return <>{children}</>;
}
