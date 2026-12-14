import {
  Bell,
  Bot,
  Calendar,
  CalendarPlus,
  ClipboardCheck,
  FileText,
  History,
  LayoutDashboard,
  Route,
  Stethoscope,
  Ticket,
  UserCog,
} from "lucide-react";
import { Outlet } from "react-router-dom";

import { PortalLayout, type NavItem } from "@/components/common/PortalLayout";

const PATIENT_NAV: NavItem[] = [
  { to: "/patient", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/patient/assistant", label: "AI Assistant", icon: Bot },
  { to: "/patient/doctors", label: "Doctor Directory", icon: Stethoscope },
  { to: "/patient/appointments/book", label: "Book Appointment", icon: CalendarPlus },
  { to: "/patient/appointments", label: "Appointment History", icon: Calendar, end: true },
  { to: "/patient/registration", label: "Registration Form", icon: ClipboardCheck },
  { to: "/patient/journey", label: "Journey Tracker", icon: Route },
  { to: "/patient/visits", label: "Visit & Queue Status", icon: Ticket },
  { to: "/patient/discharge", label: "Discharge Info", icon: FileText },
  { to: "/patient/follow-ups", label: "Follow-Up Schedule", icon: Bell },
  { to: "/patient/profile", label: "Profile & Settings", icon: UserCog },
];

export function PatientPortalLayout() {
  return (
    <PortalLayout
      portalTitle="Patient Portal"
      badgeLabel="Patient Care"
      navItems={PATIENT_NAV}
    >
      <Outlet />
    </PortalLayout>
  );
}

export { History };
