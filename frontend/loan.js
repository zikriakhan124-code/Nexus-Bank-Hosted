import { auth } from "./firebase.js";

const LOAN_API_URL = "https://foods-leaders-bull-journalists.trycloudflare.com";
let activeLoanApplicationId = null;

function loanAddMessage(message, sender = "assistant") {
    const messages = document.getElementById("chat-messages");
    const welcome = document.getElementById("welcome-panel");
    const content = document.getElementById("chat-content");
    if (!messages) return null;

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
    bubble.textContent = message;
    row.appendChild(bubble);
    messages.appendChild(row);

    if (welcome) welcome.hidden = true;
    if (content) content.scrollTop = content.scrollHeight;
    return { row, bubble };
}

async function loanToken() {
    if (!auth.currentUser) throw new Error("Please sign in again.");
    return auth.currentUser.getIdToken();
}

async function loanApi(path, options = {}) {
    const token = await loanToken();
    const headers = {
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
    };
    const response = await fetch(`${LOAN_API_URL}${path}`, {
        ...options,
        headers,
    });

    if (!response.ok) {
        let detail = "Loan request failed. Please try again.";
        try {
            const data = await response.json();
            detail = data.detail || detail;
        } catch {}
        throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return response;
}

function addLoanStyles() {
    if (document.getElementById("loan-feature-styles")) return;
    const style = document.createElement("style");
    style.id = "loan-feature-styles";
    style.textContent = `
        .loan-card { width:min(680px,100%); padding:18px; background:#fff; border:1px solid #e5e9f1; border-radius:14px; }
        .loan-card h3 { margin:0 0 8px; color:#17233b; font-size:17px; }
        .loan-intro { color:#68758a; font-size:12px; line-height:1.6; margin-bottom:14px; }
        .loan-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
        .loan-field { display:flex; flex-direction:column; gap:5px; min-width:0; }
        .loan-field.full { grid-column:1/-1; }
        .loan-field label { font-size:11px; font-weight:700; color:#44516a; }
        .loan-field input,.loan-field select,.loan-field textarea { width:100%; min-width:0; padding:10px; border:1px solid #dce2ec; border-radius:8px; background:#fff; color:#202b40; font:inherit; font-size:12px; }
        .loan-field textarea { min-height:68px; resize:vertical; }
        .loan-docs { margin-top:17px; padding-top:14px; border-top:1px solid #e9edf4; }
        .loan-docs h4 { font-size:13px; margin-bottom:8px; }
        .loan-docs .loan-field { margin:10px 0; }
        .loan-submit,.loan-action { margin-top:14px; border:0; border-radius:8px; padding:11px 16px; background:#f5bf16; color:#202020; font-size:12px; font-weight:800; cursor:pointer; }
        .loan-action.secondary { background:#edf1f8; color:#263247; margin-left:7px; }
        .loan-submit:disabled,.loan-action:disabled { opacity:.55; cursor:not-allowed; }
        .loan-status { margin-top:12px; font-size:12px; line-height:1.6; white-space:pre-wrap; }
        .loan-result { margin-top:14px; padding:13px; border-radius:9px; background:#f7f8fb; font-size:12px; line-height:1.7; overflow-wrap:anywhere; }
        .loan-result strong { color:#25324a; }
        .loan-history-item { padding:10px 0; border-bottom:1px solid #e6eaf1; font-size:12px; line-height:1.6; }
        .loan-demo-note { margin-top:13px; color:#9b3434; font-size:10px; line-height:1.55; }
        @media(max-width:560px) { .loan-grid { grid-template-columns:1fr; } .loan-field.full { grid-column:auto; } }
    `;
    document.head.appendChild(style);
}

function makeLoanField(labelText, inputName, type = "text", options = {}) {
    const wrapper = document.createElement("div");
    wrapper.className = `loan-field${options.full ? " full" : ""}`;

    const label = document.createElement("label");
    label.textContent = labelText;
    label.htmlFor = `loan-${inputName}`;

    let input;
    if (options.options) {
        input = document.createElement("select");
        for (const option of options.options) {
            const item = document.createElement("option");
            item.value = option.value;
            item.textContent = option.label;
            input.appendChild(item);
        }
    } else if (type === "textarea") {
        input = document.createElement("textarea");
    } else {
        input = document.createElement("input");
        input.type = type;
    }

    input.id = `loan-${inputName}`;
    input.name = inputName;
    if (options.required !== false) input.required = true;
    if (options.min !== undefined) input.min = options.min;
    if (options.max !== undefined) input.max = options.max;
    if (options.step !== undefined) input.step = options.step;
    if (options.placeholder) input.placeholder = options.placeholder;
    if (options.value) input.value = options.value;

    wrapper.append(label, input);
    return wrapper;
}

function showLoanApplicationForm() {
    addLoanStyles();
    const { bubble } = loanAddMessage("Let's complete your Nexus Bank demo loan application.");
    if (!bubble) return;

    bubble.textContent = "";
    bubble.style.maxWidth = "min(720px, 92%)";

    const card = document.createElement("div");
    card.className = "loan-card";

    const heading = document.createElement("h3");
    heading.textContent = "Nexus Bank — Loan Application";

    const intro = document.createElement("p");
    intro.className = "loan-intro";
    intro.textContent =
        "Complete your personal, employment and loan details. A fresh CNIC verification is required for every loan application, even if your regular KYC is already verified. Upload all six supporting document categories.";

    const form = document.createElement("form");
    form.id = "loan-application-form";
    form.noValidate = false;

    const grid = document.createElement("div");
    grid.className = "loan-grid";
    grid.append(
        makeLoanField("Full legal name", "fullName", "text", { placeholder: "As printed on CNIC" }),
        makeLoanField("13-digit CNIC number", "cnic", "text", { placeholder: "Without dashes", min: 13, max: 13 }),
        makeLoanField("Date of birth", "dateOfBirth", "date"),
        makeLoanField("Employment type", "employmentType", "select", {
            options: [
                { value: "Salaried", label: "Salaried" },
                { value: "Self-employed", label: "Self-employed / Business owner" },
            ],
        }),
        makeLoanField("Employer / business name", "employerOrBusiness", "text"),
        makeLoanField("Employment / business history (months)", "employmentMonths", "number", { min: 0, max: 600, value: "12" }),
        makeLoanField("Monthly income (PKR)", "monthlyIncome", "number", { min: 0, step: "1" }),
        makeLoanField("Monthly household expenses (PKR)", "monthlyExpenses", "number", { min: 0, step: "1" }),
        makeLoanField("Existing monthly loan installments (PKR)", "existingMonthlyInstallments", "number", { min: 0, step: "1", value: "0" }),
        makeLoanField("Requested loan amount (PKR)", "requestedAmount", "number", { min: 10000, max: 2000000, step: "1000" }),
        makeLoanField("Repayment period", "repaymentMonths", "select", {
            options: Array.from({ length: 36 }, (_, index) => ({
                value: String(index + 1),
                label: `${index + 1} month${index ? "s" : ""}`,
            })),
        }),
        makeLoanField("Financing type", "financingType", "select", {
            options: [
                { value: "Conventional", label: "Conventional — 12% annual demo rate" },
                { value: "Qard Hasan", label: "Qard Hasan — 0% demo rate" },
            ],
        }),
        makeLoanField("Purpose of loan", "loanPurpose", "textarea", { full: true, placeholder: "Explain what the loan will be used for." })
    );

    const docs = document.createElement("div");
    docs.className = "loan-docs";
    const docsHeading = document.createElement("h4");
    docsHeading.textContent = "Required supporting documents";
    docs.appendChild(docsHeading);

    const documentInputs = [
        ["cnic_front", "CNIC front side (JPG / PNG)", "image/jpeg,image/png"],
        ["cnic_back", "CNIC back side (JPG / PNG or PDF)", "image/jpeg,image/png,application/pdf"],
        ["income_proof", "Income proof — last 3 months (PDF / JPG / PNG)", ".pdf,image/jpeg,image/png"],
        ["bank_statements", "Bank statements — last 6 months (PDF / JPG / PNG)", ".pdf,image/jpeg,image/png"],
        ["utility_bill", "Recent utility bill (PDF / JPG / PNG)", ".pdf,image/jpeg,image/png"],
        ["employment_proof", "Employment letter or business proof (PDF / JPG / PNG)", ".pdf,image/jpeg,image/png"],
    ];

    for (const [type, labelText, accept] of documentInputs) {
        const wrapper = document.createElement("div");
        wrapper.className = "loan-field";
        const label = document.createElement("label");
        label.textContent = labelText;
        const input = document.createElement("input");
        input.type = "file";
        input.name = type;
        input.accept = accept;
        input.required = true;
        wrapper.append(label, input);
        docs.appendChild(wrapper);
    }

    const submit = document.createElement("button");
    submit.className = "loan-submit";
    submit.type = "submit";
    submit.textContent = "Submit Loan Application";

    const status = document.createElement("p");
    status.className = "loan-status";
    status.setAttribute("role", "status");

    const notice = document.createElement("p");
    notice.className = "loan-demo-note";
    notice.textContent =
        "Academic simulation only. Do not upload real sensitive identity or financial documents. Use dummy documents and dummy data for your university demonstration. This project does not connect to a real bank or NADRA.";

    form.append(grid, docs, submit, status, notice);
    card.append(heading, intro, form);
    bubble.appendChild(card);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;

        const formData = new FormData();
        const data = Object.fromEntries(new FormData(form).entries());
        delete data.cnic_front;
        delete data.cnic_back;
        delete data.income_proof;
        delete data.bank_statements;
        delete data.utility_bill;
        delete data.employment_proof;

        formData.append("application_data", JSON.stringify(data));

        for (const [type] of documentInputs) {
            const fileInput = form.querySelector(`input[name="${type}"]`);
            const file = fileInput.files[0];
            if (!file) {
                status.textContent = `Please upload: ${type.replaceAll("_", " ")}.`;
                return;
            }
            formData.append("document_types", type);
            formData.append("documents", file);
        }

        submit.disabled = true;
        submit.textContent = "Submitting application...";
        status.textContent = "Uploading documents and performing fresh CNIC verification. Please wait.";

        try {
            const response = await loanApi("/loans/applications", {
                method: "POST",
                body: formData,
            });
            const result = await response.json();
            activeLoanApplicationId = result.applicationId;
            status.textContent = `${result.message}\nApplication ID: ${result.applicationId}\nStatus: ${result.status}`;
            showLoanApplicationResult(card, result);
            submit.textContent = "Application Submitted";
        } catch (error) {
            status.textContent = error.message;
            submit.disabled = false;
            submit.textContent = "Try Submitting Again";
        }
    });

    const content = document.getElementById("chat-content");
    if (content) content.scrollTop = content.scrollHeight;
}

