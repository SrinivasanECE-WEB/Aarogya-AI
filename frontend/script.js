// =======================================
// Aarogya AI - Navbar auth state & Mobile Menu
// =======================================

function getAuthToken() {
    return (
        localStorage.getItem("access_token") ||
        localStorage.getItem("token") ||
        localStorage.getItem("authToken") ||
        sessionStorage.getItem("access_token") ||
        sessionStorage.getItem("token") ||
        sessionStorage.getItem("authToken")
    );
}

function getStoredUser() {
    const rawUser = localStorage.getItem("user") || sessionStorage.getItem("user");

    if (!rawUser) {
        return null;
    }

    try {
        return JSON.parse(rawUser);
    } catch (error) {
        console.warn("Invalid stored user data.", error);
        return null;
    }
}

function clearAuthData() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("token");
    localStorage.removeItem("authToken");
    localStorage.removeItem("user");
    localStorage.removeItem("analysis");
    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("token");
    sessionStorage.removeItem("authToken");
    sessionStorage.removeItem("user");
}

function updateNavbarState() {
    const loginBtn = document.getElementById("navLoginBtn");
    const logoutBtn = document.getElementById("navLogoutBtn");
    const dashboardItem = document.getElementById("navDashboardItem");
    const welcomeMessage = document.getElementById("navWelcome");
    const token = getAuthToken();
    const user = getStoredUser();
    const isLoggedIn = Boolean(token && user);
    const name = user?.full_name || user?.name || user?.email || "User";

    if (loginBtn) {
        loginBtn.style.display = isLoggedIn ? "none" : "inline-flex";
    }

    if (logoutBtn) {
        logoutBtn.style.display = isLoggedIn ? "inline-flex" : "none";
    }

    if (dashboardItem) {
        dashboardItem.style.display = isLoggedIn ? "list-item" : "none";
    }

    if (welcomeMessage) {
        welcomeMessage.style.display = isLoggedIn ? "inline-block" : "none";
        welcomeMessage.textContent = `Welcome, ${name} 👋`;
    }

    const mobileLoginBtn = document.getElementById("mobileLoginBtn");
    const mobileLogoutBtn = document.getElementById("mobileLogoutBtn");
    const mobileDashboardLink = document.getElementById("mobileDashboardLink");
    const mobileWelcome = document.getElementById("mobileWelcome");

    if (mobileLoginBtn) mobileLoginBtn.style.display = isLoggedIn ? "none" : "inline-flex";
    if (mobileLogoutBtn) mobileLogoutBtn.style.display = isLoggedIn ? "inline-flex" : "none";
    if (mobileDashboardLink) mobileDashboardLink.style.display = isLoggedIn ? "block" : "none";
    if (mobileWelcome) {
        mobileWelcome.style.display = isLoggedIn ? "block" : "none";
        mobileWelcome.textContent = `Welcome, ${name} 👋`;
    }
}

if (document.getElementById("navLogoutBtn")) {
    document.getElementById("navLogoutBtn").addEventListener("click", function (event) {
        event.preventDefault();
        clearAuthData();
        window.location.href = "index.html";
    });
}

if (document.getElementById("mobileLogoutBtn")) {
    document.getElementById("mobileLogoutBtn").addEventListener("click", function (event) {
        event.preventDefault();
        clearAuthData();
        window.location.href = "index.html";
    });
}

if (document.getElementById("navDashboardBtn")) {
    document.getElementById("navDashboardBtn").addEventListener("click", function (event) {
        if (!getAuthToken()) {
            event.preventDefault();
            window.location.href = "login.html?redirect=dashboard.html";
            return;
        }
        window.location.href = "dashboard.html";
    });
}

// Mobile Hamburger Drawer
const mobileMenuToggle = document.getElementById("mobileMenuToggle");
const mobileDrawer = document.getElementById("mobileDrawer");

function setMobileMenuOpen(open) {
    if (!mobileMenuToggle || !mobileDrawer) return;
    mobileDrawer.classList.toggle("open", open);
    mobileMenuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    mobileDrawer.setAttribute("aria-hidden", open ? "false" : "true");
    mobileMenuToggle.innerHTML = open ? '<i data-lucide="x"></i>' : '<i data-lucide="menu"></i>';
    if (typeof lucide !== "undefined") {
        lucide.createIcons();
    }
}

if (mobileMenuToggle && mobileDrawer) {
    mobileMenuToggle.addEventListener("click", function (event) {
        event.stopPropagation();
        setMobileMenuOpen(!mobileDrawer.classList.contains("open"));
    });

    mobileDrawer.querySelectorAll("a").forEach((link) => {
        link.addEventListener("click", () => setMobileMenuOpen(false));
    });

    document.addEventListener("click", function (event) {
        if (
            mobileDrawer.classList.contains("open") &&
            !mobileDrawer.contains(event.target) &&
            !mobileMenuToggle.contains(event.target)
        ) {
            setMobileMenuOpen(false);
        }
    });

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
            setMobileMenuOpen(false);
        }
    });
}

updateNavbarState();

// =======================================
// Aarogya AI - Upload Medical Report
// =======================================

