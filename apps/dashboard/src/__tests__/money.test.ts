import { describe, expect, it } from "vitest";
import { ApiClient } from "../api/client";
import { createApi } from "../api/endpoints";
import { formatMoney, isMoneyInput } from "../format";
import { BASE, json, memoryStore, mockFetch, sessionPayload } from "./helpers";

describe("money is text end to end", () => {
  it("sends prices exactly as typed strings and reads them back as strings", async () => {
    const mock = mockFetch({
      "POST /api/v1/products/p1/variants": (call) =>
        json({ id: "v1", product_id: "p1", ...(call.body as object), stock_qty: 0, reserved_qty: 0, available_qty: 0 }, 201),
      "PATCH /api/v1/products/p1/variants/v1": (call) => json({ id: "v1", ...(call.body as object) }),
      "POST /api/v1/business/delivery-zones": (call) => json({ id: "z1", ...(call.body as object) }, 201),
    });
    const client = new ApiClient({ baseUrl: BASE, store: memoryStore("r"), fetchImpl: mock.fetch });
    client.adopt(sessionPayload());
    const api = createApi(client);

    const created = await api.catalogue.createVariant("p1", {
      sku: null, size: "32", colour: "Black", style: null, price: "2500.10", initial_stock: 3, active: true,
    });
    await api.catalogue.updateVariant("p1", "v1", { price: "0.10" });
    await api.business.createZone({ name: "CBD", fee: "150.00", active: true, notes: null });

    // The raw request text must contain quoted decimal strings: never 2500.1 or 0.1 (which JS numbers would produce).
    expect(mock.calls[0]?.body).toMatchObject({ price: "2500.10" });
    expect(typeof (mock.calls[0]?.body as { price: unknown }).price).toBe("string");
    expect(mock.calls[1]?.body).toEqual({ price: "0.10" });
    expect((mock.calls[2]?.body as { fee: unknown }).fee).toBe("150.00");
    expect(created.price).toBe("2500.10");
  });

  it("formats without floating point: grouping and two decimals only", () => {
    expect(formatMoney("2500.00")).toBe("KES 2,500.00");
    expect(formatMoney("2500.1")).toBe("KES 2,500.10");
    expect(formatMoney("0.10")).toBe("KES 0.10");
    expect(formatMoney("1234567.89", "USD")).toBe("USD 1,234,567.89");
    // 0.1 + 0.2 style trouble can never appear because nothing is ever parsed to a number
    expect(formatMoney("0.30")).toBe("KES 0.30");
    expect(formatMoney("not money")).toBe("not money");
  });

  it("accepts only plain non-negative decimals with up to two places as input", () => {
    for (const ok of ["0", "10", "2500.5", "2500.50", " 12.00 "]) expect(isMoneyInput(ok)).toBe(true);
    for (const bad of ["", "-1", "1.234", "1,000", "abc", "1e3", "٣", "12.", ".5", "NaN"]) expect(isMoneyInput(bad)).toBe(false);
  });
});
