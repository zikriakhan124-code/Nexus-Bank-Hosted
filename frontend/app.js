import "./loan.js";
import { auth, db } from "./firebase.js";

import {
    createUserWithEmailAndPassword,
    signInWithEmailAndPassword,
    signOut,
    onAuthStateChanged,
    updateProfile
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";

import {
    doc,
    getDoc,
    setDoc
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";

const API_URL = "https://foods-leaders-bull-journalists.trycloudflare.com";

// ==================================================
// DOM ELEMENTS
// ==================================================

const authSection = document.getElementById("auth-section");
const dashboard = document.getElementById("dashboard");

const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");

const loginTab = document.getElementById("login-tab");
const registerTab = document.getElementById("register-tab");
const authMessage = document.getElementById("auth-message");

const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatMessages = document.getElementById("chat-messages");
const welcomePanel = document.getElementById("welcome-panel");
const chatContent = document.getElementById("chat-content");

const logoutButton = document.getElementById("logout-button");
const newChatButton = document.getElementById("new-chat-button");

const customerName = document.getElementById("customer-name");
const userAvatar = document.getElementById("user-avatar");
const sendButton = document.getElementById("send-button");

// ==================================================
// APPLICATION STATE
// ==================================================

let currentCustomer = null;

let accountStep = null;
let selectedAccountType = null;

let transactionStep = null;
let pendingTransferAccount = null;
let pendingRecipientName = null;

let isSending = false;

// ==================================================
// GENERAL HELPERS
// ==================================================

async function getIdToken() {
    if (!auth.currentUser) {
        throw new Error("Please sign in again.");
    }

    return await auth.currentUser.getIdToken();
}

async function readApiResponse(response) {
    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error("The server returned an invalid response.");
    }

    if (!response.ok) {
        const detail = data.detail;

        throw new Error(
            typeof detail === "string"
                ? detail
                : detail
                    ? JSON.stringify(detail)
                    : "Request failed. Please try again."
        );
    }

    return data;
}

function showLoginScreen() {
    authSection.hidden = false;
    dashboard.hidden = true;
}

function showChatScreen() {
    authSection.hidden = true;
    dashboard.hidden = false;
}

function showAuthMessage(message, success = false) {
    authMessage.textContent = message;
    authMessage.style.color = success ? "#16845b" : "#d04444";
}

function resetConversationState() {
    accountStep = null;
    selectedAccountType = null;
    transactionStep = null;
    pendingTransferAccount = null;
    pendingRecipientName = null;
}

// ==================================================
// PAYMENT SUCCESS STYLES
// ==================================================

function addPaymentStyles() {
    if (document.getElementById("payment-success-styles")) return;

    const style = document.createElement("style");
    style.id = "payment-success-styles";

    style.textContent = `
        .payment-success-row {
            display: flex;
            justify-content: center;
            margin: 22px 0;
            animation: paymentFadeIn 0.4s ease;
        }

        .payment-success-card {
            width: min(320px, 90%);
            padding: 24px 20px;
            border-radius: 18px;
            background: #ffffff;
            border: 1px solid #d8eee2;
            box-shadow: 0 8px 28px rgba(0,0,0,0.08);
            text-align: center;
        }

        .payment-success-circle {
            width: 76px;
            height: 76px;
            margin: 0 auto 14px;
            border-radius: 50%;
            background: #e4f8ed;
            display: flex;
            align-items: center;
            justify-content: center;
            animation: paymentPop 0.55s cubic-bezier(.18,.89,.32,1.4);
        }

        .payment-success-check {
            width: 34px;
            height: 34px;
            fill: none;
            stroke: #16a765;
            stroke-width: 4;
            stroke-linecap: round;
            stroke-linejoin: round;
            stroke-dasharray: 50;
            stroke-dashoffset: 50;
            animation: paymentDrawCheck 0.55s 0.25s ease forwards;
        }

        .payment-success-title {
            color: #168c53;
            font-size: 19px;
            font-weight: 700;
            margin-bottom: 7px;
        }

        .payment-success-amount {
            color: #222;
            font-size: 23px;
            font-weight: 700;
            margin: 10px 0;
        }

        .payment-success-detail {
            color: #777;
            font-size: 13px;
            line-height: 1.6;
        }

        @keyframes paymentPop {
            0% { transform: scale(0.2); opacity: 0; }
            70% { transform: scale(1.12); opacity: 1; }
            100% { transform: scale(1); }
        }

        @keyframes paymentDrawCheck {
            to { stroke-dashoffset: 0; }
        }

        @keyframes paymentFadeIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
    `;

    document.head.appendChild(style);
}

addPaymentStyles();

// ==================================================
// PAYMENT SOUND
// ==================================================

function playPaymentSound() {
    try {
        const AudioContext =
            window.AudioContext || window.webkitAudioContext;

        if (!AudioContext) return;

        const audioContext = new AudioContext();
        const oscillator = audioContext.createOscillator();
        const gain = audioContext.createGain();

        oscillator.connect(gain);
        gain.connect(audioContext.destination);

        oscillator.type = "sine";

        const now = audioContext.currentTime;

        oscillator.frequency.setValueAtTime(880, now);
        oscillator.frequency.exponentialRampToValueAtTime(
            1320,
            now + 0.16
        );

        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(0.16, now + 0.025);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.55);

        oscillator.start(now);
        oscillator.stop(now + 0.58);

        oscillator.onended = () => audioContext.close();

    } catch (error) {
        console.warn("Payment sound unavailable:", error);
    }
}

// ==================================================
// PAYMENT SUCCESS DISPLAY
// ==================================================

