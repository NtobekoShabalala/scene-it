import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/glass.css";
import { App } from "./App.tsx";
import { Rescue } from "./ui/Rescue.tsx";
import { startGlass } from "./ui/glass.ts";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
startGlass();
createRoot(root).render(
  <StrictMode>
    <Rescue><App /></Rescue>
  </StrictMode>,
);
