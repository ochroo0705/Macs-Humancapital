import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AssistantFab } from "./AssistantFab";
import { PalettePanelProvider, usePalettePanel } from "./palette/PalettePanelContext";
import { useMeta } from "./useMeta";

vi.mock("./useMeta", () => ({ useMeta: vi.fn() }));

const META = {
  backend_version: "dev",
  api_version: 1,
  company: { name: "", logo_url: null },
  modules: {},
  csrf: "token",
  user: { id: 7, username: "bat", first_name: "", full_name: "Бат", must_change_password: false, perms: [], own_record: false },
  assistant_enabled: true,
};

function setMeta(meta: unknown) {
  vi.mocked(useMeta).mockReturnValue({ data: meta } as never);
}

// Shows what the panel state is, so a test can see the toggle take effect.
function PanelProbe() {
  const panel = usePalettePanel();
  return <p data-testid="panel-state">{panel.isOpen ? "open" : "closed"}</p>;
}

function renderFab() {
  return render(
    <PalettePanelProvider>
      <AssistantFab />
      <PanelProbe />
    </PalettePanelProvider>,
  );
}

describe("AssistantFab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    sessionStorage.clear();
  });

  it("renders nothing when the meta answer has not loaded", () => {
    setMeta(undefined);
    renderFab();
    expect(screen.queryByRole("button", { name: "Асуух" })).toBeNull();
  });

  it("renders nothing when the assistant is off", () => {
    setMeta({ ...META, assistant_enabled: false });
    renderFab();
    expect(screen.queryByRole("button", { name: "Асуух" })).toBeNull();
  });

  it("renders the button with its label and attributes when the assistant is on", () => {
    setMeta(META);
    renderFab();
    const button = screen.getByRole("button", { name: "Асуух" });
    expect(button.textContent).toBe("Асуух");
    expect(button.hasAttribute("data-assistant-fab")).toBe(true);
    expect(button.getAttribute("type")).toBe("button");
    expect(button.getAttribute("aria-controls")).toBe("assistant-panel");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(button.className).toContain("fixed bottom-4 right-4 z-40");
    expect(button.className).toContain("bg-violet-600");
    expect(button.className).toContain("max-sm:min-h-11");
    expect(button.className).toContain("print:hidden");
  });

  it("toggles the panel on click and aria-expanded follows it", () => {
    setMeta(META);
    renderFab();
    const button = screen.getByRole("button", { name: "Асуух" });

    fireEvent.click(button);
    expect(screen.getByTestId("panel-state").textContent).toBe("open");
    expect(button.getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(button);
    expect(screen.getByTestId("panel-state").textContent).toBe("closed");
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("stays visible while the panel is open, as palette.js leaves it", () => {
    setMeta(META);
    renderFab();
    fireEvent.click(screen.getByRole("button", { name: "Асуух" }));
    expect(screen.getByRole("button", { name: "Асуух" })).toBeTruthy();
  });
});
