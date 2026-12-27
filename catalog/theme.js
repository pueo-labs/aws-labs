// A presentation choice only. Never read or write credentials or lab state.
(() => {
  const key = "aws-labs-theme";
  const media = window.matchMedia?.("(prefers-color-scheme: dark)");
  const valid = value => ["system", "light", "dark"].includes(value);
  const root = document.documentElement;
  let choice = "system";
  let volatile = false;

  function render() {
    const dark = choice === "dark" || (choice === "system" && media?.matches);
    root.dataset.theme = dark ? "dark" : "light";
    document.querySelectorAll("[data-theme-choice]").forEach(button => {
      const selected = button.dataset.themeChoice === choice;
      button.classList.toggle("active", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  }

  function restore() {
    if (!volatile) {
      try {
        const stored = localStorage.getItem(key);
        choice = valid(stored) ? stored : "system";
      } catch {
        volatile = true;
      }
    }
    render();
  }

  function select(value) {
    if (!valid(value)) return;
    choice = value;
    try {
      localStorage.setItem(key, value);
      volatile = false;
    } catch {
      volatile = true;
    }
    render();
  }

  const query = new URLSearchParams(location.search).get("theme");
  if (valid(query)) select(query);
  else restore();

  // Resolve the palette in the head before painting. Wire controls once parsed.
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-choice]").forEach(button => {
      button.addEventListener("click", () => select(button.dataset.themeChoice));
    });
    render();
  });
  media?.addEventListener("change", render);
  window.addEventListener("pageshow", event => {
    if (event.persisted) restore();
  });
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) restore();
  });
})();
