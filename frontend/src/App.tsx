import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";

import { RoleGuard } from "@/components/common/RoleGuard";
import { LoadingState } from "@/components/common/FeedbackStates";
import { AuthProvider } from "@/context/AuthContext";
import { STAFF_ROLES } from "@/types/api";

// Route-level code splitting: each page (and each portal shell) is its own chunk.
const PatientAuthPage = lazy(() => import("@/features/auth/PatientAuthPage").then((m) => ({ default: m.PatientAuthPage })));
const StaffLoginPage = lazy(() => import("@/features/auth/StaffLoginPage").then((m) => ({ default: m.StaffLoginPage })));
const LandingPage = lazy(() => import("@/features/landing/LandingPage").then((m) => ({ default: m.LandingPage })));
const HospitalMapPage = lazy(() => import("@/features/navigation/HospitalMapPage").then((m) => ({ default: m.HospitalMapPage })));
const AppointmentHistoryPage = lazy(() => import("@/features/patient/AppointmentHistoryPage").then((m) => ({ default: m.AppointmentHistoryPage })));
const AssistantChatPage = lazy(() => import("@/features/patient/AssistantChatPage").then((m) => ({ default: m.AssistantChatPage })));
const BookAppointmentPage = lazy(() => import("@/features/patient/BookAppointmentPage").then((m) => ({ default: m.BookAppointmentPage })));
const DischargeInfoPage = lazy(() => import("@/features/patient/DischargeInfoPage").then((m) => ({ default: m.DischargeInfoPage })));
const DoctorDirectoryPage = lazy(() => import("@/features/patient/DoctorDirectoryPage").then((m) => ({ default: m.DoctorDirectoryPage })));
const FollowUpSchedulePage = lazy(() => import("@/features/patient/FollowUpSchedulePage").then((m) => ({ default: m.FollowUpSchedulePage })));
const JourneyTrackerPage = lazy(() => import("@/features/patient/JourneyTrackerPage").then((m) => ({ default: m.JourneyTrackerPage })));
const PatientDashboardPage = lazy(() => import("@/features/patient/PatientDashboardPage").then((m) => ({ default: m.PatientDashboardPage })));
const PatientPortalLayout = lazy(() => import("@/features/patient/PatientPortalLayout").then((m) => ({ default: m.PatientPortalLayout })));
const PatientProfilePage = lazy(() => import("@/features/patient/PatientProfilePage").then((m) => ({ default: m.PatientProfilePage })));
const RegistrationFormPage = lazy(() => import("@/features/patient/RegistrationFormPage").then((m) => ({ default: m.RegistrationFormPage })));
const VisitQueueStatusPage = lazy(() => import("@/features/patient/VisitQueueStatusPage").then((m) => ({ default: m.VisitQueueStatusPage })));
const StaffAppointmentsPage = lazy(() => import("@/features/staff/StaffAppointmentsPage").then((m) => ({ default: m.StaffAppointmentsPage })));
const StaffDischargePage = lazy(() => import("@/features/staff/StaffDischargePage").then((m) => ({ default: m.StaffDischargePage })));
const StaffFollowUpsPage = lazy(() => import("@/features/staff/StaffFollowUpsPage").then((m) => ({ default: m.StaffFollowUpsPage })));
const StaffOverviewPage = lazy(() => import("@/features/staff/StaffOverviewPage").then((m) => ({ default: m.StaffOverviewPage })));
const StaffPatientDetailsPage = lazy(() => import("@/features/staff/StaffPatientDetailsPage").then((m) => ({ default: m.StaffPatientDetailsPage })));
const StaffPatientDirectoryPage = lazy(() => import("@/features/staff/StaffPatientDirectoryPage").then((m) => ({ default: m.StaffPatientDirectoryPage })));
const StaffPortalLayout = lazy(() => import("@/features/staff/StaffPortalLayout").then((m) => ({ default: m.StaffPortalLayout })));
const StaffQueuePage = lazy(() => import("@/features/staff/StaffQueuePage").then((m) => ({ default: m.StaffQueuePage })));
const StaffRegistrationsPage = lazy(() => import("@/features/staff/StaffRegistrationsPage").then((m) => ({ default: m.StaffRegistrationsPage })));
const MessagesPage = lazy(() => import("@/features/patient/MessagesPage").then((m) => ({ default: m.MessagesPage })));
const ResultsPage = lazy(() => import("@/features/patient/ResultsPage").then((m) => ({ default: m.ResultsPage })));
const PrescriptionsPage = lazy(() => import("@/features/patient/PrescriptionsPage").then((m) => ({ default: m.PrescriptionsPage })));
const PatientBillingPage = lazy(() => import("@/features/patient/PatientBillingPage").then((m) => ({ default: m.PatientBillingPage })));
const StaffInboxPage = lazy(() => import("@/features/staff/StaffInboxPage").then((m) => ({ default: m.StaffInboxPage })));
const StaffLabPage = lazy(() => import("@/features/staff/StaffLabPage").then((m) => ({ default: m.StaffLabPage })));
const StaffPharmacyPage = lazy(() => import("@/features/staff/StaffPharmacyPage").then((m) => ({ default: m.StaffPharmacyPage })));
const StaffBillingPage = lazy(() => import("@/features/staff/StaffBillingPage").then((m) => ({ default: m.StaffBillingPage })));
const AdminDashboardPage = lazy(() => import("@/features/staff/admin/AdminDashboardPage").then((m) => ({ default: m.AdminDashboardPage })));
const AdminDirectoryPage = lazy(() => import("@/features/staff/admin/AdminDirectoryPage").then((m) => ({ default: m.AdminDirectoryPage })));
const AdminUsersPage = lazy(() => import("@/features/staff/admin/AdminUsersPage").then((m) => ({ default: m.AdminUsersPage })));
const AdminKnowledgePage = lazy(() => import("@/features/staff/admin/AdminKnowledgePage").then((m) => ({ default: m.AdminKnowledgePage })));
const AdminTracesPage = lazy(() => import("@/features/staff/admin/AdminTracesPage").then((m) => ({ default: m.AdminTracesPage })));
const AdminAuditPage = lazy(() => import("@/features/staff/admin/AdminAuditPage").then((m) => ({ default: m.AdminAuditPage })));
const AdminSystemPage = lazy(() => import("@/features/staff/admin/AdminSystemPage").then((m) => ({ default: m.AdminSystemPage })));

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Suspense
          fallback={
            <div className="mx-auto max-w-5xl p-6">
              <LoadingState message="Loading page" />
            </div>
          }
        >
        <Routes>
          {/* Public Landing & Auth Routes */}
          <Route path="/" element={<LandingPage />} />
          <Route path="/hospital-map" element={<HospitalMapPage />} />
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
            <Route path="messages" element={<MessagesPage />} />
            <Route path="results" element={<ResultsPage />} />
            <Route path="prescriptions" element={<PrescriptionsPage />} />
            <Route path="billing" element={<PatientBillingPage />} />
            <Route path="profile" element={<PatientProfilePage />} />
          </Route>

          {/* Hospital Staff Dashboard (all staff roles; per-page access follows the nav roles) */}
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
            <Route path="inbox" element={<StaffInboxPage />} />
            <Route path="lab" element={<StaffLabPage />} />
            <Route path="pharmacy" element={<StaffPharmacyPage />} />
            <Route path="billing" element={<StaffBillingPage />} />
            <Route
              path="admin"
              element={
                <RoleGuard allowedRoles={["admin"]} redirectTo="/staff/login">
                  <Outlet />
                </RoleGuard>
              }
            >
              <Route index element={<AdminDashboardPage />} />
              <Route path="directory" element={<AdminDirectoryPage />} />
              <Route path="users" element={<AdminUsersPage />} />
              <Route path="knowledge" element={<AdminKnowledgePage />} />
              <Route path="audit" element={<AdminAuditPage />} />
              <Route path="traces" element={<AdminTracesPage />} />
              <Route path="system" element={<AdminSystemPage />} />
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </BrowserRouter>
    </AuthProvider>
  );
}
