import { createRoot } from "react-dom/client";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-500.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/rubik-bubbles/latin-400.css";
import "./style.css";
import App from "./App";
window.addEventListener("hashchange", (event) => {
  if (
    [event.oldURL, event.newURL].some((url) =>
      new URL(url).hash.startsWith("#share/"),
    )
  )
    location.reload();
});
createRoot(document.getElementById("root")!).render(<App />);
