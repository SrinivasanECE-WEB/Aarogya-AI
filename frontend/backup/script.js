
async function uploadFile() {

    const fileInput = document.getElementById("fileInput");
    const file = fileInput.files[0];
    document.getElementById("selectedFile").innerHTML = file.name;

    if (!file) {
        alert("Please select a file");
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    document.getElementById("result").innerHTML = `
        <div class="result-card">
            <h2>⏳ Analyzing Medical Report...</h2>
            <p>Please wait while Aarogya AI reviews your report.</p>
        </div>
    `;

    try {

        const response = await fetch(
            "https://aarogya-ai-htpq.onrender.com/upload",
            {
                method: "POST",
                body: formData
            }
        );

        const data = await response.json();

if(data.status === "error"){

    document.getElementById("result").innerHTML = `
    <div class="result-card">
        <h2>❌ Error</h2>
        <p>${data.message}</p>
    </div>
    `;

    return;
}

// Health Score Demo
let score = 98;

document.getElementById("healthScore").innerHTML = score;

        document.getElementById("result").innerHTML = `

        <div class="result-card">

            <h2>📄 Analysis Result</h2>

            <p>
                <strong>File:</strong>
                ${data.filename}
            </p>

            <br>

            <div class="summary-box">

                <h3>📋 AI Summary</h3>

                <br>

                ${data.ai_summary.trim().replace(/\n/g,"<br>")}

            </div>

        </div>

        `;

    }
    catch(error){

        document.getElementById("result").innerHTML = `
        <div class="result-card">

            <h2>❌ Error</h2>

            <p>${error}</p>

        </div>
        `;
    }
}

// ===========================
// REAL AI CHAT
// ===========================

document.getElementById("chatBtn").addEventListener("click", async () => {

    const input = document.getElementById("chatInput");

    const chatBox = document.getElementById("chatBox");

    const question = input.value.trim();

    if(question === ""){
        return;
    }

    chatBox.innerHTML += `
    <div class="user-message">
        👤 ${question}
    </div>
`;
    input.value = "";

    chatBox.innerHTML += `
    <div class="ai-message" id="typing">
        🤖 Typing...
    </div>
`;

    chatBox.scrollTop = chatBox.scrollHeight;

    try {

        const response = await fetch(
            "https://aarogya-ai-htpq.onrender.com/chat",
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    question: question
                })
            }
        );

        const data = await response.json();

        document.getElementById("typing").remove();

        chatBox.innerHTML += `
    <div class="ai-message">
        🤖 ${data.answer
        .replace(/\*\*/g,"")
        .replace(/\n/g,"<br>")}
    </div>
`;

        chatBox.scrollTop = chatBox.scrollHeight;

    }
    catch(error){

        document.getElementById("typing").remove();

        chatBox.innerHTML += `
            <p style="color:red;">
                Error connecting to AI
            </p>
        `;
    }

});
document.getElementById("fileInput").addEventListener("change", function(){

    if(this.files.length>0){

        document.getElementById("selectedFile").innerHTML=this.files[0].name;

    }

});
