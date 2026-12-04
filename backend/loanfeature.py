import hashlib
import io
import json
import re
import uuid
from datetime import datetime, timezone, date
from pathlib import Path

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
}
REQUIRED_DOCUMENTS = {
    "cnic_front": "CNIC Front",
    "cnic_back": "CNIC Back",
    "income_proof": "Income Proof (last 3 months)",
    "bank_statements": "Bank Statements (last 6 months)",
    "utility_bill": "Recent Utility Bill",
    "employment_proof": "Employment Letter or Business Proof",
}
MAX_LOAN_BY_INCOME = [
    (35000, 49999, 100000),
    (50000, 74999, 200000),
    (75000, 99999, 350000),
    (100000, 149999, 500000),
    (150000, 249999, 1000000),
    (250000, float("inf"), 2000000),
]


def create_loan_router(
    db,
    get_current_user,
    run_kyc_ocr,
    find_matching_nadra_record,
    extract_name,
    extract_dob,
    names_match,
    normalize_date,
    base_dir,
):
    router = APIRouter(prefix="/loans", tags=["Loan Applications"])
    private_document_dir = Path(base_dir) / "private_loan_documents"
    private_document_dir.mkdir(parents=True, exist_ok=True)

    def require_user(authorization):
        return get_current_user(authorization)

    def money(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Enter valid numeric loan details.")
        if number < 0 or number > 100_000_000:
            raise HTTPException(status_code=400, detail="A financial amount is outside the allowed range.")
        return round(number, 2)

    def calculate_age(dob_value):
        try:
            dob = datetime.strptime(str(dob_value), "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Date of birth must use YYYY-MM-DD format.")
        today = date.today()
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    def maximum_loan(income):
        for lower, upper, limit in MAX_LOAN_BY_INCOME:
            if lower <= income <= upper:
                return limit
        return 0

    def monthly_installment(principal, annual_rate, months):
        if months <= 0:
            return 0
        monthly_rate = annual_rate / 100 / 12
        if monthly_rate == 0:
            return round(principal / months, 2)
        factor = (1 + monthly_rate) ** months
        return round(principal * monthly_rate * factor / (factor - 1), 2)

    def calculate_eligibility(data):
        reasons = []
        age = calculate_age(data["dateOfBirth"])
        income = data["monthlyIncome"]
        expenses = data["monthlyExpenses"]
        existing_debt = data["existingMonthlyInstallments"]
        requested = data["requestedAmount"]
        months = data["repaymentMonths"]
        finance_type = data["financingType"]

        if age < 21 or age > 60:
            reasons.append("Applicant age must be between 21 and 60 years.")
        if income < 35000:
            reasons.append("Minimum monthly income for this demo is PKR 35,000.")
        if data["employmentMonths"] < 6:
            reasons.append("At least 6 months of employment or business history is required.")
        if requested < 10000:
            reasons.append("Requested loan amount must be at least PKR 10,000.")

        loan_limit = maximum_loan(income)
        if requested > loan_limit:
            reasons.append(f"Requested amount exceeds the demo income-based limit of PKR {loan_limit:,.0f}.")

        if finance_type == "Conventional":
            annual_rate = 12.0
            if months > 36:
                reasons.append("Conventional demo financing is limited to 36 months.")
        else:
            annual_rate = 0.0
            if months > 24:
                reasons.append("Qard Hasan demo financing is limited to 24 months.")

        installment = monthly_installment(requested, annual_rate, months)
        maximum_total_debt_payment = income * 0.40
        maximum_new_installment = max(0, maximum_total_debt_payment - existing_debt)
        disposable_income = income - expenses - existing_debt

        if existing_debt > maximum_total_debt_payment:
            reasons.append("Existing monthly loan installments already exceed 40% of monthly income.")
        if installment > maximum_new_installment:
            reasons.append(
                f"Estimated installment PKR {installment:,.0f} exceeds the available monthly debt capacity "
                f"of PKR {maximum_new_installment:,.0f}."
            )
        if installment > disposable_income:
            reasons.append("Estimated installment exceeds income remaining after declared expenses and existing debt.")

        total_repayment = round(installment * months, 2)
        return {
            "eligible": len(reasons) == 0,
            "reasons": reasons,
            "age": age,
            "incomeBasedMaximumLoan": loan_limit,
            "annualRatePercent": annual_rate,
            "estimatedMonthlyInstallment": installment,
            "estimatedTotalRepayment": total_repayment,
            "estimatedTotalFinanceCost": round(total_repayment - requested, 2),
            "maximumTotalDebtInstallment": round(maximum_total_debt_payment, 2),
            "maximumNewMonthlyInstallment": round(maximum_new_installment, 2),
            "estimatedDisposableIncome": round(disposable_income, 2),
            "calculationNote": (
                "Demo assessment: total monthly debt installments are capped at 40% of declared monthly income. "
                "Existing installments are deducted to estimate available capacity. Household expenses are checked separately."
            ),
        }

    async def save_documents(uid, application_id, document_types, uploads):
        if len(document_types) != len(uploads):
            raise HTTPException(status_code=400, detail="Each uploaded file must have a document type.")
        if len(uploads) != len(REQUIRED_DOCUMENTS):
            raise HTTPException(
                status_code=400,
                detail="Upload all six required document categories before submitting."
            )

        received = set()
        application_dir = private_document_dir / uid / application_id
        application_dir.mkdir(parents=True, exist_ok=True)
        metadata = []
        cnic_front_bytes = None

        for doc_type, upload in zip(document_types, uploads):
            if doc_type not in REQUIRED_DOCUMENTS:
                raise HTTPException(status_code=400, detail="Unknown loan document category.")
            if doc_type in received:
                raise HTTPException(status_code=400, detail=f"Only one file is allowed for {REQUIRED_DOCUMENTS[doc_type]}.")
            received.add(doc_type)

            mime = (upload.content_type or "").lower()
            if mime not in ALLOWED_MIME_TYPES:
                raise HTTPException(
                    status_code=400,
                    detail=f"{REQUIRED_DOCUMENTS[doc_type]} must be a PDF, JPG or PNG file."
                )
            raw = await upload.read()
            if not raw:
                raise HTTPException(status_code=400, detail=f"{REQUIRED_DOCUMENTS[doc_type]} is empty.")
            if len(raw) > MAX_DOCUMENT_SIZE:
                raise HTTPException(status_code=413, detail=f"{REQUIRED_DOCUMENTS[doc_type]} must be 10 MB or smaller.")

            if doc_type == "cnic_front":
                if mime not in {"image/jpeg", "image/png"}:
                    raise HTTPException(status_code=400, detail="CNIC front must be uploaded as a JPG or PNG image.")
                cnic_front_bytes = raw

            suffix = ".pdf" if mime == "application/pdf" else (".png" if mime == "image/png" else ".jpg")
            stored_name = f"{doc_type}_{uuid.uuid4().hex}{suffix}"
            target = application_dir / stored_name
            target.write_bytes(raw)
            metadata.append({
                "type": doc_type,
                "label": REQUIRED_DOCUMENTS[doc_type],
                "originalName": Path(upload.filename or stored_name).name[:120],
                "mimeType": mime,
                "sizeBytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "storedName": stored_name,
                "uploadedAt": datetime.now(timezone.utc).isoformat(),
            })

        missing = set(REQUIRED_DOCUMENTS) - received
        if missing:
            raise HTTPException(
                status_code=400,
                detail="Missing required documents: " + ", ".join(REQUIRED_DOCUMENTS[key] for key in sorted(missing))
            )
        return metadata, cnic_front_bytes

    def verify_fresh_identity(cnic_front_bytes, applicant_name, applicant_cnic, applicant_dob):
        try:
            ocr_text = run_kyc_ocr(cnic_front_bytes)
            extracted_name = extract_name(ocr_text)
            extracted_dob = extract_dob(ocr_text)
            extracted_cnic, nadra_document = find_matching_nadra_record(ocr_text)
        except Exception:
            return {
                "status": "Pending Manual Review",
                "checks": {"cnic": False, "fullName": False, "dateOfBirth": False},
                "message": "The CNIC could not be read reliably. Manual review is required.",
            }

        if not extracted_cnic or nadra_document is None:
            return {
                "status": "Pending Manual Review",
                "checks": {"cnic": False, "fullName": False, "dateOfBirth": False},
                "message": "The CNIC could not be matched with the simulated NADRA records.",
            }

        record = nadra_document.to_dict() or {}
        database_name = record.get("fullName") or record.get("name") or ""
        database_dob = record.get("dob") or record.get("date_of_birth") or record.get("dateOfBirth") or ""
        checks = {
            "cnic": extracted_cnic == applicant_cnic and extracted_cnic == nadra_document.id,
            "fullName": bool(names_match(extracted_name, database_name))
                and bool(names_match(applicant_name, database_name)),
            "dateOfBirth": bool(extracted_dob) and bool(database_dob)
                and normalize_date(extracted_dob) == normalize_date(database_dob)
                and normalize_date(applicant_dob) == normalize_date(database_dob),
        }
        if all(checks.values()):
            return {
                "status": "Verified",
                "checks": checks,
                "message": "Fresh CNIC verification matched the fictional NADRA demo record.",
            }
        if not extracted_name or not extracted_dob or not database_name or not database_dob:
            return {
                "status": "Pending Manual Review",
                "checks": checks,
                "message": "Some CNIC details could not be read. Manual review is required.",
            }
        return {
            "status": "Rejected",
            "checks": checks,
            "message": "The submitted CNIC details did not match the fictional NADRA demo record.",
        }

    @router.post("/applications")
    async def submit_loan_application(
        application_data: str = Form(...),
        document_types: list[str] = Form(...),
        documents: list[UploadFile] = File(...),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        uid = require_user(authorization)
        try:
            data = json.loads(application_data)
        except (TypeError, json.JSONDecodeError):
            raise HTTPException(status_code=400, detail="Loan application details are invalid.")

        required_text = ["fullName", "cnic", "dateOfBirth", "employmentType", "employerOrBusiness", "loanPurpose", "financingType"]
        if any(not str(data.get(key, "")).strip() for key in required_text):
            raise HTTPException(status_code=400, detail="Complete all required loan application fields.")

        full_name = str(data["fullName"]).strip()[:100]
        cnic = re.sub(r"\D", "", str(data["cnic"]))
        if len(cnic) != 13:
            raise HTTPException(status_code=400, detail="CNIC must contain exactly 13 digits.")

        employment_type = str(data["employmentType"]).strip()
        if employment_type not in {"Salaried", "Self-employed"}:
            raise HTTPException(status_code=400, detail="Choose Salaried or Self-employed.")

        financing_type = str(data["financingType"]).strip()
        if financing_type not in {"Conventional", "Qard Hasan"}:
            raise HTTPException(status_code=400, detail="Choose Conventional or Qard Hasan financing.")

        try:
            normalized = {
                "fullName": full_name,
                "cnic": cnic,
                "dateOfBirth": str(data["dateOfBirth"]),
                "employmentType": employment_type,
                "employerOrBusiness": str(data["employerOrBusiness"]).strip()[:120],
                "employmentMonths": int(data["employmentMonths"]),
                "monthlyIncome": money(data["monthlyIncome"]),
                "monthlyExpenses": money(data["monthlyExpenses"]),
                "existingMonthlyInstallments": money(data["existingMonthlyInstallments"]),
                "requestedAmount": money(data["requestedAmount"]),
                "loanPurpose": str(data["loanPurpose"]).strip()[:500],
                "repaymentMonths": int(data["repaymentMonths"]),
                "financingType": financing_type,
            }
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="Enter valid numbers for income, expenses, loan amount and duration.")

        if normalized["employmentMonths"] < 0 or normalized["employmentMonths"] > 600:
            raise HTTPException(status_code=400, detail="Employment history must be between 0 and 600 months.")
        if normalized["repaymentMonths"] < 1 or normalized["repaymentMonths"] > 36:
            raise HTTPException(status_code=400, detail="Repayment duration must be between 1 and 36 months.")
        calculate_age(normalized["dateOfBirth"])

        application_id = "NXL-" + uuid.uuid4().hex[:10].upper()
        docs, cnic_front = await save_documents(uid, application_id, document_types, documents)
        identity = verify_fresh_identity(
            cnic_front,
            normalized["fullName"],
            normalized["cnic"],
            normalized["dateOfBirth"],
        )
        eligibility = calculate_eligibility(normalized)

        if identity["status"] == "Rejected":
            status = "Rejected"
        elif identity["status"] != "Verified":
            status = "Pending Manual Review"
        else:
            status = "Under Review"

        now = datetime.now(timezone.utc).isoformat()
        record = {
            "applicationId": application_id,
            "customerId": uid,
            "applicant": normalized,
            "identityVerification": identity,
            "eligibility": eligibility,
            "documents": docs,
            "status": status,
            "reviewDecision": None,
            "createdAt": now,
            "updatedAt": now,
            "projectNotice": "Academic demo only. Not a real bank loan or legal credit decision.",
        }
        db.collection("LoanApplications").document(application_id).set(record)

        return {
            "success": True,
            "applicationId": application_id,
            "status": status,
            "identityVerification": identity,
            "eligibility": eligibility,
            "message": (
                "Application submitted for simulated review."
                if status == "Under Review"
                else "Application saved. Identity verification needs manual review or did not pass."
            ),
            "note": "All identity checks use the project's fictional NADRA dataset. Uploaded documents are stored privately on this local demo server.",
        }

    @router.get("/applications")
    def list_loan_applications(
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        uid = require_user(authorization)
        snapshots = (
            db.collection("LoanApplications")
            .where("customerId", "==", uid)
            .stream()
        )
        items = []
        for snapshot in snapshots:
            item = snapshot.to_dict() or {}
            applicant = item.get("applicant", {})
            eligibility = item.get("eligibility", {})
            items.append({
                "applicationId": snapshot.id,
                "status": item.get("status"),
                "fullName": applicant.get("fullName"),
                "requestedAmount": applicant.get("requestedAmount"),
                "financingType": applicant.get("financingType"),
                "createdAt": item.get("createdAt"),
                "eligible": eligibility.get("eligible"),
            })
        items.sort(key=lambda item: item.get("createdAt") or "", reverse=True)
        return {"success": True, "applications": items[:25]}

    @router.get("/applications/{application_id}")
    def get_loan_application(
        application_id: str,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        uid = require_user(authorization)
        snapshot = db.collection("LoanApplications").document(application_id).get()
        if not snapshot.exists:
            raise HTTPException(status_code=404, detail="Loan application not found.")
        record = snapshot.to_dict() or {}
        if record.get("customerId") != uid:
            raise HTTPException(status_code=403, detail="You cannot access another customer's application.")
        return {
            "success": True,
            "applicationId": application_id,
            "status": record.get("status"),
            "applicant": record.get("applicant", {}),
            "identityVerification": record.get("identityVerification", {}),
            "eligibility": record.get("eligibility", {}),
            "documents": [
                {k: v for k, v in item.items() if k not in {"storedName", "sha256"}}
                for item in record.get("documents", [])
            ],
            "reviewDecision": record.get("reviewDecision"),
            "createdAt": record.get("createdAt"),
            "updatedAt": record.get("updatedAt"),
        }

    @router.post("/applications/{application_id}/demo-review")
    def run_demo_review(
        application_id: str,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        uid = require_user(authorization)
        reference = db.collection("LoanApplications").document(application_id)
        snapshot = reference.get()
        if not snapshot.exists:
            raise HTTPException(status_code=404, detail="Loan application not found.")
        record = snapshot.to_dict() or {}
        if record.get("customerId") != uid:
            raise HTTPException(status_code=403, detail="You cannot review another customer's application.")
        if record.get("status") not in {"Under Review", "Pending Manual Review"}:
            raise HTTPException(status_code=409, detail="This application is not awaiting demo review.")

        identity = record.get("identityVerification", {})
        eligibility = record.get("eligibility", {})
        if identity.get("status") != "Verified":
            decision = "Rejected"
            reason = "Identity verification did not pass. A simulated reviewer cannot approve this application."
        elif not eligibility.get("eligible"):
            decision = "Rejected"
            reason = "The demo affordability and eligibility checks were not satisfied."
        else:
            decision = "Approved"
            reason = "The simulated reviewer approved the application because identity and demo eligibility checks passed."

        now = datetime.now(timezone.utc).isoformat()
        reference.update({
            "status": decision,
            "reviewDecision": {
                "decision": decision,
                "reason": reason,
                "reviewedAt": now,
                "reviewType": "Simulated academic demo review",
            },
            "updatedAt": now,
        })
        return {
            "success": True,
            "applicationId": application_id,
            "status": decision,
            "reason": reason,
            "note": "This is a simulated review action available for demonstration. It is not a real bank approval.",
        }

    @router.get("/applications/{application_id}/agreement.pdf")
    def download_loan_agreement(
        application_id: str,
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        uid = require_user(authorization)
        reference = db.collection("LoanApplications").document(application_id)
        snapshot = reference.get()
        if not snapshot.exists:
            raise HTTPException(status_code=404, detail="Loan application not found.")
        record = snapshot.to_dict() or {}
        if record.get("customerId") != uid:
            raise HTTPException(status_code=403, detail="You cannot access another customer's agreement.")
        if record.get("status") not in {"Approved", "Agreement Generated"}:
            raise HTTPException(status_code=409, detail="The agreement is available only after simulated approval.")

        applicant = record.get("applicant", {})
        eligibility = record.get("eligibility", {})
        buffer = io.BytesIO()
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(
            name="DemoNotice",
            parent=styles["Normal"],
            textColor=colors.darkred,
            fontSize=9,
            leading=13,
            alignment=1,
        ))
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=f"Nexus Bank Demo Loan Agreement {application_id}",
        )
        story = [
            Paragraph("NEXUS BANK", styles["Title"]),
            Paragraph("SIMULATED LOAN AGREEMENT", styles["Heading2"]),
            Spacer(1, 5 * mm),
            Paragraph(
                "<b>DEMO / SIMULATED UNIVERSITY PROJECT</b><br/>"
                "This document is not issued by a licensed bank, is not a real credit offer, "
                "and is not a legally binding financial agreement.",
                styles["DemoNotice"],
            ),
            Spacer(1, 8 * mm),
        ]

        rows = [
            ["Application ID", application_id],
            ["Agreement Date", datetime.now(timezone.utc).strftime("%Y-%m-%d")],
            ["Borrower", applicant.get("fullName", "")],
            ["CNIC", applicant.get("cnic", "")],
            ["Financing Type", applicant.get("financingType", "")],
            ["Approved Demo Amount", f"PKR {float(applicant.get('requestedAmount', 0)):,.2f}"],
            ["Repayment Period", f"{applicant.get('repaymentMonths', 0)} months"],
            ["Annual Demo Rate", f"{eligibility.get('annualRatePercent', 0)}%"],
            ["Estimated Monthly Installment", f"PKR {float(eligibility.get('estimatedMonthlyInstallment', 0)):,.2f}"],
            ["Estimated Total Repayment", f"PKR {float(eligibility.get('estimatedTotalRepayment', 0)):,.2f}"],
            ["Loan Purpose", applicant.get("loanPurpose", "")],
        ]
        table = Table(rows, colWidths=[55 * mm, 105 * mm])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f3f8")),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#263247")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d8deea")),
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("LEADING", (0, 0), (-1, -1), 13),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.extend([
            table,
            Spacer(1, 8 * mm),
            Paragraph("Repayment Schedule", styles["Heading3"]),
            Paragraph(
                "Illustrative month-by-month schedule. Actual dates and amounts are not generated because this is a demo.",
                styles["BodyText"],
            ),
            Spacer(1, 3 * mm),
        ])

        principal = float(applicant.get("requestedAmount", 0))
        months = int(applicant.get("repaymentMonths", 0))
        annual_rate = float(eligibility.get("annualRatePercent", 0))
        monthly_rate = annual_rate / 100 / 12
        regular_payment = float(eligibility.get("estimatedMonthlyInstallment", 0))
        schedule_rows = [["Month", "Payment (PKR)", "Principal (PKR)", "Finance Cost (PKR)", "Balance (PKR)"]]
        remaining = principal
        for month in range(1, months + 1):
            finance_cost = round(remaining * monthly_rate, 2)
            payment = regular_payment
            principal_paid = round(payment - finance_cost, 2)
            if month == months or principal_paid > remaining:
                principal_paid = round(remaining, 2)
                payment = round(principal_paid + finance_cost, 2)
            remaining = max(0, round(remaining - principal_paid, 2))
            schedule_rows.append([
                str(month),
                f"{payment:,.2f}",
                f"{principal_paid:,.2f}",
                f"{finance_cost:,.2f}",
                f"{remaining:,.2f}",
            ])

        schedule_table = Table(
            schedule_rows,
            repeatRows=1,
            colWidths=[15 * mm, 34 * mm, 34 * mm, 34 * mm, 34 * mm],
        )
        schedule_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef7")),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#263247")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8deea")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
            ("ALIGN", (0, 0), (0, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.extend([
            schedule_table,
            Spacer(1, 8 * mm),
            Paragraph("Demo Terms and Conditions", styles["Heading3"]),
            Paragraph(
                "1. This agreement is for academic demonstration only.<br/>"
                "2. No funds are disbursed and no real repayment obligation is created.<br/>"
                "3. Identity checks use a fictional NADRA dataset.<br/>"
                "4. The displayed rate and installment are illustrative project assumptions.<br/>"
                "5. Do not use this document as a real financial, legal, or banking instrument.",
                styles["BodyText"],
            ),
            Spacer(1, 14 * mm),
            Paragraph("Borrower Signature: ______________________________", styles["BodyText"]),
            Spacer(1, 8 * mm),
            Paragraph("For Nexus Bank (Simulated Authorization)", styles["Heading3"]),
            Paragraph("Zikria — Director, Nexus Bank", styles["BodyText"]),
            Paragraph("[DEMO SEAL — NOT AN OFFICIAL BANK STAMP]", styles["DemoNotice"]),
        ])
        doc.build(story)
        buffer.seek(0)

        reference.update({
            "status": "Agreement Generated",
            "agreementGeneratedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        })
        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="Nexus_Bank_Demo_Agreement_{application_id}.pdf"'
            },
        )

    return router
