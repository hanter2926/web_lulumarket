(() => {
    const root = document.querySelector("#order-notifications");
    const notificationList = document.querySelector("#order-notification-list");

    if (!root || !notificationList) {
        return;
    }

    const updatesUrl = new URL(root.dataset.updatesUrl, window.location.origin);
    let cursor = Number.parseInt(root.dataset.sinceId || "0", 10);
    let requestInProgress = false;

    function showNotification(order) {
        const card = document.createElement("article");
        card.className = "notification-card";

        const heading = document.createElement("strong");
        heading.textContent = `New order #${order.id}`;

        const table = document.createElement("span");
        table.textContent = order.table_number
            ? `Table ${order.table_number} · ${order.qr_serial}`
            : "Table not linked";

        const items = document.createElement("span");
        items.textContent = order.items
            .map((item) => `${item.name} × ${item.quantity}`)
            .join(", ");

        const total = document.createElement("span");
        total.textContent = `Total: ₹${order.total_amount}`;

        card.append(heading, table, items, total);
        notificationList.prepend(card);
    }

    async function pollForOrders() {
        if (document.hidden || requestInProgress) {
            return;
        }

        requestInProgress = true;
        updatesUrl.searchParams.set("since", String(cursor));

        try {
            const response = await fetch(updatesUrl, {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            });
            if (!response.ok) {
                throw new Error(`Order updates returned HTTP ${response.status}`);
            }

            const data = await response.json();
            if (!Array.isArray(data.orders)) {
                throw new Error("Order updates response did not include an orders list");
            }

            for (const order of data.orders) {
                if (!Number.isInteger(order.id) || !Array.isArray(order.items)) {
                    throw new Error("Order updates response contained invalid order data");
                }
                cursor = Math.max(cursor, order.id);
                showNotification(order);
            }
            if (Number.isInteger(data.latest_id)) {
                cursor = Math.max(cursor, data.latest_id);
            }
        } catch (error) {
            console.error("Could not check for new restaurant orders.", error);
        } finally {
            requestInProgress = false;
        }
    }

    pollForOrders();
    window.setInterval(pollForOrders, 5000);
})();
