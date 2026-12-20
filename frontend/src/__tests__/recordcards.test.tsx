import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { RecordCards } from "@/features/patient/assistant/RecordCards";
import type { AIMessageRead } from "@/types/api";

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return { ...actual, api: { ...actual.api, documents: { download: vi.fn() } } };
});

const message = {
  id: "a1",
  sender: "assistant",
  content: "Here are your results.",
  tool_results_json: [
    {
      tool: "get_released_lab_results",
      success: true,
      result: {
        count: 2,
        orders: [
          {
            order_id: "ord-1",
            test_name: "Lipid Profile",
            ordering_doctor_name: "Dr. Sharma",
            released_at: "2026-12-13T08:00:00Z",
            results: [
              { analyte: "LDL", value: "138", unit: "mg/dL", reference_range: "< 100", flag: "high" },
            ],
          },
          { order_id: "ord-2", test_name: "CBC", results: [] },
        ],
      },
    },
  ],
} as unknown as AIMessageRead;

function renderCards() {
  return render(
    <Theme theme={neutralTheme} mode="light">
      <RecordCards message={message} />
    </Theme>
  );
}

describe("RecordCards", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("shows the lab table and downloads the PDF", async () => {
    vi.mocked(api.documents.download).mockResolvedValue(undefined);
    renderCards();
    expect(screen.getByText("Lipid Profile")).toBeInTheDocument();
    expect(screen.getByText("LDL")).toBeInTheDocument();
    expect(screen.getByText(/138 mg\/dL/)).toBeInTheDocument();
    expect(screen.getByText("CBC")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /download pdf/i })[0]);
    await waitFor(() => expect(api.documents.download).toHaveBeenCalledWith("lab", "ord-1"));
  });

  it("shows an inline error when the download fails", async () => {
    vi.mocked(api.documents.download).mockRejectedValue(new Error("Could not download"));
    renderCards();
    fireEvent.click(screen.getAllByRole("button", { name: /download pdf/i })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not download");
  });

  it("exposes every document from one turn, including older reports", async () => {
    vi.mocked(api.documents.download).mockResolvedValue(undefined);
    const entries = [
      {
        tool: "get_released_lab_results",
        success: true,
        result: { orders: Array.from({ length: 5 }, (_, i) => ({
          order_id: "lab-" + i, test_name: "Report " + i, results: [],
        })) },
      },
      { tool: "get_my_prescriptions", success: true, result: { prescriptions: [
        { prescription_id: "rx", items: [{ drug: "Demo medicine" }], status: "ready" },
      ] } },
      { tool: "get_my_invoices", success: true, result: { invoices: [
        { invoice_id: "bill", total: 500, patient_due: 200, insurance_covered: 300, status: "unpaid" },
      ] } },
      { tool: "get_patient_appointments", success: true, result: { appointments: [
        { appointment_id: "visit", doctor_name: "Dr. Test", location: "Room A-204", status: "confirmed" },
      ] } },
    ];
    render(
      <Theme theme={neutralTheme} mode="light">
        <RecordCards message={{ ...message, tool_results_json: entries }} />
      </Theme>
    );
    expect(screen.getByText("Room A-204")).toBeInTheDocument();
    expect(screen.queryByText("Report 4")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all 5 reports" }));
    expect(screen.getByText("Report 4")).toBeInTheDocument();
    for (const button of screen.getAllByRole("button", { name: /Download (PDF|slip)/i })) {
      fireEvent.click(button);
    }
    await waitFor(() => expect(api.documents.download).toHaveBeenCalledTimes(8));
    expect(api.documents.download).toHaveBeenCalledWith("appointment", "visit");
    expect(api.documents.download).toHaveBeenCalledWith("prescription", "rx");
    expect(api.documents.download).toHaveBeenCalledWith("invoice", "bill");
    expect(api.documents.download).toHaveBeenCalledWith("lab", "lab-4");
  });
});

describe("RecordCards appointments", () => {
  it("offers a slip download for a just-booked appointment", () => {
    vi.mocked(api.documents.download).mockResolvedValue(undefined);
    const msg = {
      id: "m2",
      sender: "assistant",
      content: "Booked.",
      tool_results_json: [
        {
          tool: "confirm_appointment_booking",
          success: true,
          result: {
            appointment: {
              appointment_id: "ap-1",
              doctor_name: "Dr. Ananya Rao",
              scheduled_at: "2026-12-17T03:30:00+00:00",
              status: "confirmed",
            },
          },
        },
      ],
    } as unknown as AIMessageRead;
    render(
      <Theme theme={neutralTheme} mode="light">
        <RecordCards message={msg} />
      </Theme>,
    );
    expect(screen.getByText("Dr. Ananya Rao")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /download slip/i }));
    expect(api.documents.download).toHaveBeenCalledWith("appointment", "ap-1");
  });
});
