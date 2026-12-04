import { expect, it } from "vitest";
import { date, decisionLabel, money, words } from "./format";

it("formats money in US dollars", () => {
  expect(money(1250)).toBe("$1,250.00");
  expect(money(0)).toBe("$0.00");
});

it("formats dates", () => {
  expect(date("2026-06-24")).toBe("Jun 24, 2026");
});

it("turns codes into words", () => {
  expect(words("trip_delay")).toBe("Trip delay");
  expect(decisionLabel("refer")).toBe("Referred");
  expect(decisionLabel("pending_review")).toBe("Pending review");
});
