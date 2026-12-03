// ================================
// Aarogya AI - Forgot Password
// ================================

const forgotForm = document.getElementById("forgotForm");
const emailInput = document.getElementById("email");
const formMessage = document.getElementById("formMessage");
const submitBtn = document.getElementById("submitBtn");

function showMessage(message, isError = false) {
    if (!formMessage) return;
    formMessage.textContent = message;
    formMessage.style.color = isError ? "#dc2626" : "#15803d";
}

if (forgotForm) {
    forgotForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const email = (emailInput?.value || "").trim();
        if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            showMessage("Please enter a valid email address.", true);
            return;
        }

        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.textContent = "Sending Reset Link...";
        }
        showMessage("Processing your request...");

        try {
            const response = await fetch(`${API_BASE}/forgot-password`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ email })
            });

            const data = await response.json();

            if (!response.ok) {
                showMessage(data.detail || "Unable to process your request. Please try again.", true);
                return;
            }

            showMessage(
                data.message || "If an account with that email exists, a password reset link has been sent."
            );
            forgotForm.reset();
        } catch (error) {
            showMessage("Unable to connect to the server. Please try again.", true);
            console.error(error);
        } finally {
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.textContent = "Send Reset Link";
            }
        }
    });
}
