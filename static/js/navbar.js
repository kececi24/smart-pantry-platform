document.addEventListener("DOMContentLoaded", () => {
  const burger = document.querySelector("[data-navbar-burger]");
  const menu = document.querySelector("[data-navbar-menu]");

  if (!burger || !menu) {
    return;
  }

  burger.addEventListener("click", () => {
    const isOpen = burger.classList.toggle("is-active");
    menu.classList.toggle("is-active", isOpen);
    burger.setAttribute("aria-expanded", String(isOpen));
    burger.setAttribute(
      "aria-label",
      isOpen ? "Close navigation menu" : "Open navigation menu"
    );
  });
});