function showPaymentSuccess(amount, recipientName, accountNumber) {
    const row = document.createElement("div");
    row.className = "payment-success-row";

    const card = document.createElement("div");
    card.className = "payment-success-card";

    const circle = document.createElement("div");
    circle.className = "payment-success-circle";

    const svg = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "svg"
    );

    svg.setAttribute("viewBox", "0 0 40 40");
    svg.setAttribute("class", "payment-success-check");

    const path = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "path"
    );

    path.setAttribute("d", "M8 21 L16 29 L33 11");

    svg.appendChild(path);
    circle.appendChild(svg);

    const title = document.createElement("div");
    title.className = "payment-success-title";
    title.textContent = "Payment Successful!";

    const amountElement = document.createElement("div");
    amountElement.className = "payment-success-amount";
    amountElement.textContent =
        `PKR ${Number(amount).toLocaleString()}`;

    const detail = document.createElement("div");
    detail.className = "payment-success-detail";

    const lastFour = String(accountNumber || "").slice(-4);

    detail.textContent =
        `Sent to ${recipientName} · Account ****${lastFour}`;

    card.append(circle, title, amountElement, detail);
    row.appendChild(card);
    chatMessages.appendChild(row);

    chatContent.scrollTop = chatContent.scrollHeight;

    playPaymentSound();
}

// ==================================================
// AUTHENTICATION TABS
// ==================================================

function showLoginTab() {
    loginForm.hidden = false;
    registerForm.hidden = true;

    loginTab.classList.add("active");
    registerTab.classList.remove("active");

    showAuthMessage("");
}

function showRegisterTab() {
    loginForm.hidden = true;
    registerForm.hidden = false;

    loginTab.classList.remove("active");
    registerTab.classList.add("active");

    showAuthMessage("");
}

loginTab.addEventListener("click", showLoginTab);
registerTab.addEventListener("click", showRegisterTab);

// ==================================================
// LOGIN
// ==================================================

loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const email =
        document.getElementById("login-email").value.trim();

    const password =
        document.getElementById("login-password").value;

    const button =
        loginForm.querySelector("button[type='submit']");

    button.disabled = true;
    button.textContent = "Signing in...";

    try {
        await signInWithEmailAndPassword(auth, email, password);

        loginForm.reset();
        showAuthMessage("");

    } catch (error) {
        showAuthMessage(error.message);

    } finally {
        button.disabled = false;
        button.textContent = "Sign in";
    }
});

// ==================================================
// REGISTRATION
// ==================================================

registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const name =
        document.getElementById("register-name").value.trim();

    const email =
        document.getElementById("register-email").value.trim();

    const password =
        document.getElementById("register-password").value;

    const button =
        registerForm.querySelector("button[type='submit']");

    button.disabled = true;
    button.textContent = "Creating account...";

    try {
        const result = await createUserWithEmailAndPassword(
            auth,
            email,
            password
        );

        await updateProfile(result.user, {
            displayName: name
        });

        await setDoc(doc(db, "customers", result.user.uid), {
            name,
            email,
            createdAt: new Date().toISOString()
        });

        registerForm.reset();

        showAuthMessage("Account created successfully!", true);

    } catch (error) {
        showAuthMessage(error.message);

    } finally {
        button.disabled = false;
        button.textContent = "Create account";
    }
});

// ==================================================
// CUSTOMER PROFILE
// ==================================================

async function loadCustomerProfile(user) {
    try {
        const customerRef = doc(db, "customers", user.uid);
        const customerSnapshot = await getDoc(customerRef);

        let name = user.displayName || user.email || "Customer";

        if (customerSnapshot.exists()) {
            name = customerSnapshot.data().name || name;
        }

        currentCustomer = {
            uid: user.uid,
            name,
            email: user.email
        };

        customerName.textContent = name;
        userAvatar.textContent = name.charAt(0).toUpperCase();

    } catch (error) {
        console.error("Profile error:", error);

        currentCustomer = {
            uid: user.uid,
            name: user.displayName || "Customer",
            email: user.email
        };

        customerName.textContent = currentCustomer.name;
        userAvatar.textContent =
            currentCustomer.name.charAt(0).toUpperCase();
    }
}

// ==================================================
// AUTH STATE
// ==================================================

onAuthStateChanged(auth, async (user) => {
    if (user) {
        showChatScreen();
        await loadCustomerProfile(user);
    } else {
        currentCustomer = null;
        resetConversationState();
        showLoginScreen();
    }
});

// ==================================================
// LOGOUT
// ==================================================

logoutButton.addEventListener("click", async () => {
    try {
        await signOut(auth);

        chatMessages.innerHTML = "";
        welcomePanel.hidden = false;

        resetConversationState();

    } catch (error) {
        console.error("Logout error:", error);
        alert("Could not log out. Please try again.");
    }
});

// ==================================================
// CHAT MESSAGE DISPLAY
// ==================================================

function addMessage(message, sender) {
    const row = document.createElement("div");
    row.className = `message-row ${sender}`;

    if (sender === "assistant") {
        const avatar = document.createElement("div");
        avatar.className = "message-avatar";
        avatar.textContent = "✦";
        row.appendChild(avatar);
    }

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    bubble.textContent = String(message ?? "");

    row.appendChild(bubble);
    chatMessages.appendChild(row);

    welcomePanel.hidden = true;
    chatContent.scrollTop = chatContent.scrollHeight;
}

// ==================================================
// TEXTAREA
// ==================================================

function resizeChatInput() {
    chatInput.style.height = "auto";

    const maxHeight = 150;

    chatInput.style.height =
        `${Math.min(chatInput.scrollHeight, maxHeight)}px`;
}

