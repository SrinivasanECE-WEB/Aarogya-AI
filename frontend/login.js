// ================================
// Aarogya AI Login
// ================================

// Elements
const loginForm = document.getElementById("loginForm");
const email = document.getElementById("email");
const password = document.getElementById("password");
const togglePassword = document.getElementById("togglePassword");
const formMessage = document.createElement("p");

if (loginForm) {
    formMessage.className = "subtitle";
    formMessage.style.marginTop = "10px";
    formMessage.style.marginBottom = "18px";
    loginForm.insertBefore(formMessage, loginForm.querySelector(".loginBtn"));
}

function showMessage(message, isError = false) {
    if (!formMessage) return;

    formMessage.textContent = message;
    formMessage.style.color = isError ? "#dc2626" : "#15803d";
}

function getRedirectTarget() {
    const params = new URLSearchParams(window.location.search);
    const redirect = params.get("redirect") || params.get("next");
    return redirect || "dashboard.html";
}

function hasValidSession() {
    const token =
        localStorage.getItem("access_token") ||
        localStorage.getItem("token") ||
        localStorage.getItem("authToken") ||
        sessionStorage.getItem("access_token") ||
        sessionStorage.getItem("token") ||
        sessionStorage.getItem("authToken");
    const user = localStorage.getItem("user") || sessionStorage.getItem("user");
    return Boolean(token && user);
}

if (hasValidSession()) {
    window.location.href = getRedirectTarget();
}

// ------------------------------
// Show / Hide Password
// ------------------------------

if (togglePassword) {
    togglePassword.addEventListener("click", () => {
        if (password.type === "password") {
            password.type = "text";
            togglePassword.innerHTML = '<i data-lucide="eye-off"></i>';
        } else {
            password.type = "password";
            togglePassword.innerHTML = '<i data-lucide="eye"></i>';
        }

        lucide.createIcons();
    });
}

// ------------------------------
// Login
// ------------------------------

const loginParams = new URLSearchParams(window.location.search);
const urlSuccess = loginParams.get("success");
const urlMessage = loginParams.get("message");
if (urlSuccess) {
    showMessage(urlSuccess, false);
} else if (urlMessage) {
    showMessage(urlMessage, true);
}

if (loginForm) {
    loginForm.addEventListener("submit", async function (e) {
        e.preventDefault();

        const userEmail = email.value.trim();
        const userPassword = password.value.trim();

        if (userEmail === "" || userPassword === "") {
            showMessage("Please fill all fields.", true);
            return;
        }

        showMessage("Signing you in...");

        try {
            const response = await fetch(`${API_BASE}/login`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    email: userEmail,
                    password: userPassword
                })
            });

            const data = await response.json();

            if (!response.ok) {
                showMessage(data.detail || "Login failed. Please try again.", true);
                return;
            }

            const token = data.access_token;
            const user = JSON.stringify(data.user);

            localStorage.setItem("access_token", token);
            localStorage.setItem("token", token);
            localStorage.setItem("authToken", token);
            localStorage.setItem("user", user);
            sessionStorage.setItem("access_token", token);
            sessionStorage.setItem("token", token);
            sessionStorage.setItem("authToken", token);
            sessionStorage.setItem("user", user);

            showMessage("Login successful. Redirecting...");

            setTimeout(() => {
                window.location.href = getRedirectTarget();
            }, 600);
        } catch (error) {
            showMessage("Unable to connect to the server.", true);
            console.error(error);
        }
    });
}
