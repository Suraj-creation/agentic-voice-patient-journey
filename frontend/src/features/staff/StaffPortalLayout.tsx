import { Suspense } from "react";
import { Outlet } from "react-router-dom";

import { LoadingState } from "@/components/common/FeedbackStates";

import { PortalLayout } from "@/components/common/PortalLayout";
import { STAFF_NAV } from "@/features/staff/nav";

export function StaffPortalLayout() {
  return (
    <PortalLayout portalTitle="Staff console" portalSubtitle="Staff console" navId="staff" groups={STAFF_NAV}>
      <Suspense fallback={<LoadingState message="Loading page" />}>
        <Outlet />
      </Suspense>
    </PortalLayout>
  );
}
