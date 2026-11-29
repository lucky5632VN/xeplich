import { describe, expect, it } from "vitest";
import { formatWeekday, getDateForWeekday } from "./dateUtils";

describe("dateUtils", () => {
  it("tính đúng ngày Thứ 2, Thứ 7 và Chủ Nhật", () => {
    expect(getDateForWeekday("2026-11-23", 2)).toBe("2026-11-23");
    expect(getDateForWeekday("2026-11-23", 7)).toBe("2026-11-28");
    expect(getDateForWeekday("2026-11-23", 8)).toBe("2026-11-29");
  });

  it("báo lỗi khi start_date không phải Thứ 2", () => {
    expect(() => getDateForWeekday("2026-11-24", 2)).toThrow("Thứ 2");
  });

  it("báo lỗi khi weekday ngoài khoảng 2..8", () => {
    expect(() => getDateForWeekday("2026-11-23", 9)).toThrow("không hợp lệ");
  });

  it("hiển thị tên thứ tiếng Việt", () => {
    expect(formatWeekday(2)).toBe("Thứ 2");
    expect(formatWeekday(8)).toBe("Chủ Nhật");
  });
});
