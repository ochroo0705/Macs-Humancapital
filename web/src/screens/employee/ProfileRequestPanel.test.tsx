import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { confirm } from "../../widgets/confirm";
import { ProfileRequestPanel } from "./ProfileRequestPanel";

// fetch and Request are stubbed before the api client is imported (openapi-fetch captures fetch when it is created), as in
// SetupCard.test. The profile-request calls go through this stub.
const h = vi.hoisted(() => {
  const fetchMock = vi.fn();
  const NativeRequest = globalThis.Request;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => fetchMock(input, init));
  vi.stubGlobal(
    "Request",
    class extends NativeRequest {
      constructor(input: RequestInfo | URL, init?: RequestInit) {
        super(typeof input === "string" ? new URL(input, window.location.origin) : input, init);
      }
    },
  );
  return { fetchMock };
});
const fetchMock = h.fetchMock;

vi.mock("../../widgets/confirm", () => ({
  confirm: vi.fn(),
}));

type Item = { name: string; label: string; old: string; new: string };
type Open = { open: boolean; id: number | null; requester: string; created: string; items: Item[] };

const OPEN: Open = {
  open: true,
  id: 3,
  requester: "Бат",
  created: "2026-11-29 10:00",
  items: [
    { name: "phone", label: "Ажлын утас", old: "", new: "99112233" },
    { name: "email", label: "Имэйл", old: "a@example.mn", new: "b@example.mn" },
  ],
};

let client: QueryClient;
let posted: string[] = [];
let postedBodies: unknown[] = [];
let decisionAnswer: () => Response;
const BASE = "/api/v1/employees/7/profile-request";

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

// Answers the profile-request calls: the GET with `current`, each POST through `decisionAnswer`.
function route(current: Open) {
  fetchMock.mockImplementation(async (input: unknown) => {
    const request = input as Request;
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === BASE) {
      return json(current);
    }
    if (request.method === "POST" && url.pathname.startsWith(BASE + "/")) {
      posted.push(url.pathname);
      postedBodies.push(request.headers.get("content-type") ? await request.clone().text() : null);
      return decisionAnswer();
    }
    throw new Error(`unexpected request ${request.method} ${url.pathname}`);
  });
}

function renderPanel(ui: ReactNode) {
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  fetchMock.mockReset();
  vi.mocked(confirm).mockReset();
  posted = [];
  postedBodies = [];
  decisionAnswer = () => json({ ok: true, message: "" });
  route(OPEN);
});

afterEach(() => {
  cleanup();
});

