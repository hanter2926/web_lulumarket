(() => {
    const app = document.querySelector("[data-reels-app]");
    if (!app) {
        return;
    }

    const viewport = document.querySelector("[data-reels-viewport]");
    const status = document.querySelector("[data-feed-status]");
    const previousButton = document.querySelector("[data-previous-reel]");
    const nextButton = document.querySelector("[data-next-reel]");
    const feedUrl = app.dataset.feedUrl;
    let nextCursor = null;
    let isLoadingPage = false;
    let hasMore = true;
    let activeCard = null;
    let embedScriptPromise = null;

    const announce = (message) => {
        status.textContent = message;
    };

    const readJson = async (response) => {
        try {
            return await response.json();
        } catch {
            if (response.status === 500) {
                throw new Error("The Reels database is not initialized. Apply the pending Reels migration.");
            }
            throw new Error(`The Reels server returned an unexpected response (HTTP ${response.status}).`);
        }
    };

    const loadEmbedScript = () => {
        if (window.instgrm && window.instgrm.Embeds) {
            window.instgrm.Embeds.process();
            return Promise.resolve();
        }
        if (!embedScriptPromise) {
            embedScriptPromise = new Promise((resolve, reject) => {
                const script = document.createElement("script");
                script.src = "https://www.instagram.com/embed.js";
                script.async = true;
                script.onload = () => resolve();
                script.onerror = () => reject(new Error("Instagram embed script could not be loaded."));
                document.head.append(script);
            });
        }
        return embedScriptPromise.then(() => {
            if (window.instgrm && window.instgrm.Embeds) {
                window.instgrm.Embeds.process();
            }
        });
    };

    const loadEmbed = async (card) => {
        if (card.dataset.embedState) {
            return;
        }
        card.dataset.embedState = "loading";
        const mount = card.querySelector("[data-reel-embed]");
        const loading = document.createElement("p");
        loading.className = "reel-loading";
        loading.textContent = "Loading Instagram Reel…";
        mount.replaceChildren(loading);

        try {
            const response = await fetch(card.dataset.embedUrl, {
                headers: { Accept: "application/json" },
            });
            const payload = await readJson(response);
            if (!response.ok) {
                throw new Error(payload.detail || "This Reel is not available to embed.");
            }
            mount.innerHTML = payload.html;
            await loadEmbedScript();
            card.dataset.embedState = "loaded";
        } catch (error) {
            const message = document.createElement("p");
            message.className = "reel-error";
            message.textContent = error.message || "This Reel could not be displayed.";
            mount.replaceChildren(message);
            card.dataset.embedState = "failed";
        }
    };

    const makeCard = (reel) => {
        const card = document.createElement("article");
        card.className = "reel-card";
        card.dataset.reelId = String(reel.id);
        card.dataset.embedUrl = reel.embed_url;
        card.setAttribute("aria-label", "Instagram Reel");

        const mount = document.createElement("div");
        mount.className = "reel-embed";
        mount.dataset.reelEmbed = "";
        const loading = document.createElement("p");
        loading.className = "reel-loading";
        loading.textContent = "Instagram Reel ready to load";
        mount.append(loading);

        const actions = document.createElement("div");
        actions.className = "reel-card-actions";
        const note = document.createElement("p");
        note.textContent = "Playback and audio controls are provided by Instagram.";

        const link = document.createElement("a");
        link.className = "instagram-link";
        link.href = reel.permalink;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Open on Instagram";

        actions.append(note, link);
        card.append(mount, actions);
        return card;
    };

    const cards = () => Array.from(viewport.querySelectorAll(".reel-card"));

    const updateControls = () => {
        const allCards = cards();
        const activeIndex = allCards.indexOf(activeCard);
        previousButton.disabled = activeIndex <= 0;
        nextButton.disabled = activeIndex < 0 || (!hasMore && activeIndex >= allCards.length - 1);
    };

    const observer = new IntersectionObserver(
        (entries) => {
            for (const entry of entries) {
                if (!entry.isIntersecting) {
                    continue;
                }
                activeCard = entry.target;
                loadEmbed(activeCard);
                updateControls();
                if (cards().indexOf(activeCard) >= cards().length - 2) {
                    loadPage();
                }
            }
        },
        { root: viewport, threshold: 0.6 },
    );

    const loadPage = async () => {
        if (isLoadingPage || !hasMore) {
            return;
        }
        isLoadingPage = true;
        announce("Loading more Reels…");
        const url = new URL(feedUrl, window.location.origin);
        if (nextCursor) {
            url.searchParams.set("cursor", nextCursor);
        }

        try {
            const response = await fetch(url, {
                headers: { Accept: "application/json" },
            });
            const payload = await readJson(response);
            if (!response.ok) {
                throw new Error(payload.detail || "The Reels feed is temporarily unavailable.");
            }

            nextCursor = payload.next_cursor;
            hasMore = Boolean(nextCursor);
            for (const reel of payload.results) {
                const card = makeCard(reel);
                viewport.insertBefore(card, viewport.querySelector("[data-feed-sentinel]"));
                observer.observe(card);
            }
            if (!payload.results.length && !cards().length) {
                announce("No eligible public Reels are cached yet. Meta approval and an approved source are required.");
            } else {
                announce("");
            }
            updateControls();
        } catch (error) {
            announce(error.message || "The Reels feed could not be loaded.");
            hasMore = false;
            updateControls();
        } finally {
            isLoadingPage = false;
        }
    };

    const move = async (direction) => {
        const currentCards = cards();
        const currentIndex = currentCards.indexOf(activeCard);
        let target = currentCards[currentIndex + direction];
        if (!target && direction > 0 && hasMore) {
            await loadPage();
            target = cards()[currentIndex + direction];
        }
        if (target) {
            target.scrollIntoView({ behavior: "smooth", block: "start" });
        }
    };

    previousButton.addEventListener("click", () => move(-1));
    nextButton.addEventListener("click", () => move(1));
    viewport.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown") {
            event.preventDefault();
            move(1);
        } else if (event.key === "ArrowUp") {
            event.preventDefault();
            move(-1);
        }
    });

    loadPage();
})();