chatInput.addEventListener("input", resizeChatInput);

chatInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();

        if (!isSending) {
            chatForm.requestSubmit();
        }
    }
});

// ==================================================
// KYC REQUEST DETECTION
// ==================================================

function isKYCRequest(message) {
    const text = message.toLowerCase().trim();

    return (
        /^(re-?verify|verify|kyc)$/i.test(text) ||
        text.includes("reverify") ||
        text.includes("re-verify") ||
        text.includes("kyc") ||
        text.includes("verify my identity") ||
        text.includes("verify identity") ||
        text.includes("verify my cnic") ||
        text.includes("cnic verification") ||
        text.includes("identity verification") ||
        text.includes("upload my cnic") ||
        text.includes("verify documents")
    );
}

async function getKYCStatus() {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/kyc/status`, {
        headers: {
            Authorization: `Bearer ${token}`
        }
    });

    return await readApiResponse(response);
}

function showKYCConfirmation() {
    const row = document.createElement("div");
    row.className = "message-row assistant";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "✦";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";
    bubble.style.padding = "16px";

    const question = document.createElement("p");
    question.textContent = "Your KYC is already verified. Are you sure you want to perform KYC verification again?";
    question.style.margin = "0 0 14px";

    const yesButton = document.createElement("button");
    yesButton.type = "button";
    yesButton.textContent = "Yes, Re-verify";
    yesButton.style.cssText = "margin-right:8px;padding:9px 14px;border:0;border-radius:7px;background:#f4c400;color:#222;font-weight:700;cursor:pointer;";

    const noButton = document.createElement("button");
    noButton.type = "button";
    noButton.textContent = "No, Keep Verified";
    noButton.style.cssText = "padding:9px 14px;border:1px solid #ccc;border-radius:7px;background:#fff;color:#222;font-weight:600;cursor:pointer;";

    yesButton.addEventListener("click", () => {
        yesButton.disabled = true;
        noButton.disabled = true;
        addMessage("Yes, I want to re-verify my identity.", "user");
        addMessage("Please upload a new front-side CNIC image to begin re-verification.", "assistant");
        showKYCUpload(true);
    });

    noButton.addEventListener("click", () => {
        yesButton.disabled = true;
        noButton.disabled = true;
        addMessage("No, keep my current verification.", "user");
        addMessage("No problem. Your existing KYC status remains Verified. Nothing has been changed.", "assistant");
    });

    bubble.append(question, yesButton, noButton);
    row.append(avatar, bubble);
    chatMessages.appendChild(row);
    welcomePanel.hidden = true;
    chatContent.scrollTop = chatContent.scrollHeight;
}

// ==================================================
// KYC RESULT DISPLAY HELPERS
// ==================================================

function addKYCResultLine(container, label, value) {
    const line = document.createElement("p");
    line.style.margin = "5px 0";
    line.style.fontSize = "13px";
    line.textContent = `${label}: ${value || "Not detected"}`;
    container.appendChild(line);
}

function addKYCCheckLine(container, label, passed) {
    const line = document.createElement("p");
    line.style.margin = "5px 0";
    line.style.fontSize = "13px";
    line.textContent =
        `${passed ? "✓" : "✗"} ${label}: ${passed ? "Matched" : "Not matched"}`;
    line.style.color = passed ? "#168c53" : "#d04444";
    container.appendChild(line);
}

// ==================================================
// KYC UPLOAD INTERFACE - FRONT SIDE ONLY
// ==================================================

function showKYCUpload(reverify = false) {
    const row = document.createElement("div");
    row.className = "message-row assistant";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "✦";

    const bubble = document.createElement("div");
    bubble.className = "message-bubble";

    bubble.style.width = "min(420px, 100%)";
    bubble.style.padding = "18px";

    const heading = document.createElement("h3");
    heading.textContent = reverify ? "KYC Re-verification" : "Identity Verification";
    heading.style.margin = "0 0 8px";

    const description = document.createElement("p");
    description.textContent = reverify
        ? "Upload a new, clear image of the FRONT side of your CNIC. Your new result will replace the previous KYC result. The back side and address are not required."
        : "Upload a clear image of the FRONT side of your CNIC. Our OCR system will extract your CNIC number, full name and date of birth, then compare them with the project's simulated NADRA database. The back side and address are not required.";

    description.style.fontSize = "13px";
    description.style.lineHeight = "1.6";

    const frontLabel = document.createElement("label");
    frontLabel.textContent = "CNIC Front Side";
    frontLabel.style.display = "block";
    frontLabel.style.marginTop = "16px";
    frontLabel.style.fontWeight = "600";

    const frontInput = document.createElement("input");
    frontInput.type = "file";
    frontInput.accept = "image/jpeg,image/png";
    frontInput.style.display = "block";
    frontInput.style.marginTop = "8px";
    frontInput.style.width = "100%";

    const preview = document.createElement("img");
    preview.alt = "CNIC front-side preview";
    preview.style.display = "none";
    preview.style.maxWidth = "100%";
    preview.style.maxHeight = "190px";
    preview.style.objectFit = "contain";
    preview.style.marginTop = "12px";
    preview.style.borderRadius = "8px";

    frontInput.addEventListener("change", () => {
        const file = frontInput.files[0];

        if (!file) {
            preview.style.display = "none";
            preview.removeAttribute("src");
            return;
        }

        const allowedTypes = ["image/jpeg", "image/png"];

        if (!allowedTypes.includes(file.type)) {
            preview.style.display = "none";
            status.textContent = "Please select a JPG or PNG image.";
            status.style.color = "#d04444";
            frontInput.value = "";
            return;
        }

        if (file.size > 5 * 1024 * 1024) {
            preview.style.display = "none";
            status.textContent = "The image must be 5 MB or smaller.";
            status.style.color = "#d04444";
            frontInput.value = "";
            return;
        }

        preview.src = URL.createObjectURL(file);
        preview.style.display = "block";

        status.textContent = "Image selected. Ready for verification.";
        status.style.color = "#168c53";
    });

    const status = document.createElement("p");
    status.style.fontSize = "13px";
    status.style.marginTop = "12px";

    const verifyButton = document.createElement("button");
    verifyButton.type = "button";
    verifyButton.textContent = reverify ? "Re-verify My Identity" : "Verify My Identity";
    verifyButton.style.marginTop = "12px";
    verifyButton.style.padding = "11px 18px";
    verifyButton.style.border = "none";
    verifyButton.style.borderRadius = "8px";
    verifyButton.style.background = "#f4c400";
    verifyButton.style.color = "#222";
    verifyButton.style.fontWeight = "700";
    verifyButton.style.cursor = "pointer";

    verifyButton.addEventListener("click", async () => {
        const frontFile = frontInput.files[0];

        if (!frontFile) {
            status.textContent =
                "Please select the front-side CNIC image.";
            status.style.color = "#d04444";
            return;
        }

        const allowedTypes = ["image/jpeg", "image/png"];

        if (!allowedTypes.includes(frontFile.type)) {
            status.textContent = "Please upload a JPG or PNG image.";
            status.style.color = "#d04444";
            return;
        }

        if (frontFile.size > 5 * 1024 * 1024) {
            status.textContent = "The image must be 5 MB or smaller.";
            status.style.color = "#d04444";
            return;
        }

        verifyButton.disabled = true;
        verifyButton.textContent = "Verifying...";

        status.textContent =
            "Uploading the CNIC front image and extracting details. Please wait...";
        status.style.color = "#777";

        const previousResult = bubble.querySelector(".kyc-result");
        if (previousResult) previousResult.remove();

        try {
            const token = await getIdToken();

            const formData = new FormData();

            formData.append("front_image", frontFile);
            formData.append("reverify", reverify ? "true" : "false");

            const response = await fetch(`${API_URL}/kyc/verify`, {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${token}`
                },
                body: formData
            });

            const data = await readApiResponse(response);

            const details = data.extractedDetails || {};
            const checks = data.checks || {};

            const result = document.createElement("div");
            result.className = "kyc-result";
            result.style.marginTop = "16px";
            result.style.padding = "14px";
            result.style.borderRadius = "10px";
            result.style.background = "#f7f7f7";
            result.style.lineHeight = "1.8";

            const title = document.createElement("h3");
            title.textContent =
                `Verification Status: ${data.status || "Unknown"}`;
            title.style.margin = "0 0 10px";

            if (data.status === "Verified") {
                title.style.color = "#168c53";
            } else if (data.status === "Rejected") {
                title.style.color = "#d04444";
            } else {
                title.style.color = "#b47b00";
            }

            const extractedTitle = document.createElement("strong");
            extractedTitle.textContent = "Extracted Details";

            const extractedList = document.createElement("div");

            addKYCResultLine(
                extractedList,
                "Full Name",
                details.fullName
            );

            addKYCResultLine(
                extractedList,
                "CNIC",
                details.cnic
            );

            addKYCResultLine(
                extractedList,
                "Date of Birth",
                details.dob
            );

            const checksTitle = document.createElement("strong");
            checksTitle.textContent = "Verification Checks";
            checksTitle.style.display = "block";
            checksTitle.style.marginTop = "12px";

            const checksList = document.createElement("div");

            addKYCCheckLine(
                checksList,
                "CNIC number",
                checks.cnic === true
            );

            addKYCCheckLine(
                checksList,
                "Full name",
                checks.fullName === true
            );

            addKYCCheckLine(
                checksList,
                "Date of birth",
                checks.dob === true
            );

            const resultMessage = document.createElement("p");
            resultMessage.textContent =
                data.message || "Verification process completed.";
            resultMessage.style.fontSize = "13px";
            resultMessage.style.marginTop = "12px";

            const note = document.createElement("p");
            note.textContent =
                data.note ||
                "Academic demonstration using a simulated NADRA database.";
            note.style.fontSize = "11px";
            note.style.color = "#777";
            note.style.marginTop = "10px";

            result.append(
                title,
                extractedTitle,
                extractedList,
                checksTitle,
                checksList,
                resultMessage,
                note
            );

            bubble.appendChild(result);

            status.textContent = "Verification completed.";
            status.style.color = "#168c53";

            if (data.status === "Verified") {
                reverify = true;
            }

            verifyButton.textContent = reverify ? "Re-verify Again" : "Verify Again";
            verifyButton.disabled = false;

        } catch (error) {
            console.error("KYC error:", error);

            status.textContent = error.message;
            status.style.color = "#d04444";

            verifyButton.disabled = false;
            verifyButton.textContent = reverify ? "Try Re-verification Again" : "Try Again";
        }

        chatContent.scrollTop = chatContent.scrollHeight;
    });

    bubble.append(
        heading,
        description,
        frontLabel,
        frontInput,
        preview,
        verifyButton,
        status
    );

    row.append(avatar, bubble);
    chatMessages.appendChild(row);

    welcomePanel.hidden = true;
    chatContent.scrollTop = chatContent.scrollHeight;
}

