import { describe, expect, it } from "vitest";

import { formatHospitalDateTime, formatHospitalTime, parseInstant } from "@/lib/hospitalTime";

describe("hospital time", () => {
  it("shows a UTC instant in Asia/Kolkata regardless of browser timezone", () => {
    expect(formatHospitalTime("2026-12-21T08:30:00+00:00").toLowerCase()).toBe("2:00 pm");
    expect(formatHospitalDateTime("2026-12-21T03:30:00Z")).toContain("9:00 am IST");
  });

  it("reads an offset-less API value as UTC, not browser-local", () => {
    expect(parseInstant("2026-12-21T08:30:00")?.toISOString()).toBe("2026-12-21T08:30:00.000Z");
  });
});
