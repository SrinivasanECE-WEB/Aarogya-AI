// =======================================
// Aarogya AI - Navbar auth state
// =======================================

function getAuthToken() {
    return localStorage.getItem("access_token") || localStorage.getItem("token") || localStorage.getItem("authToken") || sessionStorage.getItem("access_token") || sessionStorage.getItem("token") || sessionStorage.getItem("authToken");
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
        const name = user?.full_name || user?.name || user?.email || "User";
        welcomeMessage.textContent = `Welcome, ${name} 👋`;
    }
}

if (document.getElementById("navLogoutBtn")) {
    document.getElementById("navLogoutBtn").addEventListener("click", function (event) {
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

    const token = localStorage.getItem("access_token") || localStorage.getItem("token") || localStorage.getItem("authToken") || sessionStorage.getItem("access_token") || sessionStorage.getItem("token") || sessionStorage.getItem("authToken");

    if (!token) {
        window.location.href = "login.html?redirect=dashboard.html%3Fview%3Dupload";
        return;
    }

    document.getElementById("selectedFile").innerHTML = file.name;

    const result = document.getElementById("result");

    const formData = new FormData();

    formData.append("file", file);

    // Beautiful Loading Screen

    result.innerHTML = `
    <div class="result-card">

        <h2>🧠 Aarogya AI is Working...</h2>

        <br>

        <p id="loadingStep">
            📄 Uploading Report...
        </p>

    </div>
    `;

    const loadingStep = document.getElementById("loadingStep");

    setTimeout(() => {

        loadingStep.innerHTML = "🔍 Reading Medical Report...";

    },1000);

    setTimeout(() => {

        loadingStep.innerHTML = "🧠 AI is Understanding Your Report...";

    },2500);

    setTimeout(() => {

        loadingStep.innerHTML = "📊 Preparing Health Dashboard...";

    },4000);

    try{

        const response = await fetch(

        "https://aarogya-ai-htpq.onrender.com/upload",

            {

                method:"POST",

                headers:{

                    "Authorization": `Bearer ${token}`

                },

                body:formData

            }

        );

        const data = await response.json();

        if(response.status === 401 || response.status === 403){

            localStorage.removeItem("access_token");
            localStorage.removeItem("token");
            localStorage.removeItem("authToken");
            localStorage.removeItem("user");
            sessionStorage.removeItem("access_token");
            sessionStorage.removeItem("token");
            sessionStorage.removeItem("authToken");
            sessionStorage.removeItem("user");
            window.location.href = "login.html?message=Session expired. Please login again.";
            return;

        }

        if(data.status==="error"){

            result.innerHTML=`
            <div class="result-card">

                <h2>❌ Error</h2>

                <p>${data.message}</p>

            </div>
            `;

            return;

        }

        // Save AI Result

        localStorage.setItem(

            "analysis",

            JSON.stringify(data.analysis)

        );

        // Small Delay

        setTimeout(()=>{

            window.location.href="dashboard.html?view=upload";

        },1200);

    }

    catch(error){

        result.innerHTML=`
        <div class="result-card">

            <h2>❌ Connection Error</h2>

            <p>

                Unable to connect to Aarogya AI.

            </p>

        </div>
        `;

    }

}
// =======================================
// Aarogya AI - AI Chat
// =======================================

const chatBtn = document.getElementById("chatBtn");

if(chatBtn){

chatBtn.addEventListener("click",sendMessage);

}

const chatInput=document.getElementById("chatInput");

if(chatInput){

chatInput.addEventListener("keydown",function(e){

if(e.key==="Enter"){

e.preventDefault();

sendMessage();

}

});

}

async function sendMessage(){

const input=document.getElementById("chatInput");

const chatBox=document.getElementById("chatBox");

const question=input.value.trim();

if(question==="") return;

chatBox.innerHTML+=`
<div class="user-message">
👤 ${question}
</div>
`;

input.value="";

chatBox.innerHTML+=`
<div class="ai-message" id="typing">
🤖 Thinking...
</div>
`;

chatBox.scrollTop=chatBox.scrollHeight;

try{

const response=await fetch(
"https://aarogya-ai-htpq.onrender.com/chat",

{

method:"POST",

headers:{
"Content-Type":"application/json",
"Authorization": `Bearer ${localStorage.getItem("access_token") || localStorage.getItem("token") || localStorage.getItem("authToken") || sessionStorage.getItem("access_token") || sessionStorage.getItem("token") || sessionStorage.getItem("authToken")}`
},

body:JSON.stringify({
question:question
})

}

);

const data=await response.json();

const typing=document.getElementById("typing");

if(typing) typing.remove();

chatBox.innerHTML+=`
<div class="ai-message">
🤖 ${data.answer
.replace(/\*\*/g,"")
.replace(/\n/g,"<br>")}
</div>
`;

chatBox.scrollTop=chatBox.scrollHeight;

}

catch(error){

const typing=document.getElementById("typing");

if(typing) typing.remove();

chatBox.innerHTML+=`
<div class="ai-message">
❌ Unable to connect to Aarogya AI.
</div>
`;

}

}

// =======================================
// File Name Preview
// =======================================

const fileInput=document.getElementById("fileInput");

if(fileInput){

fileInput.addEventListener("change",function(){

if(this.files.length>0){

document.getElementById("selectedFile").innerHTML=this.files[0].name;

}

});

}