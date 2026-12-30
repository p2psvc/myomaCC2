(() => {
  const root = document.documentElement;
  const toggle = document.querySelector("[data-theme-toggle]");

  function syncButton() {
    const isDark = root.dataset.theme === "dark";
    toggle.textContent = isDark ? "Light mode" : "Dark mode";
    toggle.setAttribute("aria-label", `Switch to ${isDark ? "light" : "dark"} mode`);
    toggle.setAttribute("aria-pressed", String(isDark));
  }

  syncButton();
  toggle.addEventListener("click", () => {
    const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = nextTheme;
    localStorage.setItem("myoma-clinic-theme", nextTheme);
    syncButton();
  });
})();
