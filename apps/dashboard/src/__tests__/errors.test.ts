import { describe, expect, it } from "vitest";
import { ApiError, errorMessage, parseProblem } from "../api/errors";

function res(body: string, status: number, headers: Record<string, string> = {}): Response {
  return new Response(body, { status, headers: { "Content-Type": "application/problem+json", ...headers } });
}

describe("problem+json parsing", () => {
  it("maps detail, code, request id and per-field errors", async () => {
    const error = await parseProblem(
      res(
        JSON.stringify({
          title: "Validation failed",
          status: 422,
          detail: "The request is invalid.",
          code: "validation_error",
          request_id: "req-abc-123456",
          errors: [
            { field: "price", message: "Input should be greater than or equal to 0" },
            { field: "price", message: "second message for same field is ignored" },
            { field: "name", message: "String should have at least 1 character" },
          ],
        }),
        422,
      ),
    );

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(422);
    expect(error.code).toBe("validation_error");
    expect(error.message).toBe("The request is invalid.");
    expect(error.requestId).toBe("req-abc-123456");
    expect(error.fieldErrors).toEqual({
      price: "Input should be greater than or equal to 0",
      name: "String should have at least 1 character",
    });
    expect(error.is("validation_error")).toBe(true);
  });

  it("falls back to the x-request-id header and friendly text when the body is not JSON", async () => {
    const error = await parseProblem(res("<html>Bad gateway</html>", 503, { "x-request-id": "hdr-id-12345678" }));
    expect(error.status).toBe(503);
    expect(error.message).toBe("The service is temporarily unavailable. Please try again soon.");
    expect(error.requestId).toBe("hdr-id-12345678");
    expect(error.message).not.toContain("<html>");
  });

  it("reads Retry-After for throttled requests and words it for people", async () => {
    const error = await parseProblem(
      res(JSON.stringify({ status: 429, detail: "Too many attempts. Please try again later.", code: "rate_limited" }), 429, {
        "retry-after": "900",
      }),
    );
    expect(error.retryAfterSeconds).toBe(900);
    expect(errorMessage(error)).toBe("Too many attempts. Please try again later. Try again in about 15 minutes.");
  });

  it("surfaces the codes the dashboard branches on", async () => {
    for (const [status, code] of [
      [503, "auth_not_configured"],
      [403, "password_change_required"],
      [403, "service_not_enabled"],
      [403, "forbidden"],
      [403, "account_inactive"],
      [409, "insufficient_stock"],
    ] as const) {
      const error = await parseProblem(res(JSON.stringify({ status, detail: "x", code }), status));
      expect(error.status).toBe(status);
      expect(error.code).toBe(code);
    }
  });

  it("never leaks unknown values: non-ApiError exceptions become a generic message", () => {
    expect(errorMessage(new Error("TypeError: token=abc123 failed"))).toBe("Something went wrong. Please try again.");
  });
});
