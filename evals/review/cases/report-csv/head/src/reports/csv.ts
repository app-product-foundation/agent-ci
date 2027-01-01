import type { Report } from "./reports";

const cell = (value: string) => `"${value.replace(/^[=+\-@\t\r]/, "'$&").replaceAll('"', '""')}"`;

export function reportCsv(report: Report): string {
  return ["label,value", ...report.rows.map((row) => `${cell(row.label)},${row.value}`)].join("\n");
}
