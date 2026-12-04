import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { saveDraft } from "./api";
import type { DraftResult } from "./api";
import type { FormValues } from "./formState";
import { useAutosave } from "./useAutosave";
import { MSG_CLOSED, MSG_FAILED, MSG_SAVED, MSG_SAVING } from "./messages";

vi.mock("./api", () => ({ saveDraft: vi.fn() }));

const saveDraftMock = vi.mocked(saveDraft);
const TOKEN = "a".repeat(20);

const BASE: FormValues = {
  person: { family_name: "Бат" },
  contact: {},
  education: [],
  family: [],
};

function edited(name: string): FormValues {
  return { ...BASE, person: { family_name: name } };
}

// A save the test resolves by hand.
function pendingSave() {
  let resolve: (result: DraftResult) => void = () => {};
  saveDraftMock.mockImplementationOnce(
    () => new Promise<DraftResult>((done) => (resolve = done)),
  );
  return (result: DraftResult) => resolve(result);
}

async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
}

// Lets a save that the mock already resolved run its then-callbacks. It does not pick the outcome:
// that is set by mockResolvedValue / mockResolvedValueOnce or by finish(...).
async function settle() {
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  saveDraftMock.mockReset();
  saveDraftMock.mockResolvedValue({ kind: "saved" });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("useAutosave", () => {
  it("waits 1500 ms after the last edit and sends once", async () => {
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1000);
    rerender({ values: edited("Сара") });
    await advance(1499);
    expect(saveDraftMock).not.toHaveBeenCalled();
    await advance(1);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
    expect(saveDraftMock.mock.calls[0][1].person).toEqual({ family_name: "Сара" });
    await settle();
    expect(result.current.status).toBe("saved");
    expect(result.current.text).toBe(MSG_SAVED);
  });

  it("an edit during a save sends one more after it ends, not two", async () => {
    const finish = pendingSave();
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1500);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
    expect(result.current.text).toBe(MSG_SAVING);

    rerender({ values: edited("Сара") });
    await advance(1500);
    rerender({ values: edited("Саран") });
    await advance(1500);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);

    await act(async () => finish({ kind: "saved" }));
    expect(saveDraftMock).toHaveBeenCalledTimes(2);
    expect(saveDraftMock.mock.calls[1][1].person).toEqual({ family_name: "Саран" });
    await settle();
    expect(saveDraftMock).toHaveBeenCalledTimes(2);
  });

  it("409 stops saving and says the closed line", async () => {
    saveDraftMock.mockResolvedValueOnce({ kind: "closed" });
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1500);
    await settle();
    expect(result.current.status).toBe("closed");
    expect(result.current.text).toBe(MSG_CLOSED);

    rerender({ values: edited("Сара") });
    await advance(5000);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
    expect(result.current.text).toBe(MSG_CLOSED);
  });

  it("a failure shows the failed line and the next edit retries", async () => {
    saveDraftMock.mockResolvedValueOnce({ kind: "failed", lines: [] });
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1500);
    await settle();
    expect(result.current.status).toBe("failed");
    expect(result.current.text).toBe(MSG_FAILED);

    rerender({ values: edited("Сара") });
    await advance(1500);
    expect(saveDraftMock).toHaveBeenCalledTimes(2);
    await settle();
    expect(result.current.text).toBe(MSG_SAVED);
  });

  it("a refused draft shows the failed line", async () => {
    saveDraftMock.mockResolvedValueOnce({ kind: "refused", errors: { "person.x": ["Буруу"] } });
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1500);
    await settle();
    expect(result.current.text).toBe(MSG_FAILED);
  });

  it("flush sends now", async () => {
    const { rerender, result } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await act(async () => result.current.flush());
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
    await settle();
    await advance(5000);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
  });

  it("nothing is sent for the loaded values", async () => {
    const { result } = renderHook(() => useAutosave({ token: TOKEN, values: BASE, enabled: true }));
    await advance(10000);
    await act(async () => result.current.flush());
    expect(saveDraftMock).not.toHaveBeenCalled();
    expect(result.current.status).toBe("");
    expect(result.current.text).toBe("");
  });

  it("no update after unmount", async () => {
    const finish = pendingSave();
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    const { rerender, unmount } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    await advance(1500);
    unmount();
    await act(async () => finish({ kind: "saved" }));
    await advance(5000);
    expect(saveDraftMock).toHaveBeenCalledTimes(1);
    expect(errors).not.toHaveBeenCalled();
    errors.mockRestore();
  });

  it("edit then disable sends nothing, even after the delay", async () => {
    const { rerender, result } = renderHook(
      ({ values, enabled }: { values: FormValues; enabled: boolean }) =>
        useAutosave({ token: TOKEN, values, enabled }),
      { initialProps: { values: BASE, enabled: true } },
    );
    rerender({ values: edited("Сар"), enabled: true });
    await advance(1000);
    rerender({ values: edited("Сар"), enabled: false });
    await advance(5000);
    expect(saveDraftMock).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    await act(async () => result.current.flush());
    expect(saveDraftMock).not.toHaveBeenCalled();
  });

  it("a pending timer is cleared on unmount", async () => {
    const { rerender, unmount } = renderHook(
      ({ values }: { values: FormValues }) => useAutosave({ token: TOKEN, values, enabled: true }),
      { initialProps: { values: BASE } },
    );
    rerender({ values: edited("Сар") });
    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    await advance(5000);
    expect(saveDraftMock).not.toHaveBeenCalled();
  });
});
