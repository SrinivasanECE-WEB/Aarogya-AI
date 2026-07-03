// ===============================
// Aarogya AI Chat UI
// ===============================

const input = document.getElementById("messageInput");
const chat = document.getElementById("chatMessages");
const uploadBtn = document.getElementById("uploadBtn");
const fileInput = document.getElementById("fileInput");
const logoutBtn = document.getElementById("logoutBtn");
const uploadProgressCard = document.getElementById("uploadProgressCard");
const uploadProgressFill = document.getElementById("uploadProgressFill");
const uploadProgressLabel = document.getElementById("uploadProgressLabel");
const uploadProgressIcon = document.getElementById("uploadProgressIcon");
const uploadProgressSteps = document.getElementById("uploadProgressSteps");
const dashboardGrid = document.getElementById("dashboardGrid");
const translationPreview = document.getElementById("translationPreview");
const downloadStatus = document.getElementById("downloadStatus");
const downloadPdfBtn = document.getElementById("downloadPdfBtn");
const settingsProfileName = document.getElementById("settingsProfileName");
const userProfile = getAuthSession().user;

function getAuthToken() {
    return localStorage.getItem("access_token") || localStorage.getItem("token") || localStorage.getItem("authToken") || sessionStorage.getItem("access_token") || sessionStorage.getItem("token") || sessionStorage.getItem("authToken");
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

    return {
        token,
        user
    };
}

function clearAuthSession() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("token");
    localStorage.removeItem("authToken");
    localStorage.removeItem("user");
    localStorage.removeItem("analysis");
    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("token");
    sessionStorage.removeItem("authToken");
    sessionStorage.removeItem("user");
    sessionStorage.removeItem("analysis");
}

function applyTheme(theme) {
    const selectedTheme = theme === "dark" ? "dark" : "light";
    document.body.classList.toggle("dark-mode", selectedTheme === "dark");
    localStorage.setItem("dashboardTheme", selectedTheme);

    document.querySelectorAll(".themeOption").forEach((button) => {
        button.classList.toggle("active", button.getAttribute("data-theme") === selectedTheme);
    });
}

