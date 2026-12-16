// Settings → Install app: the browser's install prompt where available, short guidance otherwise.
import { h } from "../../core/dom.js";
import { announce } from "../../core/a11y.js";
import { installState, onInstallChange, promptInstall } from "../../core/pwa.js";

function guidance() {
  const ua = navigator.userAgent;
  if (/iPhone|iPad|iPod/i.test(ua)) return "In Safari, tap Share, then Add to Home Screen.";
  if (/Android/i.test(ua)) return "In Chrome, open the ⋮ menu and choose Add to Home screen or Install app.";
  if (/Firefox/i.test(ua)) return "Firefox on desktop can't install web apps. Use Chrome or Edge, or keep a bookmark.";
  return "In Chrome or Edge, use the install icon in the address bar, or the browser menu → Install ULTRON AI.";
}

export function installPanel() {
  const body = h("div", { class: "stack" });
  const render = (state) => {
    if (state === "installed") {
      body.replaceChildren(h("p", { class: "panel__meta" }, "ULTRON AI is installed on this device."));
      return;
    }
    const parts = [h("p", { class: "panel__meta" }, "Open ULTRON like an app, with its own window. Pages you've visited open offline; saving and AI need a connection.")];
    if (state === "available") {
      const btn = h("button", { type: "button", class: "btn btn--secondary btn--sm" }, "Install app");
      btn.addEventListener("click", async () => {
        const outcome = await promptInstall();
        if (outcome === "accepted") announce("ULTRON AI is being installed.");
      });
      parts.push(h("div", { class: "fact-form__actions" }, btn));
    } else {
      parts.push(h("p", { class: "panel__meta" }, guidance()));
    }
    body.replaceChildren(...parts);
  };
  render(installState());
  const stop = onInstallChange((s) => {
    if (!body.isConnected) {
      stop();
      return;
    }
    render(s);
  });
  return h("section", { class: "panel", "aria-labelledby": "p-install" }, h("h2", { id: "p-install" }, "Install app"), body);
}
