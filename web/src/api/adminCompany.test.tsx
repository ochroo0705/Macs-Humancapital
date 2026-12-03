// The harness is imported first: it stubs fetch before ./client (and so ./adminCompany) load.
import {
  fetchMock,
  invalidatedKeys,
  jsonResponse,
  newClient,
  resetFetch,
  resetObservers,
  wrapperFor,
} from "./testSupport";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrf } from "./client";
import { companyKeys, useCompanyForm, useSaveCompany, type CompanyFormOut, type CompanySaveOut } from "./adminCompany";
import { adminKeys } from "./adminPanel";

const FORM: CompanyFormOut = {
  can_change: true,
  has_logo: false,
  is_new: true,
  logo_name: "",
  title: "Байгууллагын тохиргоо",
  modules: [],
  sections: [],
};

const SAVED: CompanySaveOut = { ok: true, form_errors: [], field_errors: {} };

beforeEach(() => {
  setCsrf("tok");
});

afterEach(() => {
  cleanup();
  resetObservers();
  resetFetch();
});

describe("useCompanyForm", () => {
  it("gets /api/v1/admin-company and returns the page", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, FORM));
    const { result } = renderHook(() => useCompanyForm(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-company");
    expect(result.current.data).toEqual(FORM);
  });

  it("a 403 on the GET rejects with the status (the house forbidden page)", async () => {
    fetchMock.mockResolvedValue(jsonResponse(403, { code: "forbidden", form_errors: [], field_errors: {} }));
    const { result } = renderHook(() => useCompanyForm(), { wrapper: wrapperFor(newClient()) });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect((result.current.error as { status?: number }).status).toBe(403);
  });
});

describe("useSaveCompany", () => {
  it("sends one multipart POST with values_json, logo_clear and the logo file", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, SAVED));
    const append = vi.spyOn(FormData.prototype, "append");
    const { result } = renderHook(() => useSaveCompany(), { wrapper: wrapperFor(newClient()) });
    const logo = new File(["x"], "logo.png", { type: "image/png" });
    await act(async () => {
      await result.current.mutateAsync({ values: { name: "MACS" }, logo, logoClear: false });
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const request = fetchMock.mock.calls[0][0] as Request;
    expect(request.method).toBe("POST");
    expect(new URL(request.url).pathname).toBe("/api/v1/admin-company");
    expect(request.headers.get("content-type")).toMatch(/^multipart\/form-data/);
    expect(request.headers.get("X-CSRFToken")).toBe("tok");
    const parts = append.mock.calls.map((call) => call[0]);
    expect(parts).toEqual(["values_json", "logo_clear", "logo"]);
    expect(append.mock.calls[0][1]).toBe(JSON.stringify({ name: "MACS" }));
    expect(append.mock.calls[1][1]).toBe("false");
    // The third part is the very File that was passed in, not a copy or a string.
    expect(append.mock.calls[2][1]).toBe(logo);
    append.mockRestore();
  });

  it("omits the logo part when no file is chosen and sends logo_clear true", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, SAVED));
    const append = vi.spyOn(FormData.prototype, "append");
    const { result } = renderHook(() => useSaveCompany(), { wrapper: wrapperFor(newClient()) });
    await act(async () => {
      await result.current.mutateAsync({ values: {}, logo: null, logoClear: true });
    });
    expect(append.mock.calls.map((call) => call[0])).toEqual(["values_json", "logo_clear"]);
    expect(append.mock.calls[1][1]).toBe("true");
    append.mockRestore();
  });

  it("on ok refreshes the company form and the admin home", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, SAVED));
    const client = newClient();
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveCompany(), { wrapper: wrapperFor(client) });
    await act(async () => {
      await result.current.mutateAsync({ values: {}, logo: null, logoClear: false });
    });
    const keys = invalidatedKeys(spy).map((filter) => filter.queryKey);
    expect(keys).toContainEqual(companyKeys.form());
    expect(keys).toContainEqual(adminKeys.home());
  });

  it("on a refusal (ok false) refreshes nothing", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(200, { ok: false, form_errors: [], field_errors: { soon_days: ["Хэт их"] } }),
    );
    const client = newClient();
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useSaveCompany(), { wrapper: wrapperFor(client) });
    let answer: CompanySaveOut | undefined;
    await act(async () => {
      answer = await result.current.mutateAsync({ values: {}, logo: null, logoClear: false });
    });
    expect(answer?.ok).toBe(false);
    expect(spy).not.toHaveBeenCalled();
  });
});
