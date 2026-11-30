document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-confirm-form]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirmMessage)) {
                event.preventDefault();
            }
        });
    });

    const printButton = document.querySelector("[data-print-qr]");
    if (printButton) {
        printButton.addEventListener("click", () => window.print());
    }
});
