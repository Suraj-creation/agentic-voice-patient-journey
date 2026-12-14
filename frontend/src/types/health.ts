export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  database: "connected" | "disconnected";
  dialect?: string;
  detail?: string;
}