function showLoanApplicationResult(card, result) {
    const previous = card.querySelector(".loan-result");
    if (previous) previous.remove();

    const panel = document.createElement("div");
    panel.className = "loan-result";

    const identity = result.identityVerification || {};
    const eligibility = result.eligibility || {};

    const title = document.createElement("strong");
    title.textContent = `Application Status: ${result.status}`;
    panel.appendChild(title);

    const identityLine = document.createElement("p");
    identityLine.textContent = `Fresh CNIC verification: ${identity.status || "Unknown"} — ${identity.message || ""}`;
    panel.appendChild(identityLine);

    if (eligibility.eligible !== undefined) {
        const affordability = document.createElement("p");
        affordability.textContent =
            `Eligibility: ${eligibility.eligible ? "Eligible for simulated review" : "Not eligible"}\n` +
            `Estimated monthly installment: PKR ${Number(eligibility.estimatedMonthlyInstallment || 0).toLocaleString()}\n` +
            `Estimated total repayment: PKR ${Number(eligibility.estimatedTotalRepayment || 0).toLocaleString()}\n` +
            `Maximum new monthly installment: PKR ${Number(eligibility.maximumNewMonthlyInstallment || 0).toLocaleString()}`;
        panel.appendChild(affordability);
    }

    if (Array.isArray(eligibility.reasons) && eligibility.reasons.length) {
        const reasons = document.createElement("p");
        reasons.textContent = "Eligibility notes:\n• " + eligibility.reasons.join("\n• ");
        panel.appendChild(reasons);
    }

    const note = document.createElement("p");
    note.className = "loan-demo-note";
    note.textContent = result.note || "Simulated academic loan workflow only.";
    panel.appendChild(note);

    if (result.status === "Under Review" || result.status === "Pending Manual Review") {
        const reviewButton = document.createElement("button");
        reviewButton.type = "button";
        reviewButton.className = "loan-action";
        reviewButton.textContent = "Run Simulated Reviewer Decision";
        reviewButton.addEventListener("click", async () => {
            reviewButton.disabled = true;
            reviewButton.textContent = "Reviewing...";
            try {
                const response = await loanApi(`/loans/applications/${encodeURIComponent(result.applicationId)}/demo-review`, {
                    method: "POST",
                });
                const review = await response.json();
                reviewButton.remove();
                const reviewText = document.createElement("p");
                reviewText.textContent = `Simulated review result: ${review.status}\n${review.reason}`;
                panel.appendChild(reviewText);
                if (review.status === "Approved") {
                    addAgreementButton(panel, result.applicationId);
                }
            } catch (error) {
                reviewButton.disabled = false;
                reviewButton.textContent = "Try Simulated Review Again";
                const errorText = document.createElement("p");
                errorText.textContent = error.message;
                panel.appendChild(errorText);
            }
        });
        panel.appendChild(reviewButton);
    }

    if (result.status === "Approved" || result.status === "Agreement Generated") {
        addAgreementButton(panel, result.applicationId);
    }

    card.appendChild(panel);
}

