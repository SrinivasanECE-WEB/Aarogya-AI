// =======================================
// Aarogya AI — Modern Dashboard Engine
// =======================================

const input = document.getElementById("messageInput");
const sendChatBtn = document.getElementById("sendChatBtn");
const chat = document.getElementById("chatMessages");
const uploadBtn = document.getElementById("uploadBtn");
const topUploadBtn = document.getElementById("topUploadBtn");
const fileInput = document.getElementById("fileInput");
const logoutBtn = document.getElementById("logoutBtn");
const uploadProgressCard = document.getElementById("uploadProgressCard");
const uploadProgressFill = document.getElementById("uploadProgressFill");
const uploadProgressLabel = document.getElementById("uploadProgressLabel");
const uploadProgressIcon = document.getElementById("uploadProgressIcon");
const uploadProgressSteps = document.getElementById("uploadProgressSteps");
const dashboardGrid = document.getElementById("dashboardGrid");
const translationPreview = document.getElementById("translationPreview");
const applyTranslationBtn = document.getElementById("applyTranslationBtn");
const downloadStatus = document.getElementById("downloadStatus");
const downloadPdfBtn = document.getElementById("downloadPdfBtn");
const printReportBtn = document.getElementById("printReportBtn");
const settingsProfileName = document.getElementById("settingsProfileName");
const settingsProfileEmail = document.getElementById("settingsProfileEmail");
const settingsReportCount = document.getElementById("settingsReportCount");
const historyListEl = document.getElementById("historyList");
const historyCountBadge = document.getElementById("historyCountBadge");

// In-memory state for active report and translations
let translationCache = {};
let currentActiveAnalysis = null;
let currentReportId = null;
let userReportsList = [];

// =======================================
// Authentication & Session
// =======================================

function getAuthToken() {
    return (
        localStorage.getItem("access_token") ||
        localStorage.getItem("token") ||
        sessionStorage.getItem("access_token") ||
        sessionStorage.getItem("token")
    );
}

function getAuthSession() {
    const token = getAuthToken();
    const rawUser = localStorage.getItem("user") || sessionStorage.getItem("user");
    let user = null;

    if (rawUser) {
        try {
            user = JSON.parse(rawUser);
        } catch (error) {
            console.warn("Stored user data was invalid.", error);
            user = null;
        }
    }

    return { token, user };
}

function clearAuthSession() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("token");
    localStorage.removeItem("authToken");
    localStorage.removeItem("user");
    localStorage.removeItem("analysis");
    sessionStorage.clear();
}

function redirectToLogin(message = "Session expired. Please login again.") {
    const params = new URLSearchParams();
    params.set("message", message);
    window.location.href = `login.html?${params.toString()}`;
}

function requireAuth() {
    const { token } = getAuthSession();
    if (!token) {
        redirectToLogin("Session expired. Please login again.");
        return false;
    }
    return true;
}

function getAuthHeaders(extraHeaders = {}) {
    const token = getAuthToken();
    return {
        ...extraHeaders,
        ...(token ? { Authorization: `Bearer ${token}` } : {})
    };
}

async function authenticatedFetch(endpoint, options = {}) {
    const url = endpoint.startsWith("http") ? endpoint : `${API_BASE}${endpoint}`;
    const response = await fetch(url, {
        ...options,
        headers: getAuthHeaders(options.headers || {})
    });

    if (response.status === 401 || response.status === 403) {
        clearAuthSession();
        redirectToLogin("Session expired. Please login again.");
        throw new Error("Session expired");
    }

    return response;
}

if (!requireAuth()) {
    throw new Error("Authentication required");
}

// =======================================
// Theme & UI Helpers
// =======================================

function applyTheme(theme) {
    const selectedTheme = theme === "dark" ? "dark" : "light";
    document.body.classList.toggle("dark-mode", selectedTheme === "dark");
    localStorage.setItem("dashboardTheme", selectedTheme);
    document.querySelectorAll(".themeOption").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-theme") === selectedTheme);
    });
}

function initTheme() {
    const storedTheme = localStorage.getItem("dashboardTheme") || "light";
    applyTheme(storedTheme);
}

function updateText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
}

