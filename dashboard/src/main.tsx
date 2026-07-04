import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Leaflet's CSS must be imported explicitly or the map renders broken.
import "leaflet/dist/leaflet.css";
import "./styles.css";
import App from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
