import {
  Bell,
  Calendar,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  Ticket,
  Users,
} from "lucide-react";
import { Outlet } from "react-router-dom";

import { PortalLayout, type NavItem } from "@/components/common/PortalLayout";

const STAFF_NAV: NavItem[] = [
  { to: "/staff", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/staff/patients", label: "Patient Directory", icon: Users },
  { to: "/staff/appointments", label: "Appointments", icon: Calendar },
  { to: "/staff/registrations", label: "Registration Verification", icon: ClipboardCheck },
  { to: "/staff/queue", label: "Queue Management", icon: Ticket },
  { to: "/staff/discharge", label: "Discharge Management", icon: FileText },
  { to: "/staff/follow-ups", label: "Follow-Up & Reminders", icon: Bell },
];

export function StaffPortalLayout() {
  return (
    <PortalLayout
      portalTitle="Hospital Staff Console"
      badgeLabel="Operations"
      navItems={STAFF_NAV}
    >
      <Outlet />
    </PortalLayout>
  );
}
