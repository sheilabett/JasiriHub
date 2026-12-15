// Display helpers. Money is handled as text only: no parseFloat, no arithmetic, so there is no
// floating point rounding anywhere between the server and the screen.

const MONEY = /^(-?)(\d+)(?:\.(\d{1,2}))?$/;

export function formatMoney(amount: string, currency = "KES"): string {
  const match = MONEY.exec(amount.trim());
  if (!match) return amount;
  const [, sign, whole, cents = ""] = match;
  const grouped = (whole ?? "0").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${currency} ${sign}${grouped}.${cents.padEnd(2, "0")}`;
}

/** True for a plain decimal with at most two places, the only form the API accepts for money. */
export function isMoneyInput(value: string): boolean {
  return MONEY.test(value.trim()) && !value.trim().startsWith("-");
}

export function formatDateTime(iso: string | null): string {
  if (!iso) return "Never";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function titleCase(value: string): string {
  return value.replace(/[_.]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export const ROLE_LABEL = { owner: "Owner", staff: "Staff", read_only: "Read only" } as const;