// ==================================================
// BALANCE INQUIRY
// ==================================================

async function checkBalance() {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/balance`, {
        headers: {
            Authorization: `Bearer ${token}`
        }
    });

    const data = await readApiResponse(response);

    return `Here are your account details:

Account Number: ${data.accountNumber}
Account Type: ${data.accountType}
Available Balance: ${data.currency} ${Number(data.balance).toLocaleString()}
Account Status: Active`;
}

// ==================================================
// ACCOUNT OPENING DETECTION
// ==================================================

function isAccountOpeningRequest(message) {
    const text = message.toLowerCase();

    return (
        text.includes("open an account") ||
        text.includes("open account") ||
        text.includes("open a bank account") ||
        text.includes("create an account") ||
        text.includes("create account") ||
        text.includes("new bank account") ||
        text.includes("account opening") ||
        text.includes("want to open")
    );
}

function startAccountOpening() {
    accountStep = "type";
    selectedAccountType = null;

    return `Certainly! I can help you open a new bank account.

Please select your preferred account type:

1. Savings Account
2. Current Account`;
}

// ==================================================
// ACCOUNT DETAILS PARSER
// ==================================================

function cleanValue(value) {
    return value
        .replace(/\*/g, "")
        .replace(/^[-•\s]+/, "")
        .trim();
}

function extractField(text, labels) {
    const lines = text.split(/\r?\n/);

    for (const line of lines) {
        const match = line.match(/^\s*[-•*\s]*([^:]+)\s*:\s*(.*)$/);

        if (!match) continue;

        const label = cleanValue(match[1])
            .toLowerCase()
            .replace(/[^a-z\s]/g, "")
            .trim();

        const value = cleanValue(match[2]);

        if (labels.includes(label) && value) {
            return value;
        }
    }

    return "";
}

function parseCustomerDetails(message) {
    const details = {
        fullName: extractField(message, [
            "name",
            "full name",
            "customer name"
        ]),

        cnic: extractField(message, [
            "cnic",
            "identity number",
            "id number"
        ]).replace(/\D/g, ""),

        dob: extractField(message, [
            "dob",
            "date of birth",
            "birth date"
        ]),

        phone: extractField(message, [
            "phone",
            "phone number",
            "mobile",
            "mobile number"
        ]),

        address: extractField(message, [
            "address",
            "residential address"
        ])
    };

    const cnicMatch = message.match(/\b\d{13}\b/);
    const dobMatch = message.match(/\b\d{4}-\d{2}-\d{2}\b/);
    const phoneMatch = message.match(/\b03\d{9}\b/);

    if (cnicMatch) details.cnic = cnicMatch[0];
    if (dobMatch) details.dob = dobMatch[0];
    if (phoneMatch) details.phone = phoneMatch[0];

    if (!details.fullName && cnicMatch) {
        details.fullName = message
            .slice(0, cnicMatch.index)
            .replace(/[,;:\-\s]+$/, "")
            .trim();
    }

    if (!details.address && phoneMatch) {
        details.address = message
            .slice(phoneMatch.index + phoneMatch[0].length)
            .replace(/^[,;:\-\s]+/, "")
            .trim();
    }

    return details;
}

// ==================================================
// SUBMIT ACCOUNT OPENING
// ==================================================

async function submitAccountOpening(details) {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/account/open`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
            accountType: selectedAccountType,
            ...details
        })
    });

    const data = await readApiResponse(response);

    return `Your account has been successfully opened!

Account Number: ${data.accountNumber}
Account Type: ${data.accountType}
Initial Deposit: PKR ${Number(data.initialDeposit).toLocaleString()}
Available Balance: PKR ${Number(data.balance).toLocaleString()}

Deposit Method: ${data.depositMethod}

Identity Verification: Successful
Verification Source: Simulated NADRA Database

Thank you for choosing our bank!`;
}