async function uploadFile() {
    const fileInput = document.getElementById("fileInput");
    const file = fileInput.files[0];

    if (!file) {
        alert("Please select a medical report.");
        return;
    }

    const token = getAuthToken();
    if (!token) {
        window.location.href = "login.html?redirect=dashboard.html%3Fview%3Dupload";
        return;
    }

    const selectedFileEl = document.getElementById("selectedFile");
    if (selectedFileEl) selectedFileEl.textContent = file.name;
    const result = document.getElementById("result");
    const formData = new FormData();
    formData.append("file", file);

    result.innerHTML = `
    <div class="result-card">
        <h2>🧠 Aarogya AI is Working...</h2>
        <br>
        <p id="loadingStep">📄 Uploading Report...</p>
    </div>
    `;

    const loadingStep = document.getElementById("loadingStep");
    setTimeout(() => { if (loadingStep) loadingStep.textContent = "🔍 Reading Medical Report..."; }, 1000);
    setTimeout(() => { if (loadingStep) loadingStep.textContent = "🧠 AI is Understanding Your Report..."; }, 2500);
    setTimeout(() => { if (loadingStep) loadingStep.textContent = "📊 Preparing Health Dashboard..."; }, 4000);

    try {
        const response = await fetch(`${API_BASE}/upload`, {
            method: "POST",
            headers: {
                Authorization: `Bearer ${token}`
            },
            body: formData
        });

        const data = await response.json();

        if (response.status === 401 || response.status === 403) {
            clearAuthData();
            window.location.href = "login.html?message=Session expired. Please login again.";
            return;
        }

        if (!response.ok || data.status === "error") {
            const card = document.createElement("div");
            card.className = "result-card";
            const heading = document.createElement("h2");
            heading.textContent = "❌ Error";
            const msg = document.createElement("p");
            msg.textContent = data?.message || data?.detail || "Unable to analyze report.";
            card.appendChild(heading);
            card.appendChild(msg);
            result.replaceChildren(card);
            return;
        }

        localStorage.setItem("analysis", JSON.stringify(data.analysis));
        setTimeout(() => {
            window.location.href = "dashboard.html?view=upload";
        }, 1200);
    } catch (error) {
        result.innerHTML = `
        <div class="result-card">
            <h2>❌ Connection Error</h2>
            <p>Unable to connect to Aarogya AI.</p>
        </div>
        `;
    }
}

// =======================================
// Aarogya AI - AI Chat
// =======================================

const chatBtn = document.getElementById("chatBtn");
if (chatBtn) {
    chatBtn.addEventListener("click", sendMessage);
}

const chatInput = document.getElementById("chatInput");
if (chatInput) {
    chatInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
            e.preventDefault();
            sendMessage();
        }
    });
}

function appendSafeChatMessage(chatBox, className, prefix, text, elementId = "") {
    if (!chatBox) return null;
    const msgEl = document.createElement("div");
    msgEl.className = className;
    if (elementId) {
        msgEl.id = elementId;
    }

    const cleanText = String(text ?? "");
    const lines = cleanText.split(/\r?\n/);
    if (prefix) {
        msgEl.appendChild(document.createTextNode(prefix));
    }
    lines.forEach((line, idx) => {
        if (idx > 0) {
            msgEl.appendChild(document.createElement("br"));
        }
        msgEl.appendChild(document.createTextNode(line));
    });

    chatBox.appendChild(msgEl);
    return msgEl;
}

async function sendMessage() {
    const input = document.getElementById("chatInput");
    const chatBox = document.getElementById("chatBox");
    if (!input || !chatBox) return;
    const question = input.value.trim();

    if (question === "") return;

    appendSafeChatMessage(chatBox, "user-message", "👤 ", question);
    input.value = "";
    appendSafeChatMessage(chatBox, "ai-message", "🤖 ", "Thinking...", "typing");
    chatBox.scrollTop = chatBox.scrollHeight;

    try {
        const response = await fetch(`${API_BASE}/chat`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                Authorization: `Bearer ${getAuthToken()}`
            },
            body: JSON.stringify({ question })
        });

        const data = await response.json();
        const typing = document.getElementById("typing");
        if (typing) typing.remove();

        const answerText =
            data && typeof data.answer === "string" && data.answer.trim()
                ? data.answer.replace(/\*\*/g, "")
                : data?.detail || data?.message || "Unable to generate a response right now.";

        appendSafeChatMessage(chatBox, "ai-message", "🤖 ", answerText);
        chatBox.scrollTop = chatBox.scrollHeight;
    } catch (error) {
        const typing = document.getElementById("typing");
        if (typing) typing.remove();
        appendSafeChatMessage(chatBox, "ai-message", "❌ ", "Unable to connect to Aarogya AI.");
        chatBox.scrollTop = chatBox.scrollHeight;
    }
}

const fileInput = document.getElementById("fileInput");
if (fileInput) {
    fileInput.addEventListener("change", function () {
        const selectedFileEl = document.getElementById("selectedFile");
        if (this.files.length > 0 && selectedFileEl) {
            selectedFileEl.textContent = this.files[0].name;
        }
    });
}