function escapeHtml(text) {
    return String(text ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function getHealthLabel(score) {
    if (score >= 85) return "Excellent";
    if (score >= 70) return "Good";
    if (score >= 50) return "Fair";
    return "Needs Attention";
}

function getRiskText(riskLevel) {
    if (!riskLevel) return "Moderate Risk";
    return riskLevel.toLowerCase().includes("risk") ? riskLevel : `${riskLevel} Risk`;
}

function getStoredAnalysis() {
    if (currentActiveAnalysis) return currentActiveAnalysis;
    const raw = localStorage.getItem("analysis");
    if (!raw) return null;
    try {
        currentActiveAnalysis = JSON.parse(raw);
        return currentActiveAnalysis;
    } catch (e) {
        return null;
    }
}

function resetTranslationCache() {
    translationCache = {};
}

function updateUserProfileDisplay(user, reportCount = null) {
    const name = user?.full_name || "Patient";
    updateText("welcomeMessage", `Welcome back, ${name} 👋`);
    if (settingsProfileName) settingsProfileName.textContent = name;
    if (settingsProfileEmail) settingsProfileEmail.textContent = user?.email || "-";
    if (reportCount !== null && settingsReportCount) {
        settingsReportCount.textContent = String(reportCount);
    }
    const welcomeBubble = document.getElementById("chatWelcomeBubble");
    if (welcomeBubble) {
        welcomeBubble.textContent = currentActiveAnalysis
            ? `👋 Hello ${name}! I have analyzed your medical report. Ask me anything about your results.`
            : `👋 Hello ${name}! Upload a medical report to get started, or ask me a general health question.`;
    }
}

// =======================================
// Render Dashboard Analysis
// =======================================

function renderDashboardAnalysis(analysis) {
    if (!analysis) {
        renderEmptyState();
        return;
    }

    currentActiveAnalysis = analysis;

    const reportType = analysis.report_type || "Medical Report";
    const cardTitle = document.querySelector(".healthScore h3");
    if (cardTitle) {
        cardTitle.textContent = `${reportType} Overview`;
    }

    const score = Number(analysis.health_score ?? 75);
    const riskLevel = analysis.risk_level || "Moderate";
    const scoreLabel = getHealthLabel(score);
    const riskText = getRiskText(riskLevel);

    updateText("healthScoreValue", Number.isFinite(score) ? score : "--");
    updateText("healthScoreLabel", scoreLabel);
    updateText("riskBadge", riskText);

    const badge = document.getElementById("riskBadge");
    if (badge) {
        badge.className = "riskBadge";
        const rLower = riskLevel.toLowerCase();
        if (rLower.includes("low") || rLower.includes("குறை") || rLower.includes("कम")) {
            badge.classList.add("risk-low");
        } else if (rLower.includes("high") || rLower.includes("அதிக") || rLower.includes("उच्च")) {
            badge.classList.add("risk-high");
        } else {
            badge.classList.add("risk-mod");
        }
    }

    const summaryItems = Array.isArray(analysis.summary) ? analysis.summary : [];
    const leadSummary = summaryItems[0] || "Your medical report has been analyzed successfully.";
    updateText("healthScoreText", leadSummary);

    updateUserProfileDisplay(getAuthSession().user);

    // AI Summary List
    const summaryList = document.getElementById("summaryList");
    if (summaryList) {
        summaryList.innerHTML = "";
        summaryItems.forEach((item) => {
            const div = document.createElement("div");
            div.className = "summaryItem";
            div.textContent = item;
            summaryList.appendChild(div);
        });
        if (analysis.disclaimer) {
            const disc = document.createElement("div");
            disc.className = "summaryItem";
            disc.style.fontSize = "12px";
            disc.style.opacity = "0.8";
            disc.textContent = `ℹ️ ${analysis.disclaimer}`;
            summaryList.appendChild(disc);
        }
    }

    // Parameters List
    const parametersList = document.getElementById("parametersList");
    if (parametersList) {
        parametersList.innerHTML = "";
        const parameters = Array.isArray(analysis.parameters) ? analysis.parameters : [];
        parameters.forEach((param) => {
            const row = document.createElement("div");
            row.className = "parameter";

            const name = document.createElement("span");
            name.textContent = param.name || "Finding";

            const status = document.createElement("span");
            const st = (param.status || "Normal").toLowerCase();
            if (st.includes("high") || st.includes("critical") || st.includes("abnormal") || st.includes("elevated")) {
                status.className = "danger";
            } else if (st.includes("low") || st.includes("defic") || st.includes("borderline") || st.includes("review")) {
                status.className = "warning";
            } else {
                status.className = "good";
            }
            status.textContent = param.status || "Normal";

            row.appendChild(name);
            row.appendChild(status);
            parametersList.appendChild(row);
        });
    }

    // Recommendations List
    const recommendationsList = document.getElementById("recommendationsList");
    if (recommendationsList) {
        recommendationsList.innerHTML = "";
        const recommendations = Array.isArray(analysis.recommendations) ? analysis.recommendations : [];
        recommendations.forEach((rec) => {
            const li = document.createElement("li");
            li.textContent = rec;
            recommendationsList.appendChild(li);
        });
    }

    if (typeof lucide !== "undefined") {
        lucide.createIcons();
    }
}

function renderEmptyState() {
    currentActiveAnalysis = null;
    currentReportId = null;

    const cardTitle = document.querySelector(".healthScore h3");
    if (cardTitle) cardTitle.textContent = "Health Score";

    updateUserProfileDisplay(getAuthSession().user);
    updateText("healthScoreValue", "--");
    updateText("healthScoreLabel", "No Report Analyzed");
    updateText("riskBadge", "Awaiting Upload");
    const badge = document.getElementById("riskBadge");
    if (badge) badge.className = "riskBadge";

    updateText(
        "healthScoreText",
        "Click 'Analyze New Report' in the sidebar or upload a medical PDF/image to get instant AI-powered health insights."
    );

    const summaryList = document.getElementById("summaryList");
    if (summaryList) {
        summaryList.innerHTML = `
            <div class="summaryItem" style="opacity: 0.7;">
                📄 Upload your lab test, blood report, MRI, or prescription to view instant AI summaries.
            </div>
            <div class="summaryItem" style="opacity: 0.7;">
                🔍 Our AI extracts key findings and explains medical terminology in plain language.
            </div>
        `;
    }

    const parametersList = document.getElementById("parametersList");
    if (parametersList) {
        parametersList.innerHTML = `
            <div class="parameter" style="opacity:0.7;">
                <span>Parameters awaiting report</span>
                <span class="good">Pending</span>
            </div>
        `;
    }

    const recommendationsList = document.getElementById("recommendationsList");
    if (recommendationsList) {
        recommendationsList.innerHTML = `
            <li style="opacity:0.7;">Upload a medical report to receive tailored lifestyle recommendations.</li>
            <li style="opacity:0.7;">Consult your doctor for any urgent symptoms or health questions.</li>
        `;
    }
}

// =======================================
// Report History & Management
// =======================================

function renderHistoryPanel(reports) {
    userReportsList = Array.isArray(reports) ? reports : [];
    if (historyCountBadge) {
        historyCountBadge.textContent = `${userReportsList.length} ${userReportsList.length === 1 ? "Report" : "Reports"}`;
    }
    if (settingsReportCount) {
        settingsReportCount.textContent = String(userReportsList.length);
    }

    if (!historyListEl) return;

    if (!userReportsList.length) {
        historyListEl.innerHTML = `<p style="opacity:0.7; margin-top:12px;">No saved reports yet. Upload your first medical report to build your health history.</p>`;
        return;
    }

    historyListEl.innerHTML = "";
    userReportsList.forEach((rep) => {
        const item = document.createElement("div");
        item.className = "historyItem";

        const meta = document.createElement("div");
        meta.className = "historyMeta";

        const title = document.createElement("h4");
        title.textContent = `${rep.report_type || "Medical Report"} — ${rep.filename}`;

        const sub = document.createElement("p");
        const dateStr = rep.created_at ? new Date(rep.created_at).toLocaleString() : "Saved";
        sub.textContent = `Score: ${rep.health_score ?? "--"} | Risk: ${rep.risk_level || "Moderate"} | ${dateStr}`;

        meta.appendChild(title);
        meta.appendChild(sub);

        const actions = document.createElement("div");
        actions.className = "historyActions";

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "historyBtn";
        viewBtn.textContent = "Open Report";
        viewBtn.addEventListener("click", () => loadReportById(rep.id));

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "historyBtn historyDeleteBtn";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", () => deleteReportById(rep.id));

        actions.appendChild(viewBtn);
        actions.appendChild(delBtn);

        item.appendChild(meta);
        item.appendChild(actions);
        historyListEl.appendChild(item);
    });
}

async function fetchReportsHistory() {
    try {
        const res = await authenticatedFetch("/reports");
        const data = await res.json();
        if (res.ok && data.status === "success") {
            renderHistoryPanel(data.reports);
        }
    } catch (err) {
        console.warn("Unable to load report history:", err);
    }
}

async function loadReportById(reportId) {
    try {
        const res = await authenticatedFetch(`/reports/${reportId}`);
        const data = await res.json();
        if (res.ok && data.status === "success" && data.report?.analysis) {
            currentReportId = data.report.id;
            resetTranslationCache();
            localStorage.setItem("analysis", JSON.stringify(data.report.analysis));
            renderDashboardAnalysis(data.report.analysis);
            switchView("dashboard");
        } else {
            alert(data.detail || "Unable to open report.");
        }
    } catch (err) {
        alert(err.message || "Error loading report.");
    }
}

async function deleteReportById(reportId) {
    if (!confirm("Delete this report from your history? This cannot be undone.")) return;
    try {
        const res = await authenticatedFetch(`/reports/${reportId}`, { method: "DELETE" });
        const data = await res.json();
        if (res.ok && data.status === "success") {
            if (currentReportId === reportId) {
                localStorage.removeItem("analysis");
                resetTranslationCache();
                await loadInitialDashboardData();
            } else {
                await fetchReportsHistory();
            }
        } else {
            alert(data.detail || "Failed to delete report.");
        }
    } catch (err) {
        alert(err.message || "Failed to delete report.");
    }
}

// =======================================
// Initial Load: Fetch from DB
// =======================================

async function loadInitialDashboardData() {
    const currentUser = getAuthSession().user;
    updateUserProfileDisplay(currentUser);

    try {
        const response = await authenticatedFetch("/dashboard");
        const data = await response.json();

        if (data.status === "success") {
            if (data.user) {
                localStorage.setItem("user", JSON.stringify(data.user));
                sessionStorage.setItem("user", JSON.stringify(data.user));
            }
            updateUserProfileDisplay(data.user || currentUser, data.report_count ?? 0);
            renderHistoryPanel(data.reports || []);

            if (data.latest_report?.analysis) {
                currentReportId = data.latest_report.id || null;
                resetTranslationCache();
                localStorage.setItem("analysis", JSON.stringify(data.latest_report.analysis));
                renderDashboardAnalysis(data.latest_report.analysis);
            } else {
                localStorage.removeItem("analysis");
                resetTranslationCache();
                renderEmptyState();
            }
            return;
        }
    } catch (err) {
        console.warn("Could not fetch remote dashboard, trying local cache:", err);
    }

    const localAnalysis = getStoredAnalysis();
    if (localAnalysis) {
        renderDashboardAnalysis(localAnalysis);
    } else {
        renderEmptyState();
    }
}

// =======================================
// Chat Interface
// =======================================

function addUserMessage(message) {
    if (!chat) return;
    const wrapper = document.createElement("div");
    wrapper.className = "userMessage";
    wrapper.innerHTML = `
        <div class="userBubble">${escapeHtml(message)}</div>
        <div class="userAvatar"><i data-lucide="user"></i></div>
    `;
    chat.appendChild(wrapper);
    if (typeof lucide !== "undefined") lucide.createIcons();
    chat.scrollTop = chat.scrollHeight;
}

function addBotTyping() {
    if (!chat) return;
    const typing = document.createElement("div");
    typing.className = "typingBubble";
    typing.id = "typingBubble";
    typing.innerHTML = `<span></span><span></span><span></span>`;
    chat.appendChild(typing);
    chat.scrollTop = chat.scrollHeight;
}

function removeTyping() {
    const typing = document.getElementById("typingBubble");
    if (typing) typing.remove();
}

function formatBotMessage(text) {
    if (!text) return "<p>I'm here to help.</p>";
    const safe = escapeHtml(text);
    return safe
        .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
        .replace(/^(?:[-*•])\s+(.*)$/gm, "<li>$1</li>")
        .replace(/(<li>[\s\S]*<\/li>)/, "<ul>$1</ul>")
        .replace(/\n\n/g, "</p><p>")
        .replace(/\n/g, "<br>");
}

function addBotMessage(message) {
    if (!chat) return;
    const bubble = document.createElement("div");
    bubble.className = "botBubble";
    bubble.innerHTML = formatBotMessage(message);
    chat.appendChild(bubble);
    chat.scrollTop = chat.scrollHeight;
}

async function handleSendMessage() {
    if (!input) return;
    const message = input.value.trim();
    if (!message) return;

    if (!requireAuth()) return;

    addUserMessage(message);
    input.value = "";
    addBotTyping();

    try {
        const response = await authenticatedFetch("/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                question: message,
                ...(currentReportId ? { report_id: currentReportId } : {})
            })
        });
        const data = await response.json();
        removeTyping();
        addBotMessage(data.answer || data.detail || "I received your question.");
    } catch (error) {
        removeTyping();
        addBotMessage(error.message || "Unable to connect to Aarogya AI assistant.");
    }
}

