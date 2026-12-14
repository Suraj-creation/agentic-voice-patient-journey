import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { RoleGuard } from "@/components/common/RoleGuard";
import { AuthProvider } from "@/context/AuthContext";
import { PatientAuthPage } from "@/features/auth/PatientAuthPage";
import { StaffLoginPage } from "@/features/auth/StaffLoginPage";
import { LandingPage } from "@/features/landing/LandingPage";
import { AppointmentHistoryPage } from "@/features/patient/AppointmentHistoryPage";
import { AssistantChatPage } from "@/features/patient/AssistantChatPage";
import { BookAppointmentPage } from "@/features/patient/BookAppointmentPage";
import { DischargeInfoPage } from "@/features/patient/DischargeInfoPage";
import { DoctorDirectoryPage } from "@/features/patient/DoctorDirectoryPage";
import { FollowUpSchedulePage } from "@/features/patient/FollowUpSchedulePage";
import { JourneyTrackerPage } from "@/features/patient/JourneyTrackerPage";
import { PatientDashboardPage } from "@/features/patient/PatientDashboardPage";
import { PatientPortalLayout } from "@/features/patient/PatientPortalLayout";
import { PatientProfilePage } from "@/features/patient/PatientProfilePage";
import { RegistrationFormPage } from "@/features/patient/RegistrationFormPage";
import { VisitQueueStatusPage } from "@/features/patient/VisitQueueStatusPage";
import { StaffAppointmentsPage } from "@/features/staff/StaffAppointmentsPage";
import { StaffDischargePage } from "@/features/staff/StaffDischargePage";
import { StaffFollowUpsPage } from "@/features/staff/StaffFollowUpsPage";
import { StaffOverviewPage } from "@/features/staff/StaffOverviewPage";
import { StaffPatientDetailsPage } from "@/features/staff/StaffPatientDetailsPage";
import { StaffPatientDirectoryPage } from "@/features/staff/StaffPatientDirectoryPage";
import { StaffPortalLayout } from "@/features/staff/StaffPortalLayout";
import { StaffQueuePage } from "@/features/staff/StaffQueuePage";
import { StaffRegistrationsPage } from "@/features/staff/StaffRegistrationsPage";
import { STAFF_ROLES } from "@/types/api";

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          {/* Public Landing & Auth Routes */}
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<PatientAuthPage />} />
          <Route path="/staff/login" element={<StaffLoginPage />} />

          {/* Patient Portal (Role: patient) */}
          <Route
            path="/patient"
            element={
              <RoleGuard allowedRoles={["patient"]} redirectTo="/login">
                <PatientPortalLayout />
              </RoleGuard>
            }
          >
            <Route index element={<PatientDashboardPage />} />
            <Route path="assistant" element={<AssistantChatPage />} />
            <Route path="doctors" element={<DoctorDirectoryPage />} />
            <Route path="appointments" element={<AppointmentHistoryPage />} />
            <Route path="appointments/book" element={<BookAppointmentPage />} />
            <Route path="registration" element={<RegistrationFormPage />} />
            <Route path="journey" element={<JourneyTrackerPage />} />
            <Route path="visits" element={<VisitQueueStatusPage />} />
            <Route path="discharge" element={<DischargeInfoPage />} />
            <Route path="follow-ups" element={<FollowUpSchedulePage />} />
            <Route path="profile" element={<PatientProfilePage />} />
          </Route>

          {/* Hospital Staff Dashboard (Roles: receptionist, nurse, doctor, admin) */}
          <Route
            path="/staff"
            element={
              <RoleGuard allowedRoles={STAFF_ROLES} redirectTo="/staff/login">
                <StaffPortalLayout />
              </RoleGuard>
            }
          >
            <Route index element={<StaffOverviewPage />} />
            <Route path="patients" element={<StaffPatientDirectoryPage />} />
            <Route path="patients/:patientId" element={<StaffPatientDetailsPage />} />
            <Route path="appointments" element={<StaffAppointmentsPage />} />
            <Route path="registrations" element={<StaffRegistrationsPage />} />
            <Route path="queue" element={<StaffQueuePage />} />
            <Route path="discharge" element={<StaffDischargePage />} />
            <Route path="follow-ups" element={<StaffFollowUpsPage />} />
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
