// Accessibility helpers: polite announcements and focus management on view changes.

let region = null;

function liveRegion() {
  if (!region) {
    region = document.createElement("div");
    region.className = "visually-hidden";
    region.setAttribute("role", "status");
    region.setAttribute("aria-live", "polite");
    document.body.append(region);
  }
  return region;
}

export function announce(message) {
  const el = liveRegion();
  el.textContent = "";
  // Re-set on next frame so repeated identical messages are still announced.
  requestAnimationFrame(() => {
    el.textContent = message;
  });
}

/** Move focus to the view's main heading so screen readers hear the new page. */
export function focusHeading(container) {
  const heading = container.querySelector("h1");
  if (heading) {
    heading.setAttribute("tabindex", "-1");
    heading.focus({ preventScroll: false });
  }
}
