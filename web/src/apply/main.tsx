import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../styles/app.css";
import { ApplyApp } from "./ApplyApp";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ApplyApp />
  </StrictMode>,
);