// ==================================================
// ACCOUNT OPENING CONVERSATION
// ==================================================

async function handleAccountOpening(message) {
    const text = message.toLowerCase().trim();

    if (accountStep === "type") {
        if (text.includes("savings") || text === "1") {
            selectedAccountType = "Savings";
        } else if (text.includes("current") || text === "2") {
            selectedAccountType = "Current";
        } else {
            return `Please select one of the following:

1. Savings Account
2. Current Account`;
        }

        accountStep = "details";

        return `Excellent. Your selected account type is ${selectedAccountType}.

To verify your identity, please provide:

Full Name:
CNIC:
Date of Birth: YYYY-MM-DD
Phone Number:
Address:

You can also send all five details together in one message.

Your initial demo deposit will be PKR 1,000.`;
    }

    if (accountStep === "details") {
        if (
            text === "savings" ||
            text === "current" ||
            text === "1" ||
            text === "2"
        ) {
            selectedAccountType =
                text === "savings" || text === "1"
                    ? "Savings"
                    : "Current";

            return `Your account type has been changed to ${selectedAccountType}.

Please provide your five identity details to continue.`;
        }

        const details = parseCustomerDetails(message);
        const missing = [];

        if (!details.fullName) missing.push("Full Name");
        if (details.cnic.length !== 13) missing.push("13-digit CNIC");
        if (!details.dob) missing.push("Date of Birth");
        if (!details.phone) missing.push("Phone Number");
        if (!details.address) missing.push("Address");

        if (missing.length > 0) {
            return `I still need the following information:

${missing.map(item => `• ${item}`).join("\n")}

Please provide the missing details. You can send everything together in one message.`;
        }

        try {
            const result = await submitAccountOpening(details);

            accountStep = null;
            selectedAccountType = null;

            return result;

        } catch (error) {
            console.error("Account opening error:", error);

            return `We could not complete your account application.

Reason: ${error.message}

Please check your information and try again. Your account-opening process is still active.`;
        }
    }

    return "Please start a new account-opening request.";
}