if (input) {
    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSendMessage();
        }
    });
}

if (sendChatBtn) {
    sendChatBtn.addEventListener("click", (e) => {
        e.preventDefault();
        handleSendMessage();
    });
}

// =======================================
// Report Upload & OCR
// =======================================

function showUploadProgress(step, percent, label, icon) {
    if (!uploadProgressCard || !uploadProgressFill || !uploadProgressLabel || !uploadProgressIcon) return;
    const normalized = Math.min(100, Math.max(0, Number(percent) || 0));

    uploadProgressCard.style.display = "block";
    uploadProgressCard.classList.add("visible");
    uploadProgressFill.style.width = `${normalized}%`;
    uploadProgressLabel.textContent = label;
    uploadProgressIcon.textContent = icon;

    const percentEl = document.getElementById("uploadProgressPercent");
    if (percentEl) percentEl.textContent = `${Math.round(normalized)}%`;

    if (uploadProgressSteps) {
        Array.from(uploadProgressSteps.querySelectorAll("span")).forEach((item, idx) => {
            item.classList.toggle("active", idx <= step);
        });
    }
}

function hideUploadProgress() {
    if (!uploadProgressCard) return;
    uploadProgressCard.classList.remove("visible");
    setTimeout(() => {
        uploadProgressCard.style.display = "none";
    }, 400);
}

