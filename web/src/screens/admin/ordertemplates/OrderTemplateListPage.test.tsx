// The order template list (/admin-app/order-templates/). The API answers come from the fetch stub of api/testSupport.
import { fetchMock, jsonResponse, resetFetch, resetObservers, urlOf } from "../../../api/testSupport";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router";
import { OrderTemplateListPage } from "./OrderTemplateListPage";
import { LIST_ANSWER } from "./testFixtures";

vi.mock("../../../api/me", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../../api/me")>()),
  retryMe: () => false,
}));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/admin-app/order-templates/"]}>
        <Routes>
          <Route path="/admin-app/order-templates/" element={<OrderTemplateListPage />} />
          <Route path="/admin-app/order-templates/:pk/" element={<p>editor opened</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function answerWith(status: number, body: unknown) {
  fetchMock.mockImplementation(async () => jsonResponse(status, body));
}

describe("OrderTemplateListPage", () => {
  beforeEach(() => {
    resetFetch();
  });

  afterEach(() => {
    cleanup();
    resetObservers();
  });

  it("renders one row per order type with its source, flags, time and the edit and download links", async () => {
    answerWith(200, LIST_ANSWER);
    renderPage();
    const first = (await screen.findByText("Ажилд авах")).closest("li") as HTMLElement;
    expect(within(first).getByText("Анхдагч (стандарт)")).toBeTruthy();
    // Needed and letterhead are both on for this type.
    expect(within(first).getAllByText("Тийм", { selector: "dd" })).toHaveLength(2);
    expect(within(first).getByRole("link", { name: "Засах" }).getAttribute("href")).toBe(
      "/admin-app/order-templates/3/",
    );
    expect(within(first).getByRole("link", { name: "Одоогийнхыг татах" }).getAttribute("href")).toBe(
      "/api/v1/admin-order-templates/3/download?which=current",
    );
    expect(within(first).getByRole("link", { name: "Анхдагчийг татах" }).getAttribute("href")).toBe(
      "/api/v1/admin-order-templates/3/download?which=starter",
    );
    const second = (await screen.findByText("Ажлаас гарах")).closest("li") as HTMLElement;
    expect(within(second).getByText("Өөрийн файл")).toBeTruthy();
    expect(within(second).getAllByText("Үгүй", { selector: "dd" })).toHaveLength(2);
    expect(within(second).getByRole("link", { name: "Засах" }).getAttribute("href")).toBe(
      "/admin-app/order-templates/4/",
    );
    expect(urlOf(0).pathname).toBe("/api/v1/admin-order-templates");
  });

  it("opens the editor from the edit link", async () => {
    answerWith(200, LIST_ANSWER);
    renderPage();
    const first = (await screen.findByText("Ажилд авах")).closest("li") as HTMLElement;
    within(first).getByRole("link", { name: "Засах" }).click();
    expect(await screen.findByText("editor opened")).toBeTruthy();
  });

  it("shows the house 403 page when the list is refused", async () => {
    answerWith(403, { code: "forbidden", form_errors: [] });
    renderPage();
    expect(await screen.findByText("Хандах эрх байхгүй")).toBeTruthy();
  });

  it("shows the house 404 page when the list is not found", async () => {
    answerWith(404, { form_errors: [] });
    renderPage();
    expect(await screen.findByText("Хуудас олдсонгүй")).toBeTruthy();
  });

  it("at 375 px every button and link of the list is at least 44 px high", async () => {
    answerWith(200, LIST_ANSWER);
    const { container } = renderPage();
    await screen.findByText("Ажилд авах");
    for (const control of container.querySelectorAll("a, button")) {
      expect(control.className).toContain("min-h-11");
    }
  });
});
