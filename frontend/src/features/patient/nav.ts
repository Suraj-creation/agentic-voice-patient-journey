import {
  Bot,
  Banknote,
  FlaskConical,
  MessageSquare,
  Pill,
  Calendar,
  ClipboardCheck,
  FileText,
  HeartPulse,
  LayoutDashboard,
  MapPin,
  Route,
  Stethoscope,
  Ticket,
  UserCog,
  UserRound,
  Bell,
  Search,
  Sparkles,
} from "lucide-react";

import type { NavGroup } from "@/components/common/nav";

/** Patient portal navigation, grouped (docs/PHASE_11_CONTRACT.md). */
export const PATIENT_NAV: NavGroup[] = [
  {
    id: "assistant",
    label: "Assistant",
    icon: Sparkles,
    items: [{ to: "/patient/assistant", label: "Care Assistant", icon: Bot, fullBleed: true }],
  },
  {
    id: "care",
    label: "My care",
    icon: HeartPulse,
    items: [
      { to: "/patient", label: "Overview", icon: LayoutDashboard, end: true },
      {
        to: "/patient/appointments",
        label: "Appointments",
        icon: Calendar,
        subpage: "Book an appointment",
      },
      { to: "/patient/messages", label: "Messages", icon: MessageSquare },
      { to: "/patient/results", label: "Test results", icon: FlaskConical },
      { to: "/patient/prescriptions", label: "Prescriptions", icon: Pill },
      { to: "/patient/billing", label: "Bills & payments", icon: Banknote },
    ],
  },
  {
    id: "journey",
    label: "My journey",
    icon: Route,
    items: [
      { to: "/patient/journey", label: "Journey", icon: Route },
      { to: "/patient/registration", label: "Registration", icon: ClipboardCheck },
      { to: "/patient/visits", label: "Visit & queue", icon: Ticket },
      { to: "/patient/discharge", label: "Discharge", icon: FileText },
      { to: "/patient/follow-ups", label: "Follow-ups", icon: Bell },
    ],
  },
  {
    id: "find",
    label: "Find care",
    icon: Search,
    items: [
      { to: "/patient/doctors", label: "Doctors & departments", icon: Stethoscope },
      { to: "/hospital-map", label: "Hospital map", icon: MapPin },
    ],
  },
  {
    id: "account",
    label: "Account",
    icon: UserRound,
    items: [{ to: "/patient/profile", label: "Profile & settings", icon: UserCog }],
  },
];