function openReportPicker() {
    if (!fileInput) return;
    fileInput.value = "";
    fileInput.click();
}

async function uploadSelectedFile() {
    if (!requireAuth()) return;
    const file = fileInput?.files?.[0];
    if (!file) return;

    if (file.size > 10 * 1024 * 1024) {
        alert("File size exceeds 10MB limit. Please upload a smaller file.");
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    const progressSteps = [
        { step: 0, percent: 20, label: "Uploading Medical Report...", icon: "📄" },
        { step: 1, percent: 45, label: "Extracting Clinical Data (PDF/OCR)...", icon: "🔍" },
        { step: 2, percent: 75, label: "Gemini AI Analyzing Findings...", icon: "🧠" },
        { step: 3, percent: 95, label: "Generating Health Dashboard...", icon: "📊" }
    ];

    let stepIdx = 0;
    showUploadProgress(0, 15, "Uploading Medical Report...", "📄");
    const interval = setInterval(() => {
        if (stepIdx < progressSteps.length) {
            const s = progressSteps[stepIdx++];
            showUploadProgress(s.step, s.percent, s.label, s.icon);
        }
    }, 900);

    try {
        const response = await authenticatedFetch("/upload", {
            method: "POST",
            body: formData
        });

        clearInterval(interval);
        const data = await response.json();

        if (response.ok && data.status === "success") {
            showUploadProgress(4, 100, "Analysis Complete!", "✅");
            currentReportId = data.report_id || null;
            resetTranslationCache();
            localStorage.setItem("analysis", JSON.stringify(data.analysis));
            renderDashboardAnalysis(data.analysis);
            fetchReportsHistory();
            addBotMessage(`Your report (${file.name}) was analyzed successfully! Feel free to ask me any questions about your results.`);
            setTimeout(hideUploadProgress, 1200);
        } else {
            hideUploadProgress();
            alert(data.detail || data.message || "Failed to analyze report.");
        }
    } catch (err) {
        clearInterval(interval);
        hideUploadProgress();
        alert(err.message || "Unable to upload report.");
    }
}

// =======================================
// Multilingual Translation Engine
// =======================================

const LANG_NAMES = {
    en: "English",
    ta: "Tamil (தமிழ்)",
    hi: "Hindi (हिन्दी)",
    te: "Telugu (తెలుగు)",
    ml: "Malayalam (മലയാളം)",
    kn: "Kannada (ಕನ್ನಡ)"
};

async function getOrFetchTranslation(targetLang) {
    const analysis = getStoredAnalysis();
    if (!analysis) return null;

    if (targetLang === "en") return analysis;
    if (translationCache[targetLang]) return translationCache[targetLang];

    const langName = LANG_NAMES[targetLang] ? LANG_NAMES[targetLang].split(" ")[0] : targetLang;

    const response = await authenticatedFetch("/translate-report", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            analysis: analysis,
            language: langName
        })
    });

    const data = await response.json();
    if (data.status === "success" && data.analysis) {
        translationCache[targetLang] = data.analysis;
        return data.analysis;
    }
    throw new Error(data.message || "Translation failed");
}

