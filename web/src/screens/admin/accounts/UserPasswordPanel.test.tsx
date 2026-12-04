import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UserPasswordPanel } from "./UserPasswordPanel";

const USERNAME = "anna.b";
const PASSWORD = "Tmp-7kQ2-xW9p";
const FALLBACK = "Хуулж чадсангүй, текстийг сонгож хуулна уу.";

function renderPanel(onDone = vi.fn()) {
  render(<UserPasswordPanel username={USERNAME} password={PASSWORD} onDone={onDone} />);
  return { onDone };
}

function setClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: writeText === undefined ? undefined : { writeText },
  });
}

describe("UserPasswordPanel", () => {
  beforeEach(() => {
    setClipboard(vi.fn().mockResolvedValue(undefined));
  });

  afterEach(() => {
    cleanup();
    setClipboard(undefined);
    window.getSelection()?.removeAllRanges();
    localStorage.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it("shows the username, the temporary password once and the two warnings", () => {
    renderPanel();
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(screen.getByText(USERNAME)).toBeTruthy();
    const box = screen.getByText(PASSWORD);
    expect(box.className).toContain("font-mono");
    expect(box.className).toContain("select-all");
    expect(screen.getByText(/нэг удаа харагдана/)).toBeTruthy();
    expect(screen.getByText(/анх нэвтрэхдээ солино/)).toBeTruthy();
  });

  it("copies the password to the clipboard", async () => {
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(PASSWORD));
    expect(screen.queryByText(FALLBACK)).toBeNull();
  });

  it("shows the fallback line and selects the password when the clipboard write fails", async () => {
    setClipboard(vi.fn().mockRejectedValue(new Error("denied")));
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    expect(await screen.findByText(FALLBACK)).toBeTruthy();
    expect(window.getSelection()?.toString()).toContain(PASSWORD);
  });

  it("shows the fallback line when there is no clipboard API", async () => {
    setClipboard(undefined);
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    expect(await screen.findByText(FALLBACK)).toBeTruthy();
  });

  it("does not close on Escape, an overlay click or a missing ✕", () => {
    const { onDone } = renderPanel();
    const dialog = screen.getByRole("dialog");
    fireEvent.keyDown(dialog, { key: "Escape" });
    fireEvent.keyDown(document, { key: "Escape" });
    const overlay = dialog.parentElement as HTMLElement;
    fireEvent.mouseDown(overlay);
    fireEvent.click(overlay);
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(document.querySelector("[data-modal-x]")).toBeNull();
  });

  it("calls onDone once when «Болсон» is pressed", () => {
    const { onDone } = renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Болсон" }));
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("moves focus into the panel on mount", () => {
    renderPanel();
    const dialog = screen.getByRole("dialog");
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  it("Tab from the last control wraps to the first, and Shift+Tab from the first wraps to the last", () => {
    renderPanel();
    const copy = screen.getByRole("button", { name: "Хуулах" });
    const done = screen.getByRole("button", { name: "Болсон" });
    done.focus();
    fireEvent.keyDown(done, { key: "Tab" });
    expect(document.activeElement).toBe(copy);
    fireEvent.keyDown(copy, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(done);
  });

  it("restores focus to the previously focused element after «Болсон»", () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Нээх";
    document.body.appendChild(trigger);
    try {
      trigger.focus();
      renderPanel();
      fireEvent.click(screen.getByRole("button", { name: "Болсон" }));
      expect(document.activeElement).toBe(trigger);
    } finally {
      trigger.remove();
    }
  });

  it("never puts the password in the title, storage or the console", async () => {
    const consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => undefined),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalled());
    expect(document.title).not.toContain(PASSWORD);
    const storageDump = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
    expect(storageDump).not.toContain(PASSWORD);
    for (const spy of consoleSpies) {
      expect(JSON.stringify(spy.mock.calls)).not.toContain(PASSWORD);
    }
  });
});