// ==================================================
// DEPOSIT / WITHDRAWAL DETECTION
// ==================================================

function isDepositRequest(message) {
    const text = message.toLowerCase();

    return (
        text.includes("deposit money") ||
        text.includes("make a deposit") ||
        text.includes("deposit amount") ||
        text.includes("deposit into") ||
        text.includes("i want to deposit") ||
        text.includes("add money to my account") ||
        text.includes("deposit cash")
    );
}

function isWithdrawalRequest(message) {
    const text = message.toLowerCase();

    return (
        text.includes("withdraw money") ||
        text.includes("make a withdrawal") ||
        text.includes("withdrawal amount") ||
        text.includes("i want to withdraw") ||
        text.includes("withdraw cash") ||
        text.includes("take money out")
    );
}

function extractAmount(message) {
    const match = message.match(
        /(?:rs\.?|pkr)?\s*([\d,]+(?:\.\d{1,2})?)/i
    );

    if (!match) return null;

    const amount = Number(match[1].replace(/,/g, ""));

    if (!Number.isSafeInteger(amount) || amount <= 0) {
        return null;
    }

    return amount;
}

// ==================================================
// SUBMIT DEPOSIT / WITHDRAWAL
// ==================================================

async function submitMoneyTransaction(type, amount) {
    const token = await getIdToken();

    const endpoint = type === "Deposit"
        ? "/deposit"
        : "/withdraw";

    const response = await fetch(`${API_URL}${endpoint}`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ amount })
    });

    const data = await readApiResponse(response);

    const balance = data.newBalance !== undefined
        ? Number(data.newBalance).toLocaleString()
        : "Updated";

    return `${type} successful!

Amount: PKR ${amount.toLocaleString()}
Updated Balance: PKR ${balance}

Your transaction has been recorded successfully.`;
}

// ==================================================
// MONEY TRANSFER DETECTION
// ==================================================

function isTransferRequest(message) {
    const text = message.toLowerCase();

    return (
        text.includes("transfer money") ||
        text.includes("transfer funds") ||
        text.includes("money transfer") ||
        text.includes("fund transfer") ||
        text.includes("send money") ||
        text.includes("transfer to") ||
        text.includes("i want to transfer") ||
        text.includes("send funds")
    );
}