function addAgreementButton(panel, applicationId) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "loan-action";
    button.textContent = "Generate & Download Demo Agreement (PDF)";
    button.addEventListener("click", async () => {
        button.disabled = true;
        button.textContent = "Generating PDF...";
        try {
            const response = await loanApi(`/loans/applications/${encodeURIComponent(applicationId)}/agreement.pdf`);
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = `Nexus_Bank_Demo_Agreement_${applicationId}.pdf`;
            document.body.appendChild(link);
            link.click();
            link.remove();
            URL.revokeObjectURL(url);
            button.textContent = "Agreement Downloaded";
        } catch (error) {
            button.disabled = false;
            button.textContent = "Try Downloading Agreement Again";
            const message = document.createElement("p");
            message.textContent = error.message;
            panel.appendChild(message);
        }
    });
    panel.appendChild(button);
}

async function showLoanHistory() {
    addLoanStyles();
    const { bubble } = loanAddMessage("Here are your saved loan applications.");
    if (!bubble) return;
    bubble.textContent = "Loading your loan applications...";
    try {
        const response = await loanApi("/loans/applications");
        const data = await response.json();
        bubble.textContent = "";
        const card = document.createElement("div");
        card.className = "loan-card";
        const heading = document.createElement("h3");
        heading.textContent = "My Loan Applications";
        card.appendChild(heading);

        if (!data.applications || !data.applications.length) {
            const empty = document.createElement("p");
            empty.className = "loan-intro";
            empty.textContent = "You have not submitted any loan applications yet.";
            card.appendChild(empty);
        } else {
            for (const item of data.applications) {
                const row = document.createElement("div");
                row.className = "loan-history-item";
                row.textContent =
                    `${item.applicationId} · ${item.status}\n` +
                    `Requested: PKR ${Number(item.requestedAmount || 0).toLocaleString()} · ` +
                    `${item.financingType || "Financing"}\n` +
                    `Submitted: ${item.createdAt || "Date unavailable"}`;
                card.appendChild(row);
            }
        }
        bubble.appendChild(card);
    } catch (error) {
        bubble.textContent = `Could not load loan applications: ${error.message}`;
    }
}

