/*
 * Small UI behaviours on top of HTMX. Everything is delegated on document, so content swapped in by HTMX works
 * without re-initialisation.
 *
 *   [data-open-menu]               opens the side menu (#menu)
 *   [data-close-dialog]            closes the dialog it is in
 *   #sheet-body                    content loaded here opens the bottom sheet; HX-Trigger "closeSheet" closes it
 *   HX-Trigger "toast"             shows a short message
 *   details[data-dropdown]         small dropdown menus that close on outside click
 *   [data-accordion]               collapsible sections, state remembered per key
 *   .swipe-row > .swipe-content    swipe right to reveal a delete confirmation
 *   form[data-submit-on-blur]      inline editors that save when the input loses focus
 *   [data-back]                    goes back in history when the previous page was ours
 *   focus / X-App-Version          reloads the page after a deploy raised the version (see base.htmx)
 */
(function () {
    "use strict";

    // Time zone: the server uses this cookie to know what "today" is for this person.
    try {
        const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
        const hadCookie = document.cookie.split("; ").some((c) => c.startsWith("tz="));
        const current = (document.cookie.split("; ").find((c) => c.startsWith("tz=")) || "").slice(3);
        if (zone && decodeURIComponent(current) !== zone) {
            document.cookie = "tz=" + encodeURIComponent(zone) + "; path=/; max-age=31536000; samesite=lax";
            if (!hadCookie && zone !== "UTC") {
                window.location.reload();
            }
        }
    } catch (error) { /* no time zone support, the server falls back to UTC */ }

    // On-screen keyboard. Chrome resizes the page for it (see the viewport meta tag), but Safari lays the keyboard
    // over the page and only shrinks the visual viewport. Expose the visible height and the space below it, so the
    // bottom sheet can stay above the keyboard (see dialog.sheet in input.css).
    (function trackKeyboard() {
        const viewport = window.visualViewport;
        if (!viewport) { return; }
        const root = document.documentElement;
        function update() {
            if (Math.abs(viewport.scale - 1) > 0.01) {
                // Pinch zoomed: the visual viewport is smaller because of the zoom, not because of a keyboard
                root.style.removeProperty("--keyboard-inset");
                root.style.removeProperty("--viewport-height");
                return;
            }
            const inset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
            root.style.setProperty("--keyboard-inset", Math.round(inset) + "px");
            root.style.setProperty("--viewport-height", Math.round(viewport.height) + "px");
        }
        viewport.addEventListener("resize", update);
        viewport.addEventListener("scroll", update);
        update();
    })();

    const sheet = () => document.getElementById("sheet");
    const sheetBody = () => document.getElementById("sheet-body");

    function openSheet() {
        const dialog = sheet();
        if (dialog && !dialog.open) {
            dialog.showModal();
        }
        const focus = sheetBody().querySelector("[autofocus]");
        if (focus) {
            focus.focus();
            if (focus.select) { focus.select(); }
        }
    }

    function closeSheet() {
        const dialog = sheet();
        if (dialog && dialog.open) {
            dialog.close();
        }
    }

    // Dialogs
    document.addEventListener("click", (event) => {
        if (event.target.closest("[data-open-menu]")) {
            const menu = document.getElementById("menu");
            if (menu) { menu.showModal(); }
            return;
        }
        const closer = event.target.closest("[data-close-dialog]");
        if (closer) {
            const dialog = closer.closest("dialog");
            if (dialog) { dialog.close(); }
            return;
        }
        // A click on the dialog element itself is a click on its backdrop
        if (event.target instanceof HTMLDialogElement) {
            const rect = event.target.getBoundingClientRect();
            const inside = event.clientX >= rect.left && event.clientX <= rect.right &&
                event.clientY >= rect.top && event.clientY <= rect.bottom;
            if (!inside) { event.target.close(); }
        }
    });

    document.addEventListener("close", (event) => {
        if (event.target === sheet()) {
            // Clear after the dialog is gone, so stale forms never flash when it opens again
            setTimeout(() => { if (!sheet().open) { sheetBody().innerHTML = ""; } }, 50);
        }
    }, true);

    document.addEventListener("htmx:afterSwap", (event) => {
        if (event.detail.target && event.detail.target.id === "sheet-body") {
            openSheet();
        }
    });

    document.addEventListener("closeSheet", closeSheet);

    // Toasts
    function toast(message) {
        const container = document.getElementById("toasts");
        if (!container || !message) { return; }
        const element = document.createElement("div");
        element.className = "pointer-events-auto rounded-full bg-brand-900/90 px-4 py-2 text-sm font-medium " +
            "text-white shadow-lg transition-opacity duration-300";
        element.textContent = message;
        container.appendChild(element);
        setTimeout(() => { element.style.opacity = "0"; }, 2600);
        setTimeout(() => { element.remove(); }, 3000);
    }

    document.addEventListener("toast", (event) => {
        toast(event.detail && (event.detail.value || event.detail.message));
    });

    document.addEventListener("htmx:responseError", (event) => {
        const status = event.detail.xhr ? event.detail.xhr.status : "";
        toast(status === 403 ? "Not allowed, try reloading the page" : "Something went wrong, please try again");
    });

    document.addEventListener("htmx:sendError", () => { toast("No connection, please try again"); });

    // Dropdowns
    document.addEventListener("toggle", (event) => {
        const details = event.target;
        if (details.matches && details.matches("details[data-dropdown]") && details.open) {
            document.querySelectorAll("details[data-dropdown][open]").forEach((other) => {
                if (other !== details) { other.open = false; }
            });
        }
    }, true);

    document.addEventListener("click", (event) => {
        document.querySelectorAll("details[data-dropdown][open]").forEach((details) => {
            const inMenu = event.target.closest("[data-dropdown-menu]");
            if (!details.contains(event.target) || (inMenu && details.contains(inMenu))) {
                details.open = false;
            }
        });
    });

    // Accordions
    function storageGet(key) {
        try { return window.localStorage.getItem(key); } catch (error) { return null; }
    }

    function storageSet(key, value) {
        try { window.localStorage.setItem(key, value); } catch (error) { /* private mode */ }
    }

    function applyAccordion(accordion, open) {
        const panel = accordion.querySelector("[data-accordion-panel]");
        const toggle = accordion.querySelector("[data-accordion-toggle]");
        if (panel) { panel.hidden = !open; }
        if (toggle) {
            toggle.setAttribute("aria-expanded", open ? "true" : "false");
            const chevron = toggle.querySelector("[data-accordion-chevron]");
            if (chevron) { chevron.classList.toggle("-rotate-90", !open); }
        }
    }

    function restoreAccordions(root) {
        const accordions = Array.from(root.querySelectorAll("[data-accordion]"));
        if (root.matches && root.matches("[data-accordion]")) {
            accordions.push(root);  // an accordion that was swapped in as a whole
        }
        accordions.forEach((accordion) => {
            const key = "accordion:" + accordion.dataset.accordion;
            applyAccordion(accordion, storageGet(key) !== "closed");
        });
    }

    document.addEventListener("click", (event) => {
        const toggle = event.target.closest("[data-accordion-toggle]");
        if (!toggle) { return; }
        const accordion = toggle.closest("[data-accordion]");
        const open = toggle.getAttribute("aria-expanded") !== "true";
        applyAccordion(accordion, open);
        storageSet("accordion:" + accordion.dataset.accordion, open ? "open" : "closed");
    });

    // Swipe right to delete
    let swipe = null;
    let suppressClickUntil = 0;

    document.addEventListener("click", (event) => {
        if (Date.now() < suppressClickUntil && event.target.closest(".swipe-row > .swipe-content")) {
            event.preventDefault();
            event.stopPropagation();
        }
    }, true);

    function resetSwipe(row) {
        row.classList.remove("is-open", "is-dragging");
        const content = row.querySelector(":scope > .swipe-content");
        if (content) { content.style.transform = ""; }
    }

    function openSwipe(row) {
        document.querySelectorAll(".swipe-row.is-open").forEach((other) => {
            if (other !== row) { resetSwipe(other); }
        });
        row.classList.add("is-open");
        row.classList.remove("is-dragging");
        row.querySelector(":scope > .swipe-content").style.transform = "translateX(100%)";
    }

    document.addEventListener("pointerdown", (event) => {
        const content = event.target.closest(".swipe-row > .swipe-content");
        // Links may start a swipe (the food title is one), buttons and inputs may not
        if (!content || event.button !== 0 || event.target.closest("button, input, select, textarea, form")) {
            return;
        }
        swipe = { row: content.parentElement, content, x: event.clientX, y: event.clientY, dx: 0,
            active: false, pointer: event.pointerId };
    });

    document.addEventListener("pointermove", (event) => {
        if (!swipe || event.pointerId !== swipe.pointer) { return; }
        const dx = event.clientX - swipe.x;
        const dy = event.clientY - swipe.y;
        if (!swipe.active) {
            if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { swipe = null; return; }
            if (dx > 10 && dx > Math.abs(dy)) {
                swipe.active = true;
                swipe.row.classList.add("is-dragging");
                try { swipe.content.setPointerCapture(event.pointerId); } catch (error) { /* already released */ }
            } else {
                return;
            }
        }
        swipe.dx = Math.max(0, dx);
        swipe.content.style.transform = "translateX(" + swipe.dx + "px)";
    });

    function endSwipe(event) {
        if (!swipe || event.pointerId !== swipe.pointer) { return; }
        const { row, dx, active } = swipe;
        swipe = null;
        if (!active) { return; }
        suppressClickUntil = Date.now() + 400;  // the click that ends a swipe should not follow a link
        if (dx > row.offsetWidth * 0.3) {
            openSwipe(row);
        } else {
            resetSwipe(row);
        }
    }

    document.addEventListener("pointerup", endSwipe);
    document.addEventListener("pointercancel", endSwipe);

    document.addEventListener("click", (event) => {
        const cancel = event.target.closest("[data-swipe-cancel]");
        if (cancel) {
            resetSwipe(cancel.closest(".swipe-row"));
        }
    });

    // Verify buttons are only enabled when every nutrient field of their form has a value
    function updateVerifyButtons(form) {
        if (!form) { return; }
        const buttons = form.querySelectorAll("[data-verify-button]");
        if (!buttons.length) { return; }
        const inputs = Array.from(form.querySelectorAll("[data-nutrient-input]"));
        const complete = inputs.length > 0 && inputs.every((input) => input.value.trim() !== "");
        buttons.forEach((button) => {
            button.disabled = !complete;
            button.title = complete ? "" : "Fill in all values to verify";
        });
    }

    document.addEventListener("input", (event) => {
        if (event.target.matches && event.target.matches("[data-nutrient-input]")) {
            updateVerifyButtons(event.target.closest("form"));
        }
    });

    // Inline editors save on blur; Enter submits as usual
    document.addEventListener("focusout", (event) => {
        const form = event.target.closest && event.target.closest("form[data-submit-on-blur]");
        if (form && !form.dataset.submitting) {
            form.dataset.submitting = "1";
            form.requestSubmit();
        }
    });

    document.addEventListener("submit", (event) => {
        const form = event.target;
        if (form.matches("form[data-submit-on-blur]")) {
            form.dataset.submitting = "1";
        }
    }, true);

    // Back buttons. Captured on document, so this runs before HTMX follows the (boosted) link itself.
    document.addEventListener("click", (event) => {
        const back = event.target.closest("[data-back]");
        if (!back) { return; }
        // HTMX marks the history entries it pushes, so then the previous entry is one of our pages
        if (window.history.state && window.history.state.htmx) {
            event.preventDefault();
            event.stopPropagation();
            window.history.back();
        }
    }, true);

    // Restore UI state on page load and whenever HTMX inserts new content
    function restore(root) {
        restoreAccordions(root);
        // Also when only the nutrient fields were swapped, like after an estimate
        const form = root.closest ? root.closest("form") : null;
        if (form) { updateVerifyButtons(form); }
        root.querySelectorAll("form").forEach(updateVerifyButtons);
    }

    document.addEventListener("htmx:load", (event) => { restore(event.detail.elt); });
    document.addEventListener("DOMContentLoaded", () => { restore(document); });

    // New versions. The page was rendered by window.foopp.version; after a deploy it would keep its old stylesheet
    // and scripts, which may miss what the new pages use. Reload once per new version: if the page still has the
    // old version after that (a cache in between), it stays as it is rather than reloading on every focus.
    function reloadFor(version, url) {
        if (!version || !window.foopp || version === window.foopp.version) { return false; }
        if (storageGet("foopp:reloaded-for") === version) { return false; }
        if (!window.foopp.recover("version " + window.foopp.version + " is now " + version, url)) { return false; }
        storageSet("foopp:reloaded-for", version);
        return true;
    }

    let lastVersionCheck = 0;

    function checkVersion() {
        if (document.visibilityState !== "visible" || Date.now() - lastVersionCheck < 5000) { return; }
        lastVersionCheck = Date.now();
        fetch("/version/", { cache: "no-store", credentials: "same-origin" })
            .then((response) => (response.ok ? response.json() : null))
            .then((data) => {
                if (!data) { return; }
                // Not while something is being typed in a sheet; the next focus checks again
                const sheetOpen = sheet() && sheet().open;
                if (!sheetOpen) { reloadFor(data.version); }
            })
            .catch(() => { /* offline: check again on the next focus */ });
    }

    window.addEventListener("focus", checkVersion);
    document.addEventListener("visibilitychange", checkVersion);
    window.addEventListener("pageshow", (event) => { if (event.persisted) { checkVersion(); } });

    // Every response says which version answered. A new page from a newer version is loaded as a whole instead of
    // swapped in, so it gets the stylesheet and scripts that belong to it.
    document.addEventListener("htmx:beforeSwap", (event) => {
        const { xhr, requestConfig, target } = event.detail;
        const version = xhr && xhr.getResponseHeader("X-App-Version");
        const isPage = requestConfig && requestConfig.verb === "get" && target && target.id === "page";
        if (isPage && reloadFor(version, xhr.responseURL || requestConfig.path)) {
            event.detail.shouldSwap = false;
        }
    });

    // Read by the recovery script in base.htmx: everything above ran without errors
    if (window.foopp) { window.foopp.ready = true; }
})();
