export const WEEKDAY_NAMES: Record<number, string> = {
  2: "Thứ 2",
  3: "Thứ 3",
  4: "Thứ 4",
  5: "Thứ 5",
  6: "Thứ 6",
  7: "Thứ 7",
  8: "Chủ Nhật",
};

export function formatWeekday(weekday: number): string {
  return WEEKDAY_NAMES[weekday] ?? `Thứ ${weekday}`;
}

export function getDateForWeekday(weekStartIso: string, weekday: number): string {
  const parts = weekStartIso.split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) {
    throw new Error(`Ngày bắt đầu tuần không hợp lệ: ${weekStartIso}`);
  }
  const [year, month, day] = parts;
  const start = new Date(Date.UTC(year, month - 1, day));
  if (start.getUTCDay() !== 1) {
    throw new Error(`Ngày bắt đầu tuần (${weekStartIso}) phải là Thứ 2.`);
  }
  if (weekday < 2 || weekday > 8) {
    throw new Error(`Mã thứ trong tuần không hợp lệ: ${weekday}`);
  }
  start.setUTCDate(start.getUTCDate() + (weekday - 2));
  return start.toISOString().slice(0, 10);
}
