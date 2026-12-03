import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TokenShownPanel } from "./TokenShownPanel";

const TOKEN = "mhc_abcdRAW1234567";

function setClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: writeText === undefined ? undefined : { writeText },
  });
}

describe("TokenShownPanel", () => {
  beforeEach(() => {
    setClipboard(vi.fn().mockResolvedValue(undefined));
  });

  afterEach(() => {
    cleanup();
    setClipboard(undefined);
    vi.restoreAllMocks();
  });

  it("the copy button copies exactly the token", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    setClipboard(writeText);
    render(<TokenShownPanel token={TOKEN} onDone={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "Хуулах" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(TOKEN));
    expect(writeText).toHaveBeenCalledTimes(1);
  });

  it("shows the token once in the panel and «Болсон» is the only way out", () => {
    const onDone = vi.fn();
    render(<TokenShownPanel token={TOKEN} onDone={onDone} />);
    expect(screen.getByText(TOKEN)).toBeTruthy();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onDone).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Болсон" }));
    expect(onDone).toHaveBeenCalledTimes(1);
  });
});
