// =======================================
// Aarogya AI — Configuration
// =======================================

const API_BASE = (() => {
    // 1. Explicit window global variable (can be injected via deployment environment / index.html)
    if (window.AAROGYA_API_BASE && window.AAROGYA_API_BASE.trim() !== "") {
        return window.AAROGYA_API_BASE.trim().replace(/\/+$/, "");
    }

    // 2. HTML Meta tag: <meta name="aarogya-api-base" content="...">
    const metaTag = document.querySelector('meta[name="aarogya-api-base"]');
    if (metaTag && metaTag.content && metaTag.content.trim() !== "") {
        return metaTag.content.trim().replace(/\/+$/, "");
    }

    // 3. LocalStorage override (convenient for testing custom backends without code edits)
    const storedBase = localStorage.getItem("AAROGYA_API_BASE");
    if (storedBase && storedBase.trim() !== "") {
        return storedBase.trim().replace(/\/+$/, "");
    }

    const hostname = window.location.hostname;
    const port = window.location.port;
    const protocol = window.location.protocol;

    // 4. If opened directly as a local file (file://)
    if (protocol === "file:") {
        return "http://127.0.0.1:8000";
    }

    // 5. If local development (e.g. Live Server on port 5500, or backend on 8000)
    if (hostname === "localhost" || hostname === "127.0.0.1") {
        if (port === "8000") {
            return ""; // same origin
        }
        return `http://${hostname}:8000`;
    }

    // 6. Deployed environment (Render, Railway, VPS, same-origin host)
    return window.location.origin;
})();