function initTheme() {
    const storedTheme = localStorage.getItem("dashboardTheme") || "light";
    applyTheme(storedTheme);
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

async function authenticatedFetch(url, options = {}) {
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

function getStoredAnalysis() {
    const raw = localStorage.getItem("analysis");

    if (!raw) return null;

    try {
        return JSON.parse(raw);
    } catch (error) {
        console.error("Invalid analysis data in localStorage", error);
        return null;
    }
}

function getHealthLabel(score, riskLevel) {
    if (score >= 85) return "Excellent";
    if (score >= 70) return "Good";
    if (score >= 50) return "Fair";
    return "Needs Attention";
}

function getRiskText(riskLevel) {
    if (!riskLevel) return "Moderate Risk";
    return `${riskLevel} Risk`;
}

function updateText(id, value) {
    const element = document.getElementById(id);

    if (element) {
        element.textContent = value;
    }
}

function renderDashboardAnalysis(analysis) {
    if (!analysis) return;

    const reportType = analysis.report_type || "Medical Report";
    const reportLabel = reportType;
    const cardTitle = document.querySelector(".healthScore h3");
    if (cardTitle) {
        cardTitle.textContent = `${reportLabel} Overview`;
    }

    const score = Number(analysis.health_score ?? 0);
    const riskLevel = analysis.risk_level || "Moderate";
    const scoreLabel = getHealthLabel(score, riskLevel);
    const riskText = getRiskText(riskLevel);

    updateText("healthScoreValue", Number.isFinite(score) ? score : 0);
    updateText("healthScoreLabel", scoreLabel);
    updateText("riskBadge", riskText);

    const currentUser = getAuthSession().user;
    const summaryText = Array.isArray(analysis.summary) && analysis.summary[0]
        ? analysis.summary[0]
        : "Your medical report has been analyzed successfully.";

    updateText("healthScoreText", summaryText);
    updateText("welcomeMessage", `Welcome back, ${currentUser?.full_name || userProfile?.full_name || "Srinivasan"} 👋`);
    if (settingsProfileName) {
        settingsProfileName.textContent = currentUser?.full_name || userProfile?.full_name || "Aarogya User";
    }

    const summaryList = document.getElementById("summaryList");
    if (summaryList) {
        summaryList.innerHTML = "";

        const items = Array.isArray(analysis.summary) ? analysis.summary : [];
        items.forEach((item) => {
            const summaryItem = document.createElement("div");
            summaryItem.className = "summaryItem";
            summaryItem.textContent = item;
            summaryList.appendChild(summaryItem);
        });
    }

    const parametersList = document.getElementById("parametersList");
    if (parametersList) {
        parametersList.innerHTML = "";

        const parameters = Array.isArray(analysis.parameters) ? analysis.parameters : [];
        parameters.forEach((parameter) => {
            const row = document.createElement("div");
            row.className = "parameter";

            const name = document.createElement("span");
            name.textContent = parameter.name || "Finding";

            const value = document.createElement("span");
            value.className = "good";
            value.textContent = parameter.status || "Reviewed";

            row.appendChild(name);
            row.appendChild(value);
            parametersList.appendChild(row);
        });
    }

    const recommendationsList = document.getElementById("recommendationsList");
    if (recommendationsList) {
        recommendationsList.innerHTML = "";

        const recommendations = Array.isArray(analysis.recommendations) ? analysis.recommendations : [];
        recommendations.forEach((recommendation) => {
            const item = document.createElement("li");
            item.textContent = recommendation;
            recommendationsList.appendChild(item);
        });
    }

    if (chat) {
        const welcomeBubble = chat.querySelector(".botBubble");

        if (welcomeBubble) {
            welcomeBubble.innerHTML = formatBotMessageContent("Report analyzed successfully.\n\nAsk me anything about your report.");
        } else {
            const bubble = document.createElement("div");
            bubble.className = "botBubble";
            bubble.innerHTML = formatBotMessageContent("Report analyzed successfully.\n\nAsk me anything about your report.");
            chat.insertBefore(bubble, chat.firstChild);
        }
    }

    if (typeof lucide !== "undefined") {
        lucide.createIcons();
    }
}

function addUserMessage(message) {
    if (!chat) return;

    const wrapper = document.createElement("div");
    wrapper.className = "userMessage";

    wrapper.innerHTML = `
        <div class="userBubble">
            ${message}
        </div>

        <div class="userAvatar">
            <i data-lucide="user"></i>
        </div>
    `;

    chat.appendChild(wrapper);
    lucide.createIcons();
    chat.scrollTop = chat.scrollHeight;
}

function addBotTyping() {
    if (!chat) return;

    const typing = document.createElement("div");
    typing.className = "typingBubble";
    typing.id = "typingBubble";
    typing.innerHTML = `
        <span></span>
        <span></span>
        <span></span>
    `;

    chat.appendChild(typing);
    chat.scrollTop = chat.scrollHeight;
}

function removeTyping() {
    const typing = document.getElementById("typingBubble");

    if (typing) {
        typing.remove();
    }
}

function escapeHtml(text) {
    return String(text)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

function splitReadableSections(text) {
    const sentences = text.match(/[^.!?]+[.!?]+|[^.!?]+$/g) || [text];
    const chunks = [];
    let current = "";

    sentences.forEach((sentence) => {
        const trimmed = sentence.trim();
        if (!trimmed) return;

        if (current && current.split(" ").length + trimmed.split(" ").length > 24) {
            chunks.push(current.trim());
            current = trimmed;
        } else {
            current = current ? `${current} ${trimmed}` : trimmed;
        }
    });

    if (current) {
        chunks.push(current.trim());
    }

    return chunks;
}

function formatBotMessageContent(message) {
    const normalized = String(message || "")
        .replace(/\r\n/g, "\n")
        .trim();

    if (!normalized) {
        return "<p>I'm here to help.</p>";
    }

    const blocks = normalized
        .split(/\n{2,}/)
        .map((block) => block.trim())
        .filter(Boolean);

    const parts = blocks.map((block) => {
        const lines = block
            .split("\n")
            .map((line) => line.trim())
            .filter(Boolean);

        if (lines.length && lines.every((line) => /^[-*•]\s+/.test(line))) {
            const items = lines.map((line) => line.replace(/^[-*•]\s+/, ""));
            return `<ul>${items.map((item) => `<li>${item}</li>`).join("")}</ul>`;
        }

        const sections = [];
        let paragraphBuffer = [];
        let bulletBuffer = [];

        const flushParagraph = () => {
            if (!paragraphBuffer.length) return;
            const text = paragraphBuffer.join(" ").trim();
            if (text) {
                sections.push(...splitReadableSections(text).map((chunk) => `<p>${chunk}</p>`));
            }
            paragraphBuffer = [];
        };

        const flushList = () => {
            if (!bulletBuffer.length) return;
            sections.push(`<ul>${bulletBuffer.map((item) => `<li>${item}</li>`).join("")}</ul>`);
            bulletBuffer = [];
        };

        lines.forEach((line) => {
            if (/^[-*•]\s+/.test(line)) {
                flushParagraph();
                bulletBuffer.push(line.replace(/^[-*•]\s+/, ""));
            } else {
                flushList();
                paragraphBuffer.push(line);
            }
        });

        flushParagraph();
        flushList();

        return sections.join("");
    });

    return parts.join("").replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
}

function addBotMessage(message) {
    if (!chat) return;

    const bubble = document.createElement("div");
    bubble.className = "botBubble";
    bubble.innerHTML = formatBotMessageContent(message);

    chat.appendChild(bubble);
    chat.scrollTop = chat.scrollHeight;
}

function showUploadProgress(step, percent, label, icon) {
    if (!uploadProgressCard || !uploadProgressFill || !uploadProgressLabel || !uploadProgressIcon) return;

    const normalizedPercent = Math.min(100, Math.max(0, Number(percent) || 0));

    uploadProgressCard.style.display = "block";
    uploadProgressCard.classList.add("visible");
    uploadProgressCard.classList.toggle("is-complete", icon === "✅");
    uploadProgressCard.classList.toggle("is-uploading", icon !== "✅");

    requestAnimationFrame(() => {
        uploadProgressFill.style.transition = "width 650ms cubic-bezier(.22,1,.36,1)";
        uploadProgressFill.style.width = `${normalizedPercent}%`;
    });

    uploadProgressLabel.textContent = label;
    uploadProgressIcon.textContent = icon;
    uploadProgressIcon.classList.toggle("spinning", normalizedPercent < 100 && icon !== "✅");
    uploadProgressIcon.classList.toggle("complete", icon === "✅");

    const percentIndicator = document.getElementById("uploadProgressPercent");
    if (percentIndicator) {
        percentIndicator.textContent = `${Math.round(normalizedPercent)}%`;
    }

    if (uploadProgressSteps) {
        Array.from(uploadProgressSteps.querySelectorAll("span")).forEach((item, index) => {
            item.classList.toggle("active", index === step);
        });
    }
}

function hideUploadProgress() {
    if (!uploadProgressCard) return;

    uploadProgressCard.classList.remove("visible");
    uploadProgressCard.classList.remove("is-complete");
    uploadProgressCard.classList.add("is-uploading");
    setTimeout(() => {
        uploadProgressCard.style.display = "none";
    }, 400);
}

function openReportPicker() {
    if (!fileInput) return;

    fileInput.value = "";
    fileInput.click();
}

function uploadSelectedFile() {
    if (!requireAuth()) return;

    const file = fileInput?.files?.[0];

    if (!file) {
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    const progressSteps = [
        { step: 0, percent: 18, label: "Uploading Report...", icon: "📄" },
        { step: 1, percent: 36, label: "Reading Report...", icon: "📖" },
        { step: 2, percent: 54, label: "Extracting Text...", icon: "🔍" },
        { step: 3, percent: 78, label: "AI Analyzing...", icon: "🧠" },
        { step: 4, percent: 100, label: "Generating Dashboard...", icon: "📊" }
    ];

    progressSteps.forEach((item, index) => {
        setTimeout(() => showUploadProgress(item.step, item.percent, item.label, item.icon), index * 700);
    });

    try {
        authenticatedFetch("http://127.0.0.1:8000/upload", {
            method: "POST",
            body: formData
        })
            .then(async (response) => {
                const data = await response.json();

                if (data.status === "success") {
                    showUploadProgress(4, 100, "Completed Successfully", "✅");
                    localStorage.setItem("analysis", JSON.stringify(data.analysis));
                    renderDashboardAnalysis(data.analysis);
                    addBotMessage("Report analyzed successfully.\n\nAsk me anything about your report.");
                    setTimeout(hideUploadProgress, 1100);
                } else {
                    hideUploadProgress();
                    addBotMessage(data.message || "Unable to analyze the report.");
                }
            })
            .catch((error) => {
                hideUploadProgress();
                addBotMessage(error.message || "Unable to connect to server.");
            });
    } catch (error) {
        hideUploadProgress();
        addBotMessage(error.message || "Unable to connect to server.");
    }
}

function switchView(view) {
    const menuItems = document.querySelectorAll(".sidebar li");

    menuItems.forEach((item) => item.classList.toggle("active", item.getAttribute("data-view") === view));

    if (view === "chat") {
        if (dashboardGrid) {
            dashboardGrid.style.display = "grid";
        }
        document.getElementById("chat")?.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
    }

    if (dashboardGrid) {
        dashboardGrid.style.display = view === "dashboard" ? "grid" : "none";
    }

    if (document.getElementById("translationPanel")) {
        document.getElementById("translationPanel").style.display = view === "translate" ? "block" : "none";
    }

    if (document.getElementById("downloadPanel")) {
        document.getElementById("downloadPanel").style.display = view === "download" ? "block" : "none";
    }

    if (document.getElementById("settingsPanel")) {
        document.getElementById("settingsPanel").style.display = view === "settings" ? "block" : "none";
    }
}

function buildReportText(analysis) {
    const summaryItems = Array.isArray(analysis?.summary) ? analysis.summary : [];
    const parameterItems = Array.isArray(analysis?.parameters) ? analysis.parameters : [];
    const recommendationItems = Array.isArray(analysis?.recommendations) ? analysis.recommendations : [];

    const sections = ["AI Summary"];

    summaryItems.forEach((item) => {
        sections.push(`- ${item}`);
    });

    sections.push("", "Health Parameters");

    parameterItems.forEach((item) => {
        const name = item.name || "Finding";
        const status = item.status || "Reviewed";
        sections.push(`- ${name}: ${status}`);
    });

    sections.push("", "AI Recommendations");

    recommendationItems.forEach((item) => {
        sections.push(`- ${item}`);
    });

    return sections.join("\n");
}

async function translateText(text, targetLang) {
    if (!text || targetLang === "en") {
        return text;
    }

    const languageMap = {
        ta: "Tamil",
        hi: "Hindi",
        te: "Telugu",
        ml: "Malayalam",
        kn: "Kannada"
    };

    const response = await authenticatedFetch(
        "http://127.0.0.1:8000/translate",
        {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                text,
                language: languageMap[targetLang] || "English"
            })
        }
    );

    const data = await response.json();

    if (data.status !== "success") {
        throw new Error(data.message || "Translation failed");
    }

    return data.translation || text;
}

async function translateContent(lang) {
    const analysis = getStoredAnalysis();

    if (!translationPreview) {
        return;
    }

    if (!analysis) {
        translationPreview.textContent = "No analysis data available yet.";
        return;
    }

    const summaryItems = Array.isArray(analysis?.summary) ? analysis.summary : [];
    const parameterItems = Array.isArray(analysis?.parameters)
        ? analysis.parameters.map((item) => `${item.name || "Finding"}: ${item.status || "Reviewed"}`)
        : [];
    const recommendationItems = Array.isArray(analysis?.recommendations) ? analysis.recommendations : [];

    const headingLabels = {
        en: { summary: "AI Summary", parameters: "Health Parameters", recommendations: "AI Recommendations" },
        ta: { summary: "AI சுருக்கம்", parameters: "ஆரோக்கிய அளவுருக்கள்", recommendations: "AI பரிந்துரைகள்" },
        hi: { summary: "AI सारांश", parameters: "स्वास्थ्य पैरामीटर", recommendations: "AI सिफारिशें" },
        te: { summary: "AI సారాంశం", parameters: "ఆరోగ్యం పారామితులు", recommendations: "AI సిఫార్సులు" },
        ml: { summary: "AI സംഗ്രഹം", parameters: "ആരോഗ്യ პარാമീറ്ററുകൾ", recommendations: "AI ശുപാർശകൾ" },
        kn: { summary: "AI ಸಾರಾಂಶ", parameters: "ಆರೋಗ್ಯದ ಪರಿಮಾಣಗಳು", recommendations: "AI ಶಿಫಾರಸುಗಳು" },
    };

    const targetLang = lang || "en";
    translationPreview.textContent = "Translating...";

    try {
        const [summaryText, parameterText, recommendationText] = await Promise.all([
            Promise.all(summaryItems.map((item) => translateText(item, targetLang))),
            Promise.all(parameterItems.map((item) => translateText(item, targetLang))),
            Promise.all(recommendationItems.map((item) => translateText(item, targetLang)))
        ]);

        const sections = [
            headingLabels[targetLang]?.summary || headingLabels.en.summary,
            ...summaryText.map((item) => `• ${item}`),
            "",
            headingLabels[targetLang]?.parameters || headingLabels.en.parameters,
            ...parameterText.map((item) => `• ${item}`),
            "",
            headingLabels[targetLang]?.recommendations || headingLabels.en.recommendations,
            ...recommendationText.map((item) => `• ${item}`)
        ];

        translationPreview.textContent = sections.join("\n");
    } catch (error) {
        console.error("Translation preview failed.", error);
        translationPreview.textContent = "Translation failed. Please try again.";
    }
}

function addWrappedText(doc, text, x, y, maxWidth, lineHeight, options = {}) {
    const { fontSize = 11, fontStyle = "normal", color = [34, 34, 34] } = options;
    doc.setFont("helvetica", fontStyle);
    doc.setFontSize(fontSize);
    doc.setTextColor(...color);

    const lines = doc.splitTextToSize(text || "", maxWidth);
    const pageHeight = doc.internal.pageSize.height;
    const marginBottom = 16;

    lines.forEach((line) => {
        if (y > pageHeight - marginBottom) {
            doc.addPage();
            y = 18;
        }
        doc.text(line, x, y);
        y += lineHeight;
    });

    return y;
}

function addSectionHeading(doc, title, y) {
    doc.setFont("helvetica", "bold");
    doc.setFontSize(13);
    doc.setTextColor(255, 20, 147);
    doc.text(title, 18, y);
    doc.setDrawColor(255, 20, 147);
    doc.line(18, y + 2, 72, y + 2);
    return y + 10;
}

async function getSelectedDownloadLanguage() {
    const selectedButton = document.querySelector(".downloadLanguageBtn.active");
    return selectedButton?.getAttribute("data-lang") || "en";
}

async function buildTranslatedReportContent(analysis, targetLang) {
    const { user } = getAuthSession();
    const labelMap = {
        en: {
            title: "Professional Medical Report",
            patientName: "Patient Name",
            reportType: "Report Type",
            generatedOn: "Generated On",
            healthScore: "Health Score",
            riskLevel: "Risk Level",
            summary: "AI Summary",
            parameters: "Health Parameters",
            recommendations: "AI Recommendations"
        },
        ta: {
            title: "தொழில்முறை மருத்துவ அறிக்கை",
            patientName: "நோயாளி பெயர்",
            reportType: "அறிக்கை வகை",
            generatedOn: "உருவாக்கப்பட்ட தேதி",
            healthScore: "ஆரோக்கிய மதிப்பெண்",
            riskLevel: "ஆபத்து நிலை",
            summary: "AI சுருக்கம்",
            parameters: "ஆரோக்கிய அளவுருக்கள்",
            recommendations: "AI பரிந்துரைகள்"
        },
        hi: {
            title: "व्यावसायिक मेडिकल रिपोर्ट",
            patientName: "रोगी का नाम",
            reportType: "रिपोर्ट प्रकार",
            generatedOn: "जारी करने की तिथि",
            healthScore: "स्वास्थ्य स्कोर",
            riskLevel: "जोखिम स्तर",
            summary: "AI सारांश",
            parameters: "स्वास्थ्य पैरामीटर",
            recommendations: "AI सिफारिशें"
        },
        te: {
            title: "ప్రొఫెషనల్ మెడికల్ రిపోర్ట్",
            patientName: "రోగి పేరు",
            reportType: "రిపోర్ట్ రకం",
            generatedOn: "తయారీ తేదీ",
            healthScore: "ఆరోగ్య స్కోర్",
            riskLevel: "రిస్క్ స్థాయి",
            summary: "AI సారాంశం",
            parameters: "ఆరోగ్యం పారామితులు",
            recommendations: "AI సిఫార్సులు"
        },
        ml: {
            title: "പ്രൊഫഷണൽ മെഡിക്കൽ റിപ്പോർട്ട്",
            patientName: "റിപ്പോർട്ട് പേര്",
            reportType: "റിപ്പോർട്ട് തരം",
            generatedOn: "സൃഷ്ടിച്ച തീയതി",
            healthScore: "ആരോഗ്യ സ്കോർ",
            riskLevel: "സൂചന നില",
            summary: "AI സംഗ്രഹം",
            parameters: "ആರോഗ്യ പരാമീറ്ററുകൾ",
            recommendations: "AI ശുപാർശകൾ"
        },
        kn: {
            title: "ಪರ್ಸನಲ್ ಮೆಡಿಕಲ್ ವರದಿ",
            patientName: "ರೋಗಿಯ ಹೆಸರು",
            reportType: "ವರದಿ ಪ್ರಕಾರ",
            generatedOn: "ರಚಿಸಿದ ದಿನಾಂಕ",
            healthScore: "ಆರೋಗ್ಯ ಸ್ಕೋರ್",
            riskLevel: "ঝুঁকি ಮಟ್ಟ",
            summary: "AI ಸಾರಾಂಶ",
            parameters: "ಆರೋಗ್ಯದ ಪರಿಮಾಣಗಳು",
            recommendations: "AI ಶಿಫಾರಸುಗಳು"
        }
    };

    const labels = labelMap[targetLang] || labelMap.en;
    const [summaryItems, parameterItems, recommendationItems, translatedReportType, translatedRiskLevel] = await Promise.all([
        Promise.all((analysis.summary || []).map((item) => translateText(item, targetLang))),
        Promise.all((analysis.parameters || []).map((parameter) => translateText(`${parameter.name || "Finding"}: ${parameter.status || "Reviewed"}`, targetLang))),
        Promise.all((analysis.recommendations || []).map((item) => translateText(item, targetLang))),
        translateText(analysis.report_type || "Medical Report", targetLang),
        translateText(analysis.risk_level || "Moderate", targetLang)
    ]);

    return {
        patientName: user?.full_name || "Aarogya User",
        reportType: translatedReportType,
        riskLevel: translatedRiskLevel,
        summaryItems,
        parameterItems,
        recommendationItems,
        labels
    };
}

async function downloadReport() {
    const analysis = getStoredAnalysis();

    if (!analysis) {
        if (downloadStatus) {
            downloadStatus.textContent = "No analysis data is available yet.";
        }
        return;
    }

    const targetLang = await getSelectedDownloadLanguage();

    if (downloadStatus) {
        downloadStatus.textContent = "Preparing translated PDF...";
    }

    try {
        const translatedContent = await buildTranslatedReportContent(analysis, targetLang);
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ unit: "pt", format: "a4" });
        const pageWidth = doc.internal.pageSize.getWidth();
        const marginLeft = 36;
        const marginRight = 36;
        const contentWidth = pageWidth - marginLeft - marginRight;
        const lineHeight = 14;

        let y = 28;

        doc.setFillColor(255, 20, 147);
        doc.rect(18, 18, pageWidth - 36, 34, "F");
        doc.setTextColor(255, 255, 255);
        doc.setFont("helvetica", "bold");
        doc.setFontSize(20);
        doc.text("Aarogya AI", 28, 40);
        doc.setFontSize(10);
        doc.text("AI Medical Report", 28, 54);

        doc.setTextColor(34, 34, 34);
        y = 80;
        doc.setFont("helvetica", "bold");
        doc.setFontSize(16);
        doc.text(translatedContent.labels.title, marginLeft, y);
        y += 18;

        doc.setFont("helvetica", "normal");
        doc.setFontSize(11);
        const reportDate = new Date().toLocaleString("en-IN", {
            dateStyle: "medium",
            timeStyle: "short"
        });

        y = addWrappedText(doc, `${translatedContent.labels.patientName}: ${translatedContent.patientName}`, marginLeft, y, contentWidth, lineHeight, { fontSize: 11 });
        y += 4;
        y = addWrappedText(doc, `${translatedContent.labels.reportType}: ${translatedContent.reportType}`, marginLeft, y, contentWidth, lineHeight, { fontSize: 11 });
        y += 4;
        y = addWrappedText(doc, `${translatedContent.labels.generatedOn}: ${reportDate}`, marginLeft, y, contentWidth, lineHeight, { fontSize: 11 });
        y += 10;

        y = addSectionHeading(doc, translatedContent.labels.healthScore, y);
        y += 2;
        y = addWrappedText(doc, `${translatedContent.labels.healthScore}: ${analysis.health_score ?? 0}`, marginLeft + 4, y, contentWidth, lineHeight, { fontSize: 11 });
        y += 2;
        y = addWrappedText(doc, `${translatedContent.labels.riskLevel}: ${translatedContent.riskLevel}`, marginLeft + 4, y, contentWidth, lineHeight, { fontSize: 11 });
        y += 10;

        y = addSectionHeading(doc, translatedContent.labels.summary, y);
        y += 2;
        translatedContent.summaryItems.forEach((item) => {
            y = addWrappedText(doc, `• ${item}`, marginLeft + 4, y, contentWidth - 8, lineHeight, { fontSize: 11 });
            y += 3;
        });
        y += 6;

        y = addSectionHeading(doc, translatedContent.labels.parameters, y);
        y += 2;
        translatedContent.parameterItems.forEach((item) => {
            y = addWrappedText(doc, `• ${item}`, marginLeft + 4, y, contentWidth - 8, lineHeight, { fontSize: 11 });
            y += 3;
        });
        y += 6;

        y = addSectionHeading(doc, translatedContent.labels.recommendations, y);
        y += 2;
        translatedContent.recommendationItems.forEach((item) => {
            y = addWrappedText(doc, `• ${item}`, marginLeft + 4, y, contentWidth - 8, lineHeight, { fontSize: 11 });
            y += 3;
        });

        const fileName = `aarogya-ai-report-${targetLang}-${new Date().toISOString().slice(0, 10)}.pdf`;
        doc.save(fileName);

        if (downloadStatus) {
            downloadStatus.textContent = `Downloaded ${targetLang === "en" ? "English" : targetLang.toUpperCase()} report.`;
        }
    } catch (error) {
        console.error("PDF download failed.", error);
        if (downloadStatus) {
            downloadStatus.textContent = "Unable to prepare the PDF. Please try again.";
        }
    }
}

