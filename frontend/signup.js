// ================================
// Aarogya AI Sign Up
// ================================

const signupForm = document.getElementById("signupForm");
const fullNameInput = document.getElementById("fullName");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const confirmPasswordInput = document.getElementById("confirmPassword");
const formMessage = document.getElementById("formMessage");

function showMessage(message, isError = false) {
    if (!formMessage) return;

    formMessage.textContent = message;
    formMessage.style.color = isError ? "#dc2626" : "#15803d";
}

if (signupForm) {
    signupForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const fullName = fullNameInput.value.trim();
        const email = emailInput.value.trim();
        const password = passwordInput.value;
        const confirmPassword = confirmPasswordInput.value;

        if (!fullName || !email || !password || !confirmPassword) {
            showMessage("Please fill in all fields.", true);
            return;
        }

        if (password.length < 8) {
            showMessage("Password must be at least 8 characters long.", true);
            return;
        }

        if (password !== confirmPassword) {
            showMessage("Passwords do not match.", true);
            return;
        }

        showMessage("Creating your account...");

        try {
            const response = await fetch("http://127.0.0.1:8000/signup", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    full_name: fullName,
                    email: email,
                    password: password
                })
            });

            const data = await response.json();

            if (!response.ok) {
                showMessage(data.detail || "Sign up failed.", true);
                return;
            }

            showMessage("Account created successfully. Redirecting to login...");

            setTimeout(() => {
                window.location.href = "login.html";
            }, 1000);
        } catch (error) {
            showMessage("Unable to connect to the server. Please try again.", true);
            console.error(error);
        }
    });
}
