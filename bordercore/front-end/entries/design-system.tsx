import React from "react";
import { createRoot } from "react-dom/client";
import DesignSystemPage from "../react/design-system/DesignSystemPage";

const root = document.getElementById("design-system-root");
const config = document.getElementById("design-system-config");
if (root && config)
  createRoot(root).render(<DesignSystemPage {...JSON.parse(config.textContent || "{}")} />);