initTheme();

const storedAnalysis = getStoredAnalysis();

if (storedAnalysis) {
    renderDashboardAnalysis(storedAnalysis);
}

const viewParam = new URLSearchParams(window.location.search).get("view");
if (viewParam === "upload" && fileInput) {
    setTimeout(() => {
        switchView("dashboard");
        openReportPicker();
    }, 220);
}

document.querySelectorAll(".sidebar li[data-view]").forEach((item) => {
    item.addEventListener("click", () => {
        const view = item.getAttribute("data-view");

        if (view === "upload") {
            return;
        }

        if (view === "download") {
            switchView("download");
            return;
        }

        switchView(view);
    });
});

document.querySelectorAll(".translationBtn").forEach((button) => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".translationBtn").forEach((btn) => btn.classList.remove("active"));
        button.classList.add("active");
        translateContent(button.getAttribute("data-lang"));
    });
});

document.querySelectorAll(".themeOption").forEach((button) => {
    button.addEventListener("click", () => {
        applyTheme(button.getAttribute("data-theme"));
    });
});

document.querySelectorAll(".downloadLanguageBtn").forEach((button) => {
    button.addEventListener("click", () => {
        document.querySelectorAll(".downloadLanguageBtn").forEach((item) => item.classList.remove("active"));
        button.classList.add("active");
        if (downloadStatus) {
            downloadStatus.textContent = `Selected language: ${button.textContent}`;
        }
    });
});

if (downloadPdfBtn) {
    downloadPdfBtn.addEventListener("click", () => {
        downloadReport();
    });
}

if (logoutBtn) {
    logoutBtn.addEventListener("click", () => {
        clearAuthSession();
        window.location.href = "login.html";
    });
}

if (input) {
    input.addEventListener("keydown", async function (e) {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();

            if (!requireAuth()) return;

            const message = input.value.trim();

            if (message === "") return;

            addUserMessage(message);
            input.value = "";
            addBotTyping();

            try {
                        const response = await authenticatedFetch("http://127.0.0.1:8000/chat", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({
                        question: message
                    })
                });

                const data = await response.json();
                removeTyping();
                addBotMessage(data.answer);
            } catch (error) {
                removeTyping();
                addBotMessage(error.message || "Unable to connect to Aarogya AI.");
            }
        }
    });
}

// ===============================
// Upload Medical Report
// ===============================

if (uploadBtn && fileInput) {
    uploadBtn.addEventListener("click", () => {
        openReportPicker();
    });

    fileInput.addEventListener("change", () => {
        uploadSelectedFile();
    });
}