function extractAccountNumber(message) {
    const labelledMatch = message.match(
        /(?:account\s*(?:number|no\.?)?|a\/c)\s*[:#-]?\s*(\d{6,20})/i
    );

    if (labelledMatch) return labelledMatch[1];

    const numberMatch = message.match(/\b\d{6,20}\b/);

    return numberMatch ? numberMatch[0] : null;
}

function extractTransferAmount(message, accountNumber = null) {
    let cleaned = message;

    if (accountNumber) {
        cleaned = cleaned.replace(accountNumber, " ");
    }

    const labelledMatch = cleaned.match(
        /(?:amount|rs\.?|pkr)\s*[:\-]?\s*([\d,]+)/i
    );

    if (labelledMatch) {
        const amount = Number(labelledMatch[1].replace(/,/g, ""));

        return Number.isSafeInteger(amount) && amount > 0
            ? amount
            : null;
    }

    const numbers = cleaned.match(/\b[\d,]+\b/g);

    if (!numbers) return null;

    for (const value of numbers) {
        const amount = Number(value.replace(/,/g, ""));

        if (Number.isSafeInteger(amount) && amount > 0) {
            return amount;
        }
    }

    return null;
}

// ==================================================
// VERIFY RECIPIENT
// ==================================================

async function verifyRecipient(accountNumber) {
    const token = await getIdToken();

    const response = await fetch(
        `${API_URL}/recipient/${encodeURIComponent(accountNumber)}`,
        {
            method: "GET",
            headers: {
                Authorization: `Bearer ${token}`
            }
        }
    );

    return await readApiResponse(response);
}

// ==================================================
// SUBMIT MONEY TRANSFER
// ==================================================

async function submitMoneyTransfer(accountNumber, amount) {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/transfer`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
            recipientAccountNumber: accountNumber,
            amount
        })
    });

    const data = await readApiResponse(response);

    return {
        message: `Money transfer successful!

Amount Transferred: PKR ${Number(data.amount ?? amount).toLocaleString()}
Recipient: ${pendingRecipientName}
Recipient Account: ${data.recipientAccountNumber ?? accountNumber}
Your Updated Balance: PKR ${Number(data.senderNewBalance).toLocaleString()}

The transfer has been recorded successfully.`,

        amount: data.amount ?? amount,
        recipientName: pendingRecipientName,
        accountNumber: data.recipientAccountNumber ?? accountNumber
    };
}

// ==================================================
// YES / NO CONFIRMATION
// ==================================================

function isConfirmationYes(message) {
    const text = message.toLowerCase().trim();

    return /^(yes|yeah|yep|correct|confirm|confirmed|proceed|continue|that's correct|that is correct|yes that's correct|yes that is correct|sure|ok|okay)$/i.test(text);
}

function isConfirmationNo(message) {
    const text = message.toLowerCase().trim();

    return /^(no|nope|wrong|incorrect|not correct|not this one|not him|not her|cancel|change|another account|different account)$/i.test(text);
}

// ==================================================
// MONEY TRANSACTION CONVERSATION
// ==================================================

async function handleMoneyTransaction(message) {
    const text = message.toLowerCase().trim();

    if (text === "cancel" || text === "stop") {
        if (transactionStep === "transfer-confirm") {
            pendingTransferAccount = null;
            pendingRecipientName = null;
            transactionStep = "transfer-account";

            return `No problem. Let's try another recipient.

Please enter the correct recipient account number.`;
        }

        transactionStep = null;
        pendingTransferAccount = null;
        pendingRecipientName = null;

        return "Your transaction request has been cancelled.";
    }

    if (transactionStep === "transfer-account") {
        const accountNumber = extractAccountNumber(message);

        if (!accountNumber) {
            return "Please enter a valid recipient account number.";
        }

        try {
            const recipient = await verifyRecipient(accountNumber);

            pendingTransferAccount = recipient.accountNumber;
            pendingRecipientName = recipient.recipientName;

            transactionStep = "transfer-confirm";

            return `Please confirm the recipient details:

Recipient Name: ${recipient.recipientName}
Account Number: ${recipient.maskedAccountNumber}
Account Type: ${recipient.accountType}

Is this the correct recipient?

Reply YES to continue or NO to enter another account number.`;

        } catch (error) {
            console.error("Recipient verification error:", error);

            transactionStep = "transfer-account";
            pendingTransferAccount = null;
            pendingRecipientName = null;

            return `Recipient verification failed.

Reason: ${error.message}

Please check the account number and enter it again.

You can also type "cancel" to stop.`;
        }
    }

    if (transactionStep === "transfer-confirm") {
        if (isConfirmationYes(message)) {
            transactionStep = "transfer-amount";

            return `Recipient confirmed: ${pendingRecipientName}

Now enter the amount you want to transfer in PKR.

For example: 5000

Type "cancel" to cancel the transfer.`;
        }

        if (isConfirmationNo(message)) {
            pendingTransferAccount = null;
            pendingRecipientName = null;
            transactionStep = "transfer-account";

            return `No problem. The recipient has not been selected.

Please enter the correct recipient account number.`;
        }

        return `Please confirm the recipient:

${pendingRecipientName}
Account: ****${pendingTransferAccount.slice(-4)}

Reply YES to continue or NO to enter another account number.`;
    }

    if (transactionStep === "transfer-amount") {
        const amount = extractTransferAmount(message);

        if (!amount) {
            return "Please enter a valid transfer amount in whole PKR. For example: 5000";
        }

        try {
            const result = await submitMoneyTransfer(
                pendingTransferAccount,
                amount
            );

            transactionStep = null;

            const successDetails = {
                amount: result.amount,
                recipientName: result.recipientName,
                accountNumber: result.accountNumber
            };

            pendingTransferAccount = null;
            pendingRecipientName = null;

            return {
                type: "payment-success",
                message: result.message,
                details: successDetails
            };

        } catch (error) {
            console.error("Transfer error:", error);

            return `Money transfer could not be completed.

Reason: ${error.message}

You can try entering the amount again or type "cancel" to stop.`;
        }
    }

    if (
        transactionStep === "deposit" ||
        transactionStep === "withdraw"
    ) {
        const amount = extractAmount(message);

        if (!amount) {
            return "Please enter a valid amount in whole PKR. For example: 5000";
        }

        const type = transactionStep === "deposit"
            ? "Deposit"
            : "Withdrawal";

        try {
            const result = await submitMoneyTransaction(type, amount);

            transactionStep = null;

            return result;

        } catch (error) {
            console.error(`${type} error:`, error);

            return `${type} could not be completed.

Reason: ${error.message}

You can try again or type "cancel" to stop.`;
        }
    }

    if (isTransferRequest(message)) {
        const accountNumber = extractAccountNumber(message);

        pendingTransferAccount = null;
        pendingRecipientName = null;

        transactionStep = "transfer-account";

        if (accountNumber) {
            try {
                const recipient = await verifyRecipient(accountNumber);

                pendingTransferAccount = recipient.accountNumber;
                pendingRecipientName = recipient.recipientName;

                transactionStep = "transfer-confirm";

                return `Please confirm the recipient details:

Recipient Name: ${recipient.recipientName}
Account Number: ${recipient.maskedAccountNumber}
Account Type: ${recipient.accountType}

Is this the correct recipient?

Reply YES to continue or NO to enter another account number.`;

            } catch (error) {
                console.error("Recipient verification error:", error);

                return `Recipient verification failed.

Reason: ${error.message}

Please enter the correct recipient account number again.`;
            }
        }

        return `Certainly! I can help you transfer money.

Please enter the recipient's bank account number.

Type "cancel" to cancel this request.`;
    }

    if (isDepositRequest(message)) {
        const amount = extractAmount(message);

        if (amount) {
            try {
                return await submitMoneyTransaction("Deposit", amount);
            } catch (error) {
                return `Deposit could not be completed.

Reason: ${error.message}`;
            }
        }

        transactionStep = "deposit";

        return `Certainly! I can help you deposit money.

Please enter the amount you want to deposit in PKR.

For example: 5000

Type "cancel" to cancel this request.`;
    }

    if (isWithdrawalRequest(message)) {
        const amount = extractAmount(message);

        if (amount) {
            try {
                return await submitMoneyTransaction("Withdrawal", amount);
            } catch (error) {
                return `Withdrawal could not be completed.

Reason: ${error.message}`;
            }
        }

        transactionStep = "withdraw";

        return `Certainly! I can help you withdraw money.

Please enter the amount you want to withdraw in PKR.

For example: 5000

Type "cancel" to cancel this request.`;
    }

    return null;
}

// ==================================================
// TRANSACTION HISTORY
// ==================================================

function isTransactionHistoryRequest(message) {
    const text = message.toLowerCase();

    return (
        text.includes("transaction history") ||
        text.includes("show transactions") ||
        text.includes("my transactions") ||
        text.includes("recent transactions") ||
        text.includes("transaction details") ||
        text.includes("account statement") ||
        text.includes("show my history") ||
        text.includes("transaction records")
    );
}

async function getTransactionHistory() {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/transactions`, {
        headers: {
            Authorization: `Bearer ${token}`
        }
    });

    const data = await readApiResponse(response);

    const transactions = Array.isArray(data)
        ? data
        : data.transactions || data.history || [];

    if (!transactions.length) {
        return "You currently have no transaction records.";
    }

    const formattedTransactions = transactions.map(
        (transaction, index) => {
            const amount = Number(
                transaction.amount || 0
            ).toLocaleString();

            const type = transaction.type || "Transaction";

            const dateValue =
                transaction.createdAt || transaction.created_at;

            let date = "Date unavailable";

            if (dateValue) {
                const parsedDate = new Date(dateValue);

                if (!Number.isNaN(parsedDate.getTime())) {
                    date = parsedDate.toLocaleString();
                }
            }

            const otherAccount =
                transaction.recipientAccountNumber ||
                transaction.senderAccountNumber;

            return `${index + 1}. ${type}
Amount: PKR ${amount}
Status: ${transaction.status || "Recorded"}
Date: ${date}
${otherAccount ? `Other Account: ${otherAccount}\n` : ""}Description: ${transaction.description || "N/A"}`;
        }
    );

    return `Here is your recent transaction history:

${formattedTransactions.join("\n\n")}

Showing ${transactions.length} transaction(s).`;
}

