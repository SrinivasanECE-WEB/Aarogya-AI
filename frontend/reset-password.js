// ================================
// Aarogya AI - Reset Password
// ================================

const resetForm = document.getElementById("resetForm");
const newPasswordInput = document.getElementById("newPassword");
const confirmPasswordInput = document.getElementById("confirmPassword");
const resetSubtitle = document.getElementById("resetSubtitle");
const formMessage = document.getElementById("formMessage");
const resetBtn = document.getElementById("resetBtn");

const EYE_SVG =
    '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF_SVG =
    '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/></svg>';

function extractAndScrubResetToken() {
    const rawHash = window.location.hash || "";
    const hadQueryToken = /(?:^|[?&])token=/.test(window.location.search || "");
    let rawToken = "";

    // Accept reset tokens ONLY from URL fragment (#token=...), never query parameters
    if (rawHash.startsWith("#")) {
        const hashParams = new URLSearchParams(rawHash.slice(1));
        rawToken = (hashParams.get("token") || "").trim();
    }

    // Immediately scrub fragment or query string from address bar & history before any API call
    if ((window.location.hash || window.location.search) && window.history && typeof window.history.replaceState === "function") {
        window.history.replaceState({}, document.title, window.location.pathname);
    }

    if (!rawToken) {
        return { token: "", errorReason: hadQueryToken ? "query_rejected" : "missing" };
    }

    if (!/^[A-Za-z0-9_-]{16,256}$/.test(rawToken)) {
        return { token: "", errorReason: "malformed" };
    }

    return { token: rawToken, errorReason: null };
}

const { token: resetToken, errorReason: tokenErrorReason } = extractAndScrubResetToken();

function showMessage(message, isError = false) {
    if (!formMessage) return;
    formMessage.textContent = message;
    formMessage.style.color = isError ? "#dc2626" : "#15803d";
}

function setFormEnabled(enabled) {
    if (newPasswordInput) newPasswordInput.disabled = !enabled;
    if (confirmPasswordInput) confirmPasswordInput.disabled = !enabled;
    if (resetBtn) resetBtn.disabled = !enabled;
}

// Show / Hide password toggles (inline SVG — zero external CDN dependency)
document.querySelectorAll(".togglePassword[data-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-target");
        const field = document.getElementById(targetId);
        if (!field) return;

        if (field.type === "password") {
            field.type = "text";
            btn.innerHTML = EYE_OFF_SVG;
        } else {
            field.type = "password";
            btn.innerHTML = EYE_SVG;
        }
    });
});

async function validateResetTokenOnLoad() {
    if (!resetToken) {
        if (resetSubtitle) resetSubtitle.textContent = "Invalid reset link";
        const msg = tokenErrorReason === "malformed" || tokenErrorReason === "query_rejected"
            ? "Invalid or malformed password reset link. Please request a new password reset link."
            : "No reset token was provided. Please request a new password reset link.";
        showMessage(msg, true);
        setFormEnabled(false);
        return;
    }

    setFormEnabled(false);
    try {
        const response = await fetch(`${API_BASE}/reset-password/validate`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ token: resetToken })
        });
        const data = await response.json();

        if (!response.ok || !data.valid) {
            if (resetSubtitle) resetSubtitle.textContent = "Link invalid or expired";
            showMessage(data.detail || "This password reset link is invalid or has expired.", true);
            return;
        }

        if (resetSubtitle) resetSubtitle.textContent = "Enter your new password below";
        setFormEnabled(true);
    } catch {
        if (resetSubtitle) resetSubtitle.textContent = "Connection error";
        showMessage("Unable to verify reset link right now. Please try again.", true);
    }
}

if (resetForm) {
    resetForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const newPassword = newPasswordInput?.value || "";
        const confirmPassword = confirmPasswordInput?.value || "";

        if (newPassword !== newPassword.trim()) {
            showMessage("Password must not start or end with spaces.", true);
            return;
        }

        if (newPassword.length < 8) {
            showMessage("Password must be at least 8 characters long.", true);
            return;
        }

        if (new TextEncoder().encode(newPassword).length > 72) {
            showMessage("Password must not exceed 72 bytes.", true);
            return;
        }

        if (!confirmPassword || newPassword !== confirmPassword) {
            showMessage("Passwords do not match.", true);
            return;
        }

        if (resetBtn) {
            resetBtn.disabled = true;
            resetBtn.textContent = "Updating Password...";
        }
        showMessage("Resetting your password...");

        try {
            const response = await fetch(`${API_BASE}/reset-password`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    token: resetToken,
                    new_password: newPassword,
                    confirm_password: confirmPassword
                })
            });

            const data = await response.json();

            if (!response.ok) {
                showMessage(data.detail || "Unable to reset password. Please request a new link.", true);
                if (resetBtn) {
                    resetBtn.disabled = false;
                    resetBtn.textContent = "Reset Password";
                }
                return;
            }

            // Clear any cached stale session on this browser
            localStorage.removeItem("access_token");
            localStorage.removeItem("token");
            localStorage.removeItem("authToken");
            localStorage.removeItem("user");
            localStorage.removeItem("analysis");
            sessionStorage.clear();

            showMessage("Password reset successful! Redirecting to login...");
            setFormEnabled(false);

            setTimeout(() => {
                window.location.href = "login.html?success=Password+reset+successful.+Please+login+with+your+new+password.";
            }, 1500);
        } catch {
            showMessage("Unable to connect to the server. Please try again.", true);
            if (resetBtn) {
                resetBtn.disabled = false;
                resetBtn.textContent = "Reset Password";
            }
        }
    });
}

validateResetTokenOnLoad();
