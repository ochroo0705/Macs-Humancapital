import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { loadForm, saveDraft, submitForm, tokenOf } from "./api";
import type { Answers } from "./formState";

const fetchMock = vi.fn();

const TOKEN = "a".repeat(20);

const ANSWERS: Answers = {
  person: { family_name: "Бат", given_name: "Сараа" },
  education: [{ org_name: "Их сургууль" }],
  family: [],
  contact: {},
};

const PAGE = {
  person_fields: [],
  education_rows: [],
  family_rows: [],
  contact_fields: [],
  education_template: { index: "__i__", fields: [] },
  family_template: { index: "__i__", fields: [] },
  notice: "",
  notice_digest: "d",
  hr_note: "",
  has_photo: false,
  errors: [],
  agreed_correct: false,
  consent: false,
  max_education: 10,
  max_family: 20,
};

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function callAt(index: number): [string, RequestInit] {
  return fetchMock.mock.calls[index] as [string, RequestInit];
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("tokenOf", () => {
  it("accepts one 20-64 character token and rejects a slash, newline, empty, short and long", () => {
    expect(tokenOf(`/apply/${TOKEN}/`)).toBe(TOKEN);
    expect(tokenOf(`/apply/${"b".repeat(64)}/`)).toBe("b".repeat(64));
    expect(tokenOf(`/apply/${"c".repeat(19)}/`)).toBeNull();
    expect(tokenOf(`/apply/${"c".repeat(65)}/`)).toBeNull();
    expect(tokenOf(`/apply/${TOKEN}/x/`)).toBeNull();
    expect(tokenOf(`/apply/${TOKEN}\n/`)).toBeNull();
    expect(tokenOf("/apply//")).toBeNull();
    expect(tokenOf(`/apply/${TOKEN}`)).toBeNull();
    expect(tokenOf("/")).toBeNull();
  });
});

describe("loadForm", () => {
  it("maps 404 to notFound and 429 to tooMany", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(404, { code: "not_found" }));
    expect(await loadForm(TOKEN)).toEqual({ kind: "notFound" });
    fetchMock.mockResolvedValueOnce(jsonResponse(429, { code: "too_many" }));
    expect(await loadForm(TOKEN)).toEqual({ kind: "tooMany" });
  });

  it("reads an open page and a closed link, without cookies and without the cache", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { state: "open", page: PAGE }));
    expect(await loadForm(TOKEN)).toEqual({ kind: "open", page: PAGE });
    const [url, init] = callAt(0);
    expect(url).toBe(`/api/v1/apply/${TOKEN}`);
    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");

    fetchMock.mockResolvedValueOnce(jsonResponse(200, { state: "closed", page: null }));
    expect(await loadForm(TOKEN)).toEqual({ kind: "closed" });
  });

  it("an open state with no page is a failure, not an open form", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { state: "open", page: null }));
    expect(await loadForm(TOKEN)).toEqual({ kind: "failed", lines: [] });
  });

  it("a network failure or a server error is failed, never thrown", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("offline"));
    expect(await loadForm(TOKEN)).toEqual({ kind: "failed", lines: [] });
    fetchMock.mockResolvedValueOnce(jsonResponse(500, {}));
    expect(await loadForm(TOKEN)).toEqual({ kind: "failed", lines: [] });
  });
});

describe("saveDraft", () => {
  it("posts the answers as JSON, without cookies and without the cache, and reads 204 as saved", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "saved" });
    const [url, init] = callAt(0);
    expect(url).toBe(`/api/v1/apply/${TOKEN}/draft`);
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");
    expect(JSON.parse(init.body as string)).toEqual({ answers: ANSWERS });
  });

  it("409 is closed, 413 is tooLarge, and a 400 with errors is a refusal with its data", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(409, { code: "closed" }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "closed" });
    fetchMock.mockResolvedValueOnce(jsonResponse(413, { code: "too_large" }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "tooLarge" });
    fetchMock.mockResolvedValueOnce(jsonResponse(400, { errors: { "education.2.org_name": ["Урт"] } }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({
      kind: "refused",
      errors: { "education.2.org_name": ["Урт"] },
    });
  });

  it("404 is notFound and 429 is tooMany", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(404, { code: "not_found" }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "notFound" });
    fetchMock.mockResolvedValueOnce(jsonResponse(429, { code: "too_many" }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "tooMany" });
  });

  it("a bare bad_request 400 with no errors is a failure with no lines", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(400, { code: "bad_request" }));
    expect(await saveDraft(TOKEN, ANSWERS)).toEqual({ kind: "failed", lines: [] });
  });
});