// ==================================================
// GEMINI CHAT
// ==================================================

async function sendToGemini(message) {
    const token = await getIdToken();

    const response = await fetch(`${API_URL}/chat`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ message })
    });

    const data = await readApiResponse(response);

    return data.reply;
}

// ==================================================
// PROCESS CUSTOMER MESSAGE
// ==================================================

async function processMessage(message) {
    const normalized = message.toLowerCase().trim();

    if (accountStep) {
        return await handleAccountOpening(message);
    }

    if (transactionStep) {
        return await handleMoneyTransaction(message);
    }

    if (isKYCRequest(message)) {
        const kycStatus = await getKYCStatus();

        if (kycStatus.verified === true) {
            return {
                type: "kyc-confirm",
                message: "Your KYC is already verified. Please confirm whether you want to verify again."
            };
        }

        return {
            type: "kyc-upload",
            message: "Please upload the front side of your CNIC for identity verification."
        };
    }

    if (isAccountOpeningRequest(message)) {
        return startAccountOpening();
    }

    const transactionReply = await handleMoneyTransaction(message);

    if (transactionReply !== null) {
        return transactionReply;
    }

    if (isTransactionHistoryRequest(message)) {
        return await getTransactionHistory();
    }

    if (
        normalized.includes("balance") ||
        normalized.includes("how much money") ||
        normalized.includes("account details")
    ) {
        return await checkBalance();
    }

    return await sendToGemini(message);
}

// ==================================================
// CHAT FORM SUBMISSION
// ==================================================

chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    if (isSending) return;

    const message = chatInput.value.trim();

    if (!message || !auth.currentUser) return;

    isSending = true;

    addMessage(message, "user");

    chatInput.value = "";
    chatInput.style.height = "auto";

    sendButton.disabled = true;
    sendButton.textContent = "...";

    const typing = document.createElement("div");
    typing.className = "typing-indicator";
    typing.textContent = "Assistant is typing...";

    chatMessages.appendChild(typing);
    chatContent.scrollTop = chatContent.scrollHeight;

    try {
        const reply = await processMessage(message);

        typing.remove();

        if (
            reply &&
            typeof reply === "object" &&
            reply.type === "payment-success"
        ) {
            addMessage(reply.message, "assistant");

            showPaymentSuccess(
                reply.details.amount,
                reply.details.recipientName,
                reply.details.accountNumber
            );

        } else if (
            reply &&
            typeof reply === "object" &&
            reply.type === "kyc-confirm"
        ) {
            showKYCConfirmation();

        } else if (
            reply &&
            typeof reply === "object" &&
            reply.type === "kyc-upload"
        ) {
            addMessage(reply.message, "assistant");
            showKYCUpload(false);

        } else {
            addMessage(reply, "assistant");
        }

    } catch (error) {
        console.error("Chat processing error:", error);

        typing.remove();

        addMessage(
            `Sorry, something went wrong.

${error.message}`,
            "assistant"
        );

    } finally {
        isSending = false;
        sendButton.disabled = false;
        sendButton.textContent = "Send";

        chatContent.scrollTop = chatContent.scrollHeight;
        chatInput.focus();
    }
});

// ==================================================
// QUICK PROMPTS
// ==================================================

document.querySelectorAll("[data-prompt]").forEach((button) => {
    button.addEventListener("click", () => {
        if (isSending) return;

        chatInput.value = button.dataset.prompt;

        resizeChatInput();
        chatInput.focus();
    });
});

// ==================================================
// NEW CHAT
// ==================================================

newChatButton.addEventListener("click", () => {
    if (isSending) return;

    chatMessages.innerHTML = "";
    welcomePanel.hidden = false;

    chatInput.value = "";
    chatInput.style.height = "auto";

    resetConversationState();
});

// ==================================================
// INITIAL SCREEN
// ==================================================

showLoginScreen();

window.bankAuth = auth;

console.log("Firebase Auth exposed:", window.bankAuth);