async function handleTranslateTab(lang) {
    if (!translationPreview) return;
    const analysis = getStoredAnalysis();
    if (!analysis) {
        translationPreview.innerHTML = "<p>Please upload a medical report first to view translations.</p>";
        return;
    }

    translationPreview.innerHTML = `<p>⏳ Translating report into ${escapeHtml(LANG_NAMES[lang] || lang)}... Please wait a moment.</p>`;

    try {
        const translated = await getOrFetchTranslation(lang);
        renderTranslationPreview(translated, lang);
    } catch (err) {
        translationPreview.innerHTML = `<p style="color:#dc2626;">❌ Translation error: ${escapeHtml(err.message)}. Please try again.</p>`;
    }
}

function renderTranslationPreview(tAnalysis, lang) {
    if (!translationPreview || !tAnalysis) return;

    let html = `<div style="line-height:1.6;">`;
    html += `<h4 style="color:#ff1493; margin-bottom:8px;">${escapeHtml(tAnalysis.report_type || "Medical Report")} (${escapeHtml(LANG_NAMES[lang] || lang)})</h4>`;
    html += `<p><strong>Health Score:</strong> ${escapeHtml(tAnalysis.health_score)} | <strong>Risk Level:</strong> ${escapeHtml(tAnalysis.risk_level)}</p>`;

    html += `<h5 style="margin-top:14px;">Summary:</h5><ul>`;
    (tAnalysis.summary || []).forEach((s) => {
        html += `<li>${escapeHtml(s)}</li>`;
    });
    html += `</ul>`;

    html += `<h5 style="margin-top:14px;">Parameters:</h5><ul>`;
    (tAnalysis.parameters || []).forEach((p) => {
        html += `<li><strong>${escapeHtml(p.name)}:</strong> ${escapeHtml(p.status)}</li>`;
    });
    html += `</ul>`;

    html += `<h5 style="margin-top:14px;">Recommendations:</h5><ul>`;
    (tAnalysis.recommendations || []).forEach((r) => {
        html += `<li>${escapeHtml(r)}</li>`;
    });
    html += `</ul></div>`;

    translationPreview.innerHTML = html;
}

