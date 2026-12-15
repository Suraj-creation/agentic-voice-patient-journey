import { Suspense } from "react";
import { Outlet } from "react-router-dom";

import { LoadingState } from "@/components/common/FeedbackStates";

import { PortalLayout } from "@/components/common/PortalLayout";
import { PATIENT_NAV } from "@/features/patient/nav";

export function PatientPortalLayout() {
  return (
    <PortalLayout
      portalTitle="Patient portal"
      portalSubtitle="Patient portal"
      navId="patient"
      groups={PATIENT_NAV}
      showNotifications
      profilePath="/patient/profile"
    >
      <Suspense fallback={<LoadingState message="Loading page" />}>
        <Outlet />
      </Suspense>
    </PortalLayout>
  );
}
