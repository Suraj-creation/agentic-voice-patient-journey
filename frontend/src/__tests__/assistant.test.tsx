import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { AssistantChatPage } from "@/features/patient/AssistantChatPage";
import type { AIChatTurnResponse, AIMessageRead } from "@/types/api";

vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      journeys: { ...actual.api.journeys, current: vi.fn() },
      assistant: {
        ...actual.api.assistant,
        voiceConsent: vi.fn(),
        updateVoiceConsent: vi.fn(),
        createOrResume: vi.fn(),
        messages: vi.fn(),
        sendMessage: vi.fn(),
        confirmProposal: vi.fn(),
        rejectProposal: vi.fn(),
        realtimeSession: vi.fn(),
      },
    },
  };
});

const CONV = {
  id: "c1",
  user_id: "u1",
  patient_id: "p1",
  journey_id: null,
  language: "en",
  status: "active" as const,
  created_at: "2026-12-14T08:00:00Z",
  updated_at: "2026-12-14T08:00:00Z",
};

function msg(over: Partial<AIMessageRead>): AIMessageRead {
  return {
    id: "m",
    conversation_id: "c1",
    sender: "assistant",
    content: "",
    detected_language: "en",
    intent: null,
    extracted_entities_json: {},
    tool_results_json: [],
    safety_flagged: false,
    created_at: "2026-12-14T08:05:00Z",
    action_proposal: null,
    citations: [],
    ...over,
  };
}

function turn(userText: string, reply: string): AIChatTurnResponse {
  return {
    conversation: CONV,
    user_message: msg({ id: `u-${userText}`, sender: "patient", content: userText }),
    assistant_message: msg({
      id: `a-${userText}`,
      content: reply,
      workflow_events: [
        { type: "intent_identified", label: "Understood: hospital question", status: "done" },
        { type: "tool_execution_completed", label: "Looked up department locations", status: "done" },
      ],
    }),
  };
}

// ---- WebRTC fakes -------------------------------------------------------
class FakeDataChannel {
  readyState = "open";
  sent: Array<Record<string, any>> = [];
  onmessage: ((e: { data: string }) => void) | null = null;
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  close() {
    this.readyState = "closed";
  }
}
class FakePeerConnection {
  static last: FakePeerConnection | null = null;
  dc = new FakeDataChannel();
  connectionState = "new";
  onconnectionstatechange: (() => void) | null = null;
  ontrack: ((e: unknown) => void) | null = null;
  closed = false;
  constructor() {
    FakePeerConnection.last = this;
  }
  addTrack() {}
  createDataChannel(name: string) {
    expect(name).toBe("oai-events");
    return this.dc;
  }
  async createOffer() {
    return { type: "offer", sdp: "offer-sdp" };
  }
  async setLocalDescription() {}
  async setRemoteDescription() {}
  close() {
    this.closed = true;
  }
}

const stopTrack = vi.fn();
const getUserMedia = vi.fn();

function renderPage() {
  return render(
    <Theme theme={neutralTheme} mode="light">
      <MemoryRouter>
        <AssistantChatPage />
      </MemoryRouter>
    </Theme>
  );
}

function emit(event: Record<string, unknown>) {
  act(() => {
    FakePeerConnection.last!.dc.onmessage?.({ data: JSON.stringify(event) });
  });
}

async function startVoice() {
  fireEvent.click(screen.getByRole("button", { name: "Talk" }));
  await waitFor(() => expect(FakePeerConnection.last?.dc).toBeTruthy());
  await waitFor(() => expect(fetch).toHaveBeenCalled());
  act(() => FakePeerConnection.last!.dc.onopen?.());
  await screen.findByRole("group", { name: "Voice conversation" });
}