function isLoanIntent(message) {
    const text = message.toLowerCase();
    return (
        text.includes("loan application") ||
        text.includes("apply for a loan") ||
        text.includes("apply loan") ||
        text.includes("want a loan") ||
        text.includes("need a loan") ||
        text.includes("my loan status") ||
        text.includes("loan status") ||
        text.includes("loan history") ||
        text.includes("start loan application") ||
        text.includes("start a loan")
    );
}

addLoanStyles();

/*
 * Capture the chat form before app.js handles it.
 * Loan requests are handled by this dedicated form instead of being sent to Gemini.
 */
document.addEventListener("submit", (event) => {
    if (!event.target || event.target.id !== "chat-form") return;

    const input = document.getElementById("chat-input");
    const message = (input?.value || "").trim();
    if (!message || !isLoanIntent(message)) return;

    event.preventDefault();
    event.stopImmediatePropagation();

    if (auth.currentUser) {
        loanAddMessage(message, "user");
        input.value = "";
        input.style.height = "auto";

        if (
            message.toLowerCase().includes("status") ||
            message.toLowerCase().includes("history")
        ) {
            showLoanHistory();
        } else {
            showLoanApplicationForm();
        }
    } else {
        loanAddMessage("Please sign in before starting a loan application.");
    }
}, true);

console.log("Nexus Bank loan application module loaded.");
