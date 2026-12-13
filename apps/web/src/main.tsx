import { createRoot } from "react-dom/client";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-500.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/rubik-bubbles/latin-400.css";
import "./style.css";

window.addEventListener("hashchange", (event) => {
  if (
    [event.oldURL, event.newURL].some((url) =>
      new URL(url).hash.startsWith("#share/"),
    )
  )
    location.reload();
});
const screen = new URLSearchParams(location.search).get("view");
const root = createRoot(document.getElementById("root")!);
if (screen === "rankers" && !location.hash) {
  void import("./Rankers").then(({ default: Rankers }) =>
    root.render(<Rankers />),
  );
} else {
  void import("./App").then(({ default: App }) => root.render(<App />));
}