describe("ProfileRequestPanel", () => {
  it("lists each item with its old and new value for HR, and approve posts", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    expect(await screen.findByText("Ажлын утас")).toBeTruthy();
    expect(screen.getByText("Имэйл")).toBeTruthy();
    expect(screen.getByText("a@example.mn", { exact: false })).toBeTruthy();
    expect(screen.getByText("b@example.mn", { exact: false })).toBeTruthy();
    // An empty old value reads as a dash.
    expect(screen.getByText("—", { exact: false })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Батлах" }));
    await waitFor(() => expect(posted).toEqual([`${BASE}/approve`]));
  });

  it("asks for a reason before rejecting: an empty reason posts nothing", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    await screen.findByText("Ажлын утас");

    fireEvent.click(screen.getByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    const submit = within(dialog).getByRole("button", { name: "Татгалзах" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.click(submit);
    expect(posted).toEqual([]);

    const reason = within(dialog).getByRole("textbox");
    fireEvent.change(reason, { target: { value: "Буруу мэдээлэл" } });
    expect((within(dialog).getByRole("button", { name: "Татгалзах" }) as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Татгалзах" }));
    await waitFor(() => expect(posted).toEqual([`${BASE}/reject`]));
    expect(postedBodies[0]).toBe(JSON.stringify({ note: "Буруу мэдээлэл" }));
  });

  it("shows the owner the waiting line and withdraw, with no approve or reject", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={false} />);
    expect(await screen.findByText("Таны хүсэлт HR-д хүлээгдэж байна")).toBeTruthy();
    expect(screen.getByText("Ажлын утас")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Батлах" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Татгалзах" })).toBeNull();

    vi.mocked(confirm).mockResolvedValue(true);
    fireEvent.click(screen.getByRole("button", { name: "Буцаах" }));
    await waitFor(() => expect(posted).toEqual([`${BASE}/withdraw`]));
    expect(confirm).toHaveBeenCalled();
  });

  it("does not withdraw when the owner cancels the question", async () => {
    vi.mocked(confirm).mockResolvedValue(false);
    renderPanel(<ProfileRequestPanel pk={7} canManage={false} />);
    fireEvent.click(await screen.findByRole("button", { name: "Буцаах" }));
    await waitFor(() => expect(confirm).toHaveBeenCalled());
    expect(posted).toEqual([]);
  });

  it("renders nothing when open is false", async () => {
    route({ ...OPEN, open: false, id: null, items: [] });
    const { container } = renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    // Wait until the request has answered, so the empty render is the answer's, not the loading state.
    await waitFor(() => expect(client.getQueryState(["employee", 7, "profile-request"])?.status).toBe("success"));
    expect(container.innerHTML).toBe("");
  });

  it("shows a server refusal as a red line in the card, with no second pop-up", async () => {
    decisionAnswer = () => json({ ok: false, message: "Хүсэлт аль хэдийн шийдэгдсэн байна." });
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Батлах" }));
    expect(await screen.findByText("Хүсэлт аль хэдийн шийдэгдсэн байна.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("two fast clicks on Батлах post approve once", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    const approveButton = await screen.findByRole("button", { name: "Батлах" });
    fireEvent.click(approveButton);
    fireEvent.click(approveButton);
    await waitFor(() => expect(posted).toEqual([`${BASE}/approve`]));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(posted).toHaveLength(1);
  });

  it("refuses a whitespace-only reason: nothing posts, even on submit", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    const reason = within(dialog).getByRole("textbox");
    fireEvent.change(reason, { target: { value: "   " } });
    expect((within(dialog).getByRole("button", { name: "Татгалзах" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.submit(reason.closest("form") as HTMLFormElement);
    expect(posted).toEqual([]);
  });

  it("caps the reason at 200 characters", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    const reason = within(dialog).getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(reason, { target: { value: "а".repeat(201) } });
    expect(reason.value.length).toBe(200);
  });

  it("the reject pop-up is titled and its reason box has focus on open", async () => {
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Татгалзах шалтгаан" })).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByRole("textbox"));
  });

  it("Escape with typed text asks first, and stays open when the answer is no", async () => {
    vi.mocked(confirm).mockResolvedValue(false);
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Буруу" } });
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(confirm).toHaveBeenCalled());
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(posted).toEqual([]);
  });

  it("an overlay click with typed text closes the pop-up when the answer is yes, and posts nothing", async () => {
    vi.mocked(confirm).mockResolvedValue(true);
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Татгалзах" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "Буруу" } });
    const overlay = dialog.parentElement as HTMLElement;
    fireEvent.mouseDown(overlay);
    fireEvent.click(overlay);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(confirm).toHaveBeenCalled();
    expect(posted).toEqual([]);
  });

  it.each([403, 404])("renders nothing when the request answers %i", async (status) => {
    fetchMock.mockImplementation(async (input: unknown) => {
      const request = input as Request;
      if (request.method === "GET") return json({ detail: "refused" }, status);
      throw new Error(`unexpected request ${request.method}`);
    });
    const { container } = renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    await waitFor(() => expect(client.getQueryState(["employee", 7, "profile-request"])?.status).toBe("error"));
    expect(container.innerHTML).toBe("");
  });

  it("an approval that saves refreshes the request, the head and the personal tab", async () => {
    const spy = vi.spyOn(client, "invalidateQueries");
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Батлах" }));
    await waitFor(() => expect(posted).toHaveLength(1));
    const keys = spy.mock.calls.map((call) => call[0]);
    expect(keys).toContainEqual({ queryKey: ["employee", 7, "profile-request"], exact: true });
    expect(keys).toContainEqual({ queryKey: ["employee", 7], exact: true });
    expect(keys).toContainEqual({ queryKey: ["employee", 7, "personal"], exact: true });
  });

  it("a refused approval refreshes nothing", async () => {
    decisionAnswer = () => json({ ok: false, message: "Татгалзсан." });
    const spy = vi.spyOn(client, "invalidateQueries");
    renderPanel(<ProfileRequestPanel pk={7} canManage={true} />);
    fireEvent.click(await screen.findByRole("button", { name: "Батлах" }));
    expect(await screen.findByText("Татгалзсан.")).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it("withdraw posts only after the confirm is answered, and then refetches the request", async () => {
    let answerConfirm: (value: boolean) => void = () => {};
    vi.mocked(confirm).mockReturnValue(new Promise<boolean>((resolve) => (answerConfirm = resolve)));
    const countGets = () =>
      fetchMock.mock.calls.filter(([input]) => {
        const request = input as Request;
        return request.method === "GET" && new URL(request.url).pathname === BASE;
      }).length;
    renderPanel(<ProfileRequestPanel pk={7} canManage={false} />);
    const withdrawButton = (await screen.findByRole("button", { name: "Буцаах" })) as HTMLButtonElement;
    const getsBefore = countGets();

    fireEvent.click(withdrawButton);
    await waitFor(() => expect(withdrawButton.disabled).toBe(true));
    expect(posted).toEqual([]);

    answerConfirm(true);
    await waitFor(() => expect(posted).toEqual([`${BASE}/withdraw`]));
    await waitFor(() => expect(countGets()).toBeGreaterThan(getsBefore));
  });
});