if (applyTranslationBtn) {
    applyTranslationBtn.addEventListener("click", () => {
        const activeBtn = document.querySelector(".translationBtn.active");
        const lang = activeBtn?.getAttribute("data-lang") || "en";
        const target = lang === "en" ? getStoredAnalysis() : translationCache[lang];
        if (target) {
            renderDashboardAnalysis(target);
            switchView("dashboard");
        } else {
            alert("Please select a language to translate the report first.");
        }
    });
}

// =======================================
// Professional PDF Report Generator
// =======================================

function createReportDOMForPDF(reportData, lang) {
    const user = getAuthSession().user;
    const patientName = escapeHtml(user?.full_name || "Patient");
    const reportDate = escapeHtml(
        new Date().toLocaleDateString("en-IN", {
            day: "numeric",
            month: "long",
            year: "numeric"
        })
    );

    const container = document.createElement("div");
    container.id = "aarogya-pdf-container";
    container.style.cssText = `
        font-family: 'Poppins', 'Segoe UI', Arial, sans-serif;
        background: #ffffff;
        color: #1e293b;
        padding: 32px 36px;
        width: 750px;
        margin: 0 auto;
        line-height: 1.5;
    `;

    const riskColor = (reportData.risk_level || "").toLowerCase().includes("high")
        ? "#dc2626"
        : (reportData.risk_level || "").toLowerCase().includes("low")
            ? "#16a34a"
            : "#f59e0b";

    let paramsRows = "";
    (reportData.parameters || []).forEach((p) => {
        paramsRows += `
            <tr style="border-bottom: 1px solid #f1f5f9;">
                <td style="padding: 10px 12px; font-weight: 500;">${escapeHtml(p.name)}</td>
                <td style="padding: 10px 12px; text-align: right; color: #0284c7; font-weight: 600;">${escapeHtml(p.status)}</td>
            </tr>
        `;
    });

    let summaryItems = "";
    (reportData.summary || []).forEach((s) => {
        summaryItems += `<li style="margin-bottom: 6px;">${escapeHtml(s)}</li>`;
    });

    let recItems = "";
    (reportData.recommendations || []).forEach((r) => {
        recItems += `<li style="margin-bottom: 6px;">${escapeHtml(r)}</li>`;
    });

    container.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 3px solid #ff1493; padding-bottom: 16px; margin-bottom: 24px;">
            <div>
                <h1 style="margin: 0; color: #ff1493; font-size: 28px; font-weight: 800; letter-spacing: -0.5px;">
                    Aarogya<span style="color: #0f172a;">AI</span>
                </h1>
                <p style="margin: 4px 0 0 0; color: #64748b; font-size: 13px; font-weight: 500;">
                    AI-Powered Healthcare Diagnostic &amp; Insights Report
                </p>
            </div>
            <div style="text-align: right; font-size: 12px; color: #475569;">
                <p style="margin: 0;"><strong>Date:</strong> ${reportDate}</p>
                <p style="margin: 4px 0 0 0;"><strong>Language:</strong> ${escapeHtml(LANG_NAMES[lang] || lang)}</p>
            </div>
        </div>

        <div style="background: #f8fafc; border-radius: 12px; padding: 16px 20px; display: flex; justify-content: space-between; margin-bottom: 24px; border: 1px solid #e2e8f0;">
            <div>
                <span style="font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 600; letter-spacing: 0.5px;">Patient Information</span>
                <h3 style="margin: 4px 0 0 0; font-size: 18px; color: #0f172a;">${patientName}</h3>
            </div>
            <div>
                <span style="font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 600; letter-spacing: 0.5px;">Report Category</span>
                <h4 style="margin: 4px 0 0 0; font-size: 16px; color: #0284c7;">${escapeHtml(reportData.report_type || "Medical Report")}</h4>
            </div>
            <div style="text-align: right;">
                <span style="font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 600; letter-spacing: 0.5px;">Risk Assessment</span>
                <div style="margin-top: 4px; display: inline-block; padding: 4px 12px; border-radius: 20px; font-size: 13px; font-weight: 700; background: ${riskColor}15; color: ${riskColor}; border: 1px solid ${riskColor}40;">
                    ${escapeHtml(reportData.risk_level || "Moderate")}
                </div>
            </div>
        </div>

        <div style="background: linear-gradient(135deg, #fff5f9 0%, #fdf2f8 100%); border-radius: 12px; padding: 18px 24px; display: flex; align-items: center; justify-content: space-between; margin-bottom: 24px; border: 1px solid #fbcfe8;">
            <div>
                <h4 style="margin: 0; color: #9d174d; font-size: 16px; font-weight: 700;">Overall Health Score</h4>
                <p style="margin: 4px 0 0 0; color: #475569; font-size: 13px;">Estimated based on reported lab values and findings.</p>
            </div>
            <div style="width: 58px; height: 58px; border-radius: 50%; background: #ff1493; color: #ffffff; display: flex; align-items: center; justify-content: center; font-size: 24px; font-weight: 800;">
                ${escapeHtml(reportData.health_score ?? 75)}
            </div>
        </div>

        <div style="margin-bottom: 24px;">
            <h3 style="color: #0f172a; font-size: 16px; font-weight: 700; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; margin-bottom: 12px;">
                AI Clinical Findings &amp; Summary
            </h3>
            <ul style="padding-left: 20px; margin: 0; font-size: 13px; color: #334155;">
                ${summaryItems}
            </ul>
        </div>

        <div style="margin-bottom: 24px;">
            <h3 style="color: #0f172a; font-size: 16px; font-weight: 700; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; margin-bottom: 12px;">
                Evaluated Parameters
            </h3>
            <table style="width: 100%; border-collapse: collapse; font-size: 13px;">
                <thead>
                    <tr style="background: #f8fafc; border-bottom: 2px solid #e2e8f0; color: #64748b;">
                        <th style="padding: 10px 12px; text-align: left; font-weight: 600;">Metric / Finding</th>
                        <th style="padding: 10px 12px; text-align: right; font-weight: 600;">Observed Status</th>
                    </tr>
                </thead>
                <tbody>
                    ${paramsRows}
                </tbody>
            </table>
        </div>

        <div style="margin-bottom: 28px;">
            <h3 style="color: #0f172a; font-size: 16px; font-weight: 700; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; margin-bottom: 12px;">
                Recommended Next Steps
            </h3>
            <ul style="padding-left: 20px; margin: 0; font-size: 13px; color: #334155;">
                ${recItems}
            </ul>
        </div>

        <div style="background: #f1f5f9; border-radius: 8px; padding: 12px 16px; font-size: 11px; color: #64748b; line-height: 1.4; border-left: 4px solid #ff1493;">
            <strong>Medical Disclaimer:</strong> ${escapeHtml(reportData.disclaimer || "This document was generated by Aarogya AI for educational purposes only. It is not a medical diagnosis. Always consult a qualified healthcare professional.")}
        </div>
    `;

    return container;
}

async function downloadReport() {
    const analysis = getStoredAnalysis();
    if (!analysis) {
        if (downloadStatus) downloadStatus.textContent = "Please upload a report first.";
        alert("No report data available to download.");
        return;
    }

    const activeBtn = document.querySelector(".downloadLanguageBtn.active");
    const targetLang = activeBtn?.getAttribute("data-lang") || "en";

    if (downloadStatus) {
        downloadStatus.textContent = `Preparing ${LANG_NAMES[targetLang] || targetLang} PDF...`;
    }

    try {
        const reportData = await getOrFetchTranslation(targetLang);
        const reportDOM = createReportDOMForPDF(reportData, targetLang);
        document.body.appendChild(reportDOM);

        const filename = `Aarogya_AI_Report_${targetLang}_${new Date().toISOString().slice(0, 10)}.pdf`;

        if (window.html2pdf) {
            const opt = {
                margin: [10, 10, 10, 10],
                filename: filename,
                image: { type: "jpeg", quality: 0.98 },
                html2canvas: { scale: 2, useCORS: true, letterRendering: true },
                jsPDF: { unit: "mm", format: "a4", orientation: "portrait" }
            };

            await html2pdf().set(opt).from(reportDOM).save();
            document.body.removeChild(reportDOM);
            if (downloadStatus) downloadStatus.textContent = `✅ Successfully downloaded ${filename}`;
        } else {
            printElement(reportDOM);
            document.body.removeChild(reportDOM);
            if (downloadStatus) downloadStatus.textContent = "PDF print dialog opened.";
        }
    } catch (err) {
        console.error("PDF generation failed:", err);
        if (downloadStatus) downloadStatus.textContent = `❌ Download failed: ${err.message}`;
        alert("Failed to generate PDF. Please try the 'Print / Save PDF' option.");
    }
}

function printReportDirectly() {
    const analysis = getStoredAnalysis();
    if (!analysis) {
        alert("No report data available to print.");
        return;
    }

    const activeBtn = document.querySelector(".downloadLanguageBtn.active");
    const targetLang = activeBtn?.getAttribute("data-lang") || "en";

    getOrFetchTranslation(targetLang)
        .then((reportData) => {
            const reportDOM = createReportDOMForPDF(reportData, targetLang);
            printElement(reportDOM);
        })
        .catch((err) => {
            alert("Failed to prepare printable report: " + err.message);
        });
}

function printElement(el) {
    const printWindow = window.open("", "_blank");
    if (!printWindow) {
        alert("Please allow pop-ups to open the print dialog.");
        return;
    }
    printWindow.document.write(`
        <!DOCTYPE html>
        <html>
        <head>
            <title>Aarogya AI Medical Report</title>
            <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
            <style>
                body { margin: 0; padding: 20px; font-family: 'Poppins', sans-serif; }
                @media print { body { padding: 0; } }
            </style>
        </head>
        <body>${el.outerHTML}</body>
        </html>
    `);
    printWindow.document.close();
    printWindow.focus();
    setTimeout(() => {
        printWindow.print();
        printWindow.close();
    }, 500);
}

// =======================================
// Navigation & Views
// =======================================

function switchView(view) {
    document.querySelectorAll(".sidebar li[data-view]").forEach((item) => {
        item.classList.toggle("active", item.getAttribute("data-view") === view);
    });
    document.querySelectorAll(".mobileNavBtn[data-view]").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-view") === view);
    });

    if (view === "chat") {
        if (dashboardGrid) dashboardGrid.style.display = "grid";
        const panels = ["historyPanel", "translationPanel", "downloadPanel", "settingsPanel"];
        panels.forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.style.display = "none";
        });
        document.getElementById("chat")?.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
    }

    if (dashboardGrid) {
        dashboardGrid.style.display = view === "dashboard" ? "grid" : "none";
    }

    const panels = {
        history: "historyPanel",
        translate: "translationPanel",
        download: "downloadPanel",
        settings: "settingsPanel"
    };

    Object.entries(panels).forEach(([name, panelId]) => {
        const el = document.getElementById(panelId);
        if (el) el.style.display = view === name ? "block" : "none";
    });

    if (view === "history") {
        fetchReportsHistory();
    }
}

const dashboardSidebar = document.getElementById("dashboardSidebar");
const sidebarBackdrop = document.getElementById("sidebarBackdrop");
const dashboardMenuBtn = document.getElementById("dashboardMenuBtn");
const sidebarCloseBtn = document.getElementById("sidebarCloseBtn");

function setSidebarOpen(open) {
    if (!dashboardSidebar) return;
    dashboardSidebar.classList.toggle("open", open);
    if (sidebarBackdrop) sidebarBackdrop.classList.toggle("active", open);
    document.body.style.overflow = open ? "hidden" : "";
}

if (dashboardMenuBtn) {
    dashboardMenuBtn.addEventListener("click", () => setSidebarOpen(true));
}
if (sidebarCloseBtn) {
    sidebarCloseBtn.addEventListener("click", () => setSidebarOpen(false));
}
if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener("click", () => setSidebarOpen(false));
}
document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") setSidebarOpen(false);
});

document.querySelectorAll(".sidebar li[data-view], .mobileNavBtn[data-view]").forEach((item) => {
    item.addEventListener("click", () => {
        const view = item.getAttribute("data-view");
        setSidebarOpen(false);
        if (view === "upload") {
            openReportPicker();
            return;
        }
        switchView(view);
    });
});

document.querySelectorAll(".translationBtn[data-lang]").forEach((button) => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".translationBtn[data-lang]").forEach((b) => b.classList.remove("active"));
        button.classList.add("active");
        handleTranslateTab(button.getAttribute("data-lang"));
    });
});

document.querySelectorAll(".themeOption").forEach((button) => {
    button.addEventListener("click", () => {
        applyTheme(button.getAttribute("data-theme"));
    });
});

document.querySelectorAll(".downloadLanguageBtn").forEach((button) => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".downloadLanguageBtn").forEach((b) => b.classList.remove("active"));
        button.classList.add("active");
        if (downloadStatus) {
            downloadStatus.textContent = `Selected language: ${button.textContent}`;
        }
    });
});

if (downloadPdfBtn) downloadPdfBtn.addEventListener("click", downloadReport);
if (printReportBtn) printReportBtn.addEventListener("click", printReportDirectly);

if (logoutBtn) {
    logoutBtn.addEventListener("click", () => {
        clearAuthSession();
        window.location.href = "login.html";
    });
}

if (uploadBtn && fileInput) {
    uploadBtn.addEventListener("click", openReportPicker);
}
if (topUploadBtn && fileInput) {
    topUploadBtn.addEventListener("click", openReportPicker);
}
if (fileInput) {
    fileInput.addEventListener("change", uploadSelectedFile);
}

const viewParam = new URLSearchParams(window.location.search).get("view");
if (viewParam === "upload") {
    setTimeout(openReportPicker, 300);
}

initTheme();
loadInitialDashboardData();
