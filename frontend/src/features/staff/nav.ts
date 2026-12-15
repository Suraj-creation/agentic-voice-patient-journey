import {
  Activity,
  Banknote,
  Bell,
  BookOpen,
  Building2,
  Calendar,
  ClipboardCheck,
  Database,
  FileText,
  FlaskConical,
  Inbox,
  LayoutDashboard,
  Pill,
  ScrollText,
  ShieldCheck,
  Stethoscope,
  Ticket,
  UserCog,
  Users,
  HeartPulse,
} from "lucide-react";

import type { NavGroup } from "@/components/common/nav";

/**
 * Staff portal navigation. Role lists follow docs/PHASE_11_CONTRACT.md; only pages that
 * exist today are listed. "Patients" keeps the access staff already had (all four roles).
 */
export const STAFF_NAV: NavGroup[] = [
  {
    id: "operations",
    label: "Operations",
    icon: Stethoscope,
    items: [
      {
        to: "/staff",
        label: "Overview",
        icon: LayoutDashboard,
        end: true,
        // Pharmacy, lab and billing staff have no access to the operations data behind this page.
        roles: ["receptionist", "nurse", "doctor", "admin"],
      },
      {
        to: "/staff/queue",
        label: "Queue",
        icon: Ticket,
        roles: ["receptionist", "nurse", "doctor", "admin"],
      },
      {
        to: "/staff/appointments",
        label: "Appointments",
        icon: Calendar,
        roles: ["receptionist", "doctor", "admin"],
      },
      {
        to: "/staff/registrations",
        label: "Registrations",
        icon: ClipboardCheck,
        roles: ["receptionist", "admin"],
      },
      {
        to: "/staff/discharge",
        label: "Discharge",
        icon: FileText,
        roles: ["doctor", "nurse", "admin"],
      },
      {
        to: "/staff/follow-ups",
        label: "Follow-ups",
        icon: Bell,
        roles: ["doctor", "nurse", "admin"],
      },
      {
        to: "/staff/patients",
        label: "Patients",
        icon: Users,
        roles: ["receptionist", "nurse", "doctor", "admin"],
        subpage: "Patient record",
      },
    ],
  },
  {
    id: "inbox",
    label: "Care inbox",
    icon: Inbox,
    items: [{ to: "/staff/inbox", label: "Inbox", icon: Inbox }],
  },
  {
    id: "services",
    label: "Clinical services",
    icon: HeartPulse,
    items: [
      { to: "/staff/lab", label: "Lab", icon: FlaskConical, roles: ["lab_technician", "doctor", "admin"] },
      { to: "/staff/pharmacy", label: "Pharmacy", icon: Pill, roles: ["pharmacist", "doctor", "admin"] },
      { to: "/staff/billing", label: "Billing", icon: Banknote, roles: ["billing", "admin"] },
    ],
  },
  {
    id: "admin",
    label: "Administration",
    icon: ShieldCheck,
    items: [
      { to: "/staff/admin", label: "Dashboard", icon: LayoutDashboard, end: true, roles: ["admin"] },
      { to: "/staff/admin/directory", label: "Directory", icon: Building2, roles: ["admin"] },
      { to: "/staff/admin/users", label: "People", icon: UserCog, roles: ["admin"] },
      { to: "/staff/admin/knowledge", label: "Knowledge base", icon: BookOpen, roles: ["admin"] },
      { to: "/staff/admin/audit", label: "Audit log", icon: ScrollText, roles: ["admin"] },
      { to: "/staff/admin/traces", label: "Agent traces", icon: Activity, roles: ["admin"] },
      { to: "/staff/admin/system", label: "System & data", icon: Database, roles: ["admin"] },
    ],
  },
];
