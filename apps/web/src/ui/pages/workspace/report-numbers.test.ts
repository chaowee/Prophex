import { describe, expect, it } from "vitest";

import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";

describe("formatReportNumber", () => {
  it("keeps two decimals for anything at or above 1 and groups thousands", () => {
    expect(formatReportNumber("85507.5000")).toBe("85,507.50");
    expect(formatReportNumber("114623.7")).toBe("114,623.70");
    expect(formatReportNumber("43.7891")).toBe("43.79");
    expect(formatReportNumber("-104.1699")).toBe("-104.17");
    expect(formatReportNumber("-59571.9")).toBe("-59,571.90");
    expect(formatReportNumber("1.4")).toBe("1.40");
    expect(formatReportNumber("62")).toBe("62.00");
  });

  it("rounds half up on the decimal digits, not through the binary double", () => {
    expect(formatReportNumber("62202.5750")).toBe("62,202.58");
    expect(formatReportNumber("76100.9756")).toBe("76,100.98");
    expect(formatReportNumber("-0.00000000")).toBe("0");
  });

  it("widens precision below 1 instead of flattening small numbers to 0.00", () => {
    expect(formatReportNumber("0.00010000")).toBe("0.0001");
    expect(formatReportNumber("0.00001152")).toBe("0.00001152");
    expect(formatReportNumber("-0.00004500")).toBe("-0.000045");
    expect(formatReportNumber("2.1694")).toBe("2.17");
    expect(formatReportNumber("0.5")).toBe("0.5");
    expect(formatReportNumber("0")).toBe("0");
  });

  it("passes through anything that is not a plain number", () => {
    // 百分比与自由文本不归这把尺子管。
    expect(formatReportNumber("62.5%")).toBe("62.5%");
    expect(formatReportNumber("up")).toBe("up");
    expect(formatReportNumber("")).toBe("");
    expect(formatReportNumber(null)).toBe("");
    expect(formatReportNumber(undefined)).toBe("");
  });

  it("accepts numbers as well as strings", () => {
    expect(formatReportNumber(74)).toBe("74.00");
    expect(formatReportNumber(0.25)).toBe("0.25");
  });

  it("handles rounding across 1, tiny negative zeros, leading plus, and scientific notation", () => {
    expect(formatReportNumber("0.99999")).toBe("1.00");
    expect(formatReportNumber("-0.99999")).toBe("-1.00");
    expect(formatReportNumber("-1e-15")).toBe("0");
    expect(formatReportNumber(-1e-15)).toBe("0");
    expect(formatReportNumber("+123.456")).toBe("123.46");
    expect(formatReportNumber("1.23e-5")).toBe("0.0000123");
    expect(formatReportRange("1.2e-5 - 2.4e-5")).toBe("0.000012 – 0.000024");
  });
});

describe("formatReportRange", () => {
  it("formats both sides of a zone and normalizes the connector to an en dash", () => {
    expect(formatReportRange("76015 – 77720")).toBe("76,015.00 – 77,720.00");
    expect(formatReportRange("76100.9756 - 77700.1234")).toBe("76,100.98 – 77,700.12");
    expect(formatReportRange("73,012.49 - 76,168.80")).toBe("73,012.49 – 76,168.80");
  });

  it("never splits a negative number", () => {
    expect(formatReportRange("-104.17")).toBe("-104.17");
    expect(formatReportRange("0.00001152")).toBe("0.00001152");
  });

  it("returns an empty string for missing input", () => {
    expect(formatReportRange(null)).toBe("");
    expect(formatReportRange(undefined)).toBe("");
  });
});
