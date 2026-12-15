import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { AdminTracesPage } from "@/features/staff/admin/AdminTracesPage";

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return { ...actual, api: { ...actual.api, admin: { ...actual.api.admin, traces: vi.fn(), tracesSummary: vi.fn() } } };
});

afterEach(cleanup);

describe("AdminTracesPage", () => {
  it("renders summary tiles and trace rows with failed tools", async () => {
    vi.mocked(api.admin.tracesSummary).mockResolvedValue({
      window_hours: 24, turns: 7, voice_share: 0.25, avg_latency_ms: 120, p95_latency_ms: 480,
      tool_failure_rate: 0.1, by_intent: {}, by_outcome: {},
    });
    vi.mocked(api.admin.traces).mockResolvedValue([
      {
        id: "t1", created_at: "2026-12-14T09:00:00Z", patient_id: "p1", patient_name: "Asha Rao", patient_code: "PT-1",
        conversation_id: "c1", channel: "voice", language: "hi", intent: "book_appointment", flow_type: "booking", flow_step: "slot",
        tools: [{ tool: "search_doctors", success: true, error_code: null }, { tool: "book_appointment", success: false, error_code: "conflict" }],
        tool_count: 2, failed_tool_count: 1, latency_ms: 350, outcome: "error", safety_flagged: false,
      },
    ]);
    render(<AdminTracesPage />);
    await waitFor(() => expect(screen.getByText("Asha Rao")).toBeTruthy());
    expect(screen.getByText("25%")).toBeTruthy();
    expect(screen.getByText("480 ms")).toBeTruthy();
    expect(screen.getByText("search_doctors")).toBeTruthy();
    expect(screen.getByText("book_appointment", { selector: "div[title]" }).className).toContain("danger");
  });
});
