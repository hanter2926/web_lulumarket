const navigationToggle = document.querySelector("[data-nav-toggle]");
const siteNavigation = document.querySelector("[data-site-nav]");

if (navigationToggle && siteNavigation) {
    const closeNavigation = () => {
        siteNavigation.classList.remove("is-open");
        navigationToggle.setAttribute("aria-expanded", "false");
        navigationToggle.setAttribute("aria-label", "Open navigation");
    };

    navigationToggle.addEventListener("click", () => {
        const isExpanded = navigationToggle.getAttribute("aria-expanded") === "true";

        siteNavigation.classList.toggle("is-open", !isExpanded);
        navigationToggle.setAttribute("aria-expanded", String(!isExpanded));
        navigationToggle.setAttribute(
            "aria-label",
            isExpanded ? "Open navigation" : "Close navigation",
        );
    });

    siteNavigation.addEventListener("click", (event) => {
        if (event.target instanceof Element && event.target.closest("a")) {
            closeNavigation();
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            closeNavigation();
            navigationToggle.focus();
        }
    });

    window.matchMedia("(min-width: 56rem)").addEventListener("change", (event) => {
        if (event.matches) {
            closeNavigation();
        }
    });
}