describe("Care Assistant page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.journeys.current).mockRejectedValue(new Error("none"));
    vi.mocked(api.assistant.createOrResume).mockResolvedValue(CONV);
    vi.mocked(api.assistant.messages).mockResolvedValue([]);
    vi.mocked(api.assistant.voiceConsent).mockResolvedValue({
      notice_id: "n1",
      notice: "Your voice is processed so the hospital assistant can help you.",
      granted: false,
    });
    FakePeerConnection.last = null;
    getUserMedia.mockResolvedValue({
      getTracks: () => [{ stop: stopTrack }],
      getAudioTracks: () => [{ enabled: true }],
    });
    vi.stubGlobal("RTCPeerConnection", FakePeerConnection);
    vi.stubGlobal(
      "Audio",
      class {
        autoplay = false;
        srcObject: unknown = null;
        play() {
          return Promise.resolve();
        }
        pause() {}
      }
    );
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia },
      configurable: true,
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, text: async () => "answer-sdp" })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows one text box, one voice button and no developer controls", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Care Assistant" })).toBeInTheDocument();
    expect(screen.getByLabelText("Message")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Talk" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/language/i)).toBeNull();
    for (const gone of [/audio on/i, /pause chat/i, /live journey context/i, /azure|embedding|provider/i]) {
      expect(screen.queryByText(gone)).toBeNull();
    }
    expect(screen.getAllByRole("button", { name: /cardiologists|book an appointment|follow-up/i })).toHaveLength(3);
  });

  it("sends typed text with Enter and shows the reply without internal steps", async () => {
    let resolveTurn!: (t: AIChatTurnResponse) => void;
    vi.mocked(api.assistant.sendMessage).mockReturnValue(
      new Promise((r) => {
        resolveTurn = r;
      })
    );
    renderPage();
    const box = await screen.findByLabelText("Message");
    fireEvent.change(box, { target: { value: "Where is Cardiology?" } });
    fireEvent.keyDown(box, { key: "Enter" });

    expect(await screen.findByText("Working on it…")).toBeInTheDocument();
    expect(api.assistant.sendMessage).toHaveBeenCalledWith("c1", { content: "Where is Cardiology?", channel: "text" });

    await act(async () => resolveTurn(turn("Where is Cardiology?", "Cardiology is on Floor 2.")));
    expect(await screen.findByText("Cardiology is on Floor 2.")).toBeInTheDocument();
    expect(screen.queryByText("Working on it…")).toBeNull();
    expect(screen.queryByText("Looked up department locations")).toBeNull();
    expect(screen.queryByText("2 steps completed")).toBeNull();
  });

  it("does not send on Shift+Enter", async () => {
    renderPage();
    const box = await screen.findByLabelText("Message");
    fireEvent.change(box, { target: { value: "line one" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(api.assistant.sendMessage).not.toHaveBeenCalled();
  });

  it("shows the booking confirmation card while keeping workflow history out of chat", async () => {
    vi.mocked(api.assistant.messages).mockResolvedValue([
      msg({ id: "p1", sender: "patient", content: "Book a cardiologist" }),
      msg({
        id: "a1",
        content: "I found a slot. Please confirm below.",
        workflow_events: [
          { type: "intent_identified", label: "Understood: book an appointment", status: "done" },
          { type: "confirmation_required", label: "Waiting for your confirmation", status: "waiting" },
        ],
        action_proposal: {
          id: "prop1",
          conversation_id: "c1",
          message_id: "a1",
          journey_id: null,
          action_type: "BOOK_APPOINTMENT",
          summary: "Book appointment with Dr. Asha Rao at 2026-12-16T10:30:00",
          payload_json: { scheduled_at: "2026-12-16T10:30:00" },
          status: "pending",
          execution_result_json: {},
          expires_at: "2026-12-14T08:20:00Z",
          created_at: "2026-12-14T08:05:00Z",
        },
      }),
    ]);
    vi.mocked(api.assistant.confirmProposal).mockResolvedValue({
      id: "prop1",
      conversation_id: "c1",
      message_id: "a1",
      journey_id: null,
      action_type: "BOOK_APPOINTMENT",
      summary: "Book appointment with Dr. Asha Rao at 2026-12-16T10:30:00",
      payload_json: { scheduled_at: "2026-12-16T10:30:00" },
      status: "executed",
      execution_result_json: {},
      expires_at: "2026-12-14T08:20:00Z",
      created_at: "2026-12-14T08:05:00Z",
    });
    renderPage();

    expect(await screen.findByText("Confirm your appointment")).toBeInTheDocument();
    expect(screen.queryByText("Understood: book an appointment")).toBeNull();
    expect(screen.queryByText("Waiting for your confirmation")).toBeNull();
    expect(screen.getByText("Dr. Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("Doctor")).toBeInTheDocument();
    expect(screen.getByText("Date")).toBeInTheDocument();
    expect(screen.getByText("Time")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Confirm booking" }));
    await waitFor(() => expect(api.assistant.confirmProposal).toHaveBeenCalledWith("prop1"));
    expect(await screen.findByText("Confirmed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm booking" })).toBeNull();
  });

  it("drops the stale Confirm button when a chat 'yes' resolves the pending proposal", async () => {
    const proposal = {
      id: "prop9",
      conversation_id: "c1",
      message_id: "a9",
      journey_id: null,
      action_type: "BOOK_APPOINTMENT" as const,
      summary: "Book appointment with Dr. Asha Rao",
      payload_json: { scheduled_at: "2026-12-21T09:30:00Z", doctor_name: "Dr. Asha Rao" },
      status: "pending" as const,
      execution_result_json: {},
      expires_at: "2026-12-21T08:20:00Z",
      created_at: "2026-12-14T08:05:00Z",
    };
    const pendingMsg = msg({ id: "a9", content: "Shall I book this?", action_proposal: proposal });
    const yes = turn("Yes, book it", "Your appointment is booked.");
    vi.mocked(api.assistant.messages)
      .mockResolvedValueOnce([pendingMsg])
      .mockResolvedValueOnce([
        { ...pendingMsg, action_proposal: { ...proposal, status: "executed" } },
        yes.user_message,
        yes.assistant_message,
      ]);
    vi.mocked(api.assistant.sendMessage).mockResolvedValue(yes);
    renderPage();

    expect(await screen.findByRole("button", { name: "Confirm booking" })).toBeInTheDocument();
    const box = screen.getByLabelText("Message");
    fireEvent.change(box, { target: { value: "Yes, book it" } });
    fireEvent.keyDown(box, { key: "Enter" });

    expect(await screen.findByText("Your appointment is booked.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Confirm booking" })).toBeNull()
    );
  });

  it("asks for consent on the first voice press and only then opens the microphone", async () => {
    vi.mocked(api.assistant.updateVoiceConsent).mockResolvedValue({
      notice_id: "n1",
      notice: "Your voice is processed so the hospital assistant can help you.",
      granted: true,
    });
    vi.mocked(api.assistant.realtimeSession).mockResolvedValue({
      client_secret: "secret",
      expires_at: "2026-12-14T09:00:00Z",
      webrtc_url: "https://voice.example/rtc",
      model: "realtime",
    });
    renderPage();
    await screen.findByLabelText("Message");

    fireEvent.click(screen.getByRole("button", { name: "Talk" }));
    expect(
      await screen.findByText("Your voice is processed so the hospital assistant can help you.")
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not now" })).toBeInTheDocument();
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(api.assistant.realtimeSession).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Allow voice" }));
    await waitFor(() => expect(api.assistant.updateVoiceConsent).toHaveBeenCalledWith("n1", true));
    await waitFor(() => expect(getUserMedia).toHaveBeenCalled());
    await waitFor(() => expect(api.assistant.realtimeSession).toHaveBeenCalledWith("c1"));
    await waitFor(() =>
      expect(fetch).toHaveBeenCalledWith(
        "https://voice.example/rtc",
        expect.objectContaining({
          method: "POST",
          body: "offer-sdp",
          headers: expect.objectContaining({
            Authorization: "Bearer secret",
            "Content-Type": "application/sdp",
          }),
        })
      )
    );
  });

  it("does not request the microphone when the patient declines voice", async () => {
    renderPage();
    await screen.findByLabelText("Message");
    fireEvent.click(screen.getByRole("button", { name: "Talk" }));
    fireEvent.click(await screen.findByRole("button", { name: "Not now" }));
    expect(api.assistant.updateVoiceConsent).not.toHaveBeenCalled();
    expect(getUserMedia).not.toHaveBeenCalled();
  });

  describe("with a live voice session", () => {
    beforeEach(() => {
      vi.mocked(api.assistant.voiceConsent).mockResolvedValue({
        notice_id: "n1",
        notice: "notice",
        granted: true,
      });
      vi.mocked(api.assistant.realtimeSession).mockResolvedValue({
        client_secret: "secret",
        expires_at: "2026-12-14T09:00:00Z",
        webrtc_url: "https://voice.example/rtc",
        model: "realtime",
      });
    });

    it("keeps a spoken document request together and downloads each returned PDF", async () => {
      const spoken = "Show my lab report and prescription. Include my invoice and appointment slip.";
      const response = turn(spoken, "Your documents are available in chat. Room A-204.");
      response.assistant_message.tool_results_json = [
        { tool: "get_released_lab_results", success: true, result: {
          orders: [{ order_id: "lab1", test_name: "CBC", results: [] }],
        } },
        { tool: "get_my_prescriptions", success: true, result: {
          prescriptions: [{ prescription_id: "rx1", items: [], status: "issued" }],
        } },
        { tool: "get_my_invoices", success: true, result: {
          invoices: [{ invoice_id: "inv1", total: 120, patient_due: 120, status: "unpaid" }],
        } },
        { tool: "get_patient_appointments", success: true, result: {
          appointments: [{ appointment_id: "a1", status: "confirmed", location: "Room A-204" }],
        } },
      ];
      vi.mocked(api.assistant.sendMessage).mockResolvedValue(response);
      renderPage();
      await screen.findByLabelText("Message");
      await startVoice();
      emit({ type: "conversation.item.input_audio_transcription.completed", transcript: spoken });
      emit({
        type: "response.function_call_arguments.done", name: "patient_agent_turn",
        call_id: "docs", arguments: JSON.stringify({ utterance: "Show a lab report" }),
      });
      expect(await screen.findByText("CBC")).toBeInTheDocument();
      expect(api.assistant.sendMessage).toHaveBeenCalledTimes(1);
      expect(api.assistant.sendMessage).toHaveBeenCalledWith("c1", { content: spoken, channel: "voice" });
      expect(screen.getByRole("link", { name: "Map room A-204" })).toHaveAttribute(
        "href", "/hospital-map?room=A-204",
      );
      const output = FakePeerConnection.last!.dc.sent.find((item) => item.item?.call_id === "docs");
      expect(JSON.parse(output!.item.output).reply).toBe(response.assistant_message.content);
      const filenames: string[] = [];
      const save = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
        filenames.push(this.download);
      });
      const create = vi.fn(() => "blob:test");
      vi.stubGlobal("URL", class extends URL {
        static createObjectURL = create;
        static revokeObjectURL = vi.fn();
      });
      try {
        vi.mocked(fetch).mockImplementation(async (path) => new Response("%PDF-1.7", {
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="' + String(path).split("/").pop() + '"',
          },
        }));
        const buttons = screen.getAllByRole("button", { name: /Download (PDF|slip)/i });
        expect(buttons).toHaveLength(4);
        for (const button of buttons) fireEvent.click(button);
        await waitFor(() => expect(filenames.sort()).toEqual(["a1.pdf", "inv1.pdf", "lab1.pdf", "rx1.pdf"]));
        expect(create).toHaveBeenCalledTimes(4);
        for (const path of ["lab/lab1", "prescription/rx1", "invoice/inv1", "appointment/a1"]) {
          expect(fetch).toHaveBeenCalledWith("/api/v1/documents/" + path + ".pdf", expect.anything());
        }
      } finally {
        save.mockRestore();
      }
    });

    it("does not call the hospital agent for an unclear utterance and prefills the composer", async () => {
      renderPage();
      await screen.findByLabelText("Message");
      await startVoice();

      emit({ type: "conversation.item.input_audio_transcription.completed", transcript: "mmm book" });
      emit({
        type: "response.function_call_arguments.done",
        name: "patient_agent_turn",
        call_id: "call-1",
        arguments: JSON.stringify({ utterance: "   " }),
      });

      expect(
        await screen.findByText("I couldn't catch that clearly. Please say it again, or type it below.")
      ).toBeInTheDocument();
      expect(api.assistant.sendMessage).not.toHaveBeenCalled();
      expect(screen.getByLabelText("Message")).toHaveValue("mmm book");
      const sent = FakePeerConnection.last!.dc.sent;
      const output = sent.find((m) => m.item?.type === "function_call_output");
      expect(output?.item.call_id).toBe("call-1");
      expect(JSON.parse(output!.item.output).reply).toMatch(/didn't catch that/i);
    });

    it("ignores a tool call that has no transcript (noise cannot confirm a booking)", async () => {
      renderPage();
      await screen.findByLabelText("Message");
      await startVoice();

      emit({ type: "input_audio_buffer.speech_started" });
      emit({
        type: "response.function_call_arguments.done",
        name: "patient_agent_turn",
        call_id: "call-noise",
        arguments: JSON.stringify({ utterance: "Yes, book it." }),
      });

      await waitFor(
        () => {
          const sent = FakePeerConnection.last!.dc.sent;
          expect(sent.some((m) => m.item?.call_id === "call-noise")).toBe(true);
        },
        { timeout: 4000 }
      );
      expect(api.assistant.sendMessage).not.toHaveBeenCalled();
    });

    it("joins a thought split by a pause even when the first tool call was complete", async () => {
      vi.mocked(api.assistant.sendMessage).mockResolvedValue(turn("x", "For knee pain, Orthopedics can help."));
      renderPage();
      await screen.findByLabelText("Message");
      await startVoice();

      emit({ type: "input_audio_buffer.speech_started" });
      emit({ type: "input_audio_buffer.speech_stopped" });
      emit({ type: "conversation.item.input_audio_transcription.completed", transcript: "I have, uh." });
      emit({
        type: "response.function_call_arguments.done",
        name: "patient_agent_turn",
        call_id: "call-cut",
        arguments: JSON.stringify({ utterance: "I have, uh." }),
      });
      expect(api.assistant.sendMessage).not.toHaveBeenCalled();
      emit({ type: "input_audio_buffer.speech_started" });
      emit({ type: "input_audio_buffer.speech_stopped" });
      emit({ type: "conversation.item.input_audio_transcription.completed", transcript: "Um, knee pain." });
      emit({
        type: "response.function_call_arguments.done",
        name: "patient_agent_turn",
        call_id: "call-full",
        arguments: JSON.stringify({ utterance: "I have knee pain." }),
      });

      await waitFor(() =>
        expect(api.assistant.sendMessage).toHaveBeenCalledWith("c1", { content: "I have, uh. Um, knee pain.", channel: "voice" }),
        { timeout: 4000 },
      );
      expect(api.assistant.sendMessage).toHaveBeenCalledTimes(1);
    });

    it("sends a clear utterance through the same endpoint as typing and reads the reply back", async () => {
      vi.mocked(api.assistant.sendMessage).mockResolvedValue(
        turn("Where is Cardiology?", "Cardiology is on Floor 2.")
      );
      renderPage();
      await screen.findByLabelText("Message");
      await startVoice();

      emit({ type: "input_audio_buffer.speech_started" });
      emit({ type: "input_audio_buffer.speech_stopped" });
      emit({
        type: "conversation.item.input_audio_transcription.completed",
        transcript: "Where is Cardiology?",
      });
      expect(await screen.findByText("Where is Cardiology?")).toBeInTheDocument();
      emit({
        type: "response.function_call_arguments.done",
        name: "patient_agent_turn",
        call_id: "call-2",
        arguments: JSON.stringify({ utterance: "Where is Cardiology?" }),
      });

      await waitFor(() =>
        expect(api.assistant.sendMessage).toHaveBeenCalledWith("c1", { content: "Where is Cardiology?", channel: "voice" }),
        { timeout: 4000 },
      );
      expect(await screen.findByText("Cardiology is on Floor 2.")).toBeInTheDocument();
      expect(screen.queryByText("Looked up department locations")).toBeNull();

      await waitFor(() => {
        const sent = FakePeerConnection.last!.dc.sent;
        const output = sent.find((m) => m.item?.type === "function_call_output");
        expect(JSON.parse(output!.item.output)).toEqual({ reply: "Cardiology is on Floor 2." });
        const create = sent.find((m) => m.type === "response.create");
        expect(create?.response.tool_choice).toBe("none");
      });
    });

    it("stops the microphone and closes the connection when the call ends or the page unmounts", async () => {
      const { unmount } = renderPage();
      await screen.findByLabelText("Message");
      await startVoice();
      fireEvent.click(screen.getByRole("button", { name: "End" }));
      expect(stopTrack).toHaveBeenCalled();
      expect(FakePeerConnection.last!.closed).toBe(true);

      FakePeerConnection.last = null;
      stopTrack.mockClear();
      await startVoice();
      unmount();
      expect(stopTrack).toHaveBeenCalled();
      expect(FakePeerConnection.last!.closed).toBe(true);
    });
  });


  it("lets the patient turn voice off again", async () => {
    vi.mocked(api.assistant.voiceConsent).mockResolvedValue({ notice_id: "n1", notice: "n", granted: true });
    vi.mocked(api.assistant.updateVoiceConsent).mockResolvedValue({ notice_id: "n1", notice: "n", granted: false });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Turn off voice" }));
    await waitFor(() => expect(api.assistant.updateVoiceConsent).toHaveBeenCalledWith("n1", false));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Turn off voice" })).toBeNull());
  });

  it("renders the offered slots as buttons with the agent's hospital-time label", async () => {
    vi.mocked(api.assistant.messages).mockResolvedValue([
      msg({
        id: "a-slots",
        content: "Dr. Sharma has these open times: 2:00 PM, 2:30 PM.",
        // raw tool results are morning slots; only what the agent offered may be shown
        tool_results_json: [
          {
            tool: "check_available_slots",
            result: { slots: [{ doctor_name: "Dr. Sharma", scheduled_at: "2026-12-21T03:30:00Z" }] },
          },
        ],
        offered_slots: [
          { doctor_id: "d1", doctor_name: "Dr. Sharma", scheduled_at: "2026-12-21T08:30:00Z", label: "2:00 PM" },
          { doctor_id: "d1", doctor_name: "Dr. Sharma", scheduled_at: "2026-12-21T09:00:00Z", label: "2:30 PM" },
        ],
      }),
    ]);
    vi.mocked(api.assistant.sendMessage).mockResolvedValue(turn("Book", "Please confirm."));
    renderPage();
    expect(await screen.findByRole("button", { name: "2:00 PM" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /9:00|3:30/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "2:30 PM" }));
    await waitFor(() =>
      expect(api.assistant.sendMessage).toHaveBeenCalledWith("c1", {
        content: "Book the 2:30 PM slot",
        channel: "text",
      })
    );
  });

  it("shows a clear message when the microphone is blocked and keeps typing available", async () => {
    vi.mocked(api.assistant.voiceConsent).mockResolvedValue({ notice_id: "n1", notice: "n", granted: true });
    getUserMedia.mockRejectedValue(new Error("denied"));
    renderPage();
    await screen.findByLabelText("Message");
    fireEvent.click(screen.getByRole("button", { name: "Talk" }));
    expect(await screen.findByText(/Microphone access was blocked/i)).toBeInTheDocument();
    expect(api.assistant.realtimeSession).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Message")).toBeEnabled();
  });
});