describe("submitForm", () => {
  it("sends multipart with the answers JSON, the ticks and the photo", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { state: "done" }));
    const photo = new File(["x"], "face.jpg", { type: "image/jpeg" });
    const result = await submitForm(TOKEN, {
      answers: ANSWERS,
      agreedCorrect: true,
      consent: true,
      noticeDigest: "digest",
      photo,
    });
    expect(result).toEqual({ kind: "done" });
    const [url, init] = callAt(0);
    expect(url).toBe(`/api/v1/apply/${TOKEN}/submit`);
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");
    const body = init.body as FormData;
    expect(body).toBeInstanceOf(FormData);
    expect(body.get("answers")).toBe(JSON.stringify(ANSWERS));
    expect(body.get("agreed_correct")).toBe("1");
    expect(body.get("consent")).toBe("1");
    expect(body.get("notice_digest")).toBe("digest");
    expect((body.get("photo") as File).name).toBe("face.jpg");
  });

  it("leaves an unticked box and no photo out of the send", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { state: "closed" }));
    const result = await submitForm(TOKEN, {
      answers: ANSWERS,
      agreedCorrect: false,
      consent: true,
      noticeDigest: "",
      photo: null,
    });
    expect(result).toEqual({ kind: "closed" });
    const body = callAt(0)[1].body as FormData;
    expect(body.has("agreed_correct")).toBe(false);
    expect(body.has("photo")).toBe(false);
  });

  it("a refused send is data: the errors, the whole-form lines and the page again", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(200, {
        state: "open",
        ok: false,
        errors: { "person.register_no": ["Буруу"] },
        whole: ["Мэдээллээ шалгана уу."],
        page: PAGE,
      }),
    );
    const result = await submitForm(TOKEN, {
      answers: ANSWERS,
      agreedCorrect: true,
      consent: true,
      noticeDigest: "d",
      photo: null,
    });
    expect(result).toEqual({
      kind: "refused",
      errors: { "person.register_no": ["Буруу"] },
      whole: ["Мэдээллээ шалгана уу."],
      page: PAGE,
    });
  });

  it("413 is tooLarge and keeps the server's detail line (size cap or field count)", async () => {
    const input = { answers: ANSWERS, agreedCorrect: true, consent: true, noticeDigest: "", photo: null };
    fetchMock.mockResolvedValueOnce(jsonResponse(413, { code: "too_large", detail: "Хэмжээ хэт их байна." }));
    expect(await submitForm(TOKEN, input)).toEqual({ kind: "tooLarge", detail: "Хэмжээ хэт их байна." });
    fetchMock.mockResolvedValueOnce(jsonResponse(413, { code: "too_large" }));
    expect(await submitForm(TOKEN, input)).toEqual({ kind: "tooLarge", detail: "" });
  });

  it("a 400 keeps the server's shape line on the failure", async () => {
    const input = { answers: ANSWERS, agreedCorrect: true, consent: true, noticeDigest: "", photo: null };
    fetchMock.mockResolvedValueOnce(jsonResponse(400, { errors: { answers: ["Мэдээллийн хэлбэр буруу байна."] } }));
    expect(await submitForm(TOKEN, input)).toEqual({
      kind: "failed",
      lines: ["Мэдээллийн хэлбэр буруу байна."],
    });
  });

  it("a bare bad_request 400 is a failure with no lines", async () => {
    const input = { answers: ANSWERS, agreedCorrect: true, consent: true, noticeDigest: "", photo: null };
    fetchMock.mockResolvedValueOnce(jsonResponse(400, { code: "bad_request" }));
    expect(await submitForm(TOKEN, input)).toEqual({ kind: "failed", lines: [] });
  });

  it("404 notFound, a network failure failed", async () => {
    const input = { answers: ANSWERS, agreedCorrect: true, consent: true, noticeDigest: "", photo: null };
    fetchMock.mockResolvedValueOnce(jsonResponse(404, { code: "not_found" }));
    expect(await submitForm(TOKEN, input)).toEqual({ kind: "notFound" });
    fetchMock.mockRejectedValueOnce(new TypeError("offline"));
    expect(await submitForm(TOKEN, input)).toEqual({ kind: "failed", lines: [] });
  });
});
