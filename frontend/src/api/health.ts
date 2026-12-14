import type { HealthResponse } from "@/types/health";

const API_BASE = "/api/v1";

export async function fetchHealthStatus(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE}/health`);
  const data = (await response.json()) as HealthResponse;
  return data;
}
