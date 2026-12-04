
import os
import json
import logging
import urllib.request
import urllib.error
import secrets
import re
import io
import shutil

import cv2
import numpy as np

from pathlib import Path
from datetime import datetime, timezone

from PIL import Image, ImageOps, ImageEnhance, ImageFilter

import pytesseract
import firebase_admin
from firebase_admin import credentials, firestore, auth

from fastapi import FastAPI, Header, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv


# ==================================================
# 1. ENVIRONMENT CONFIGURATION
# ==================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL", "gemini-3.5-flash-lite"
).strip()

TESSERACT_CMD = os.getenv(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
).strip()

if Path(TESSERACT_CMD).exists():
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
elif shutil.which("tesseract"):
    pytesseract.pytesseract.tesseract_cmd = shutil.which("tesseract")

MAX_KYC_IMAGE_SIZE = 5 * 1024 * 1024


# ==================================================
# 2. LOGGING
# ==================================================

logger = logging.getLogger("banking")
logger.setLevel(logging.INFO)

if not logger.handlers:
    handler = logging.FileHandler(
        BASE_DIR / "gemini_error.log",
        encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s"
    ))
    logger.addHandler(handler)


# ==================================================
# 3. FIREBASE INITIALIZATION
# ==================================================

firebase_credentials_json = os.getenv("FIREBASE_CREDENTIALS_JSON", "").strip()

if not firebase_credentials_json:
    raise RuntimeError("FIREBASE_CREDENTIALS_JSON environment variable is missing.")

if not firebase_admin._apps:
    firebase_credentials = json.loads(firebase_credentials_json)
    cred = credentials.Certificate(firebase_credentials)
    firebase_admin.initialize_app(cred)

db = firestore.client()

# ==================================================
# 4. FASTAPI APPLICATION
# ==================================================

app = FastAPI(
    title="AI Banking Employee",
    description="Gemini-Powered Conversational AI Banking System",
    version="3.9.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:5501",
        "http://127.0.0.1:5501",
        "https://nexus-bank-demo.netlify.app"
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"]
)

# ==================================================
# 5. BASIC ROUTES
# ==================================================

@app.get("/")
def home():
    return {
        "message": "Welcome to AI Banking Employee!",
        "model": GEMINI_MODEL,
        "version": "3.9.0"
    }


@app.get("/health")
def health():
    return {
        "status": "Backend is running",
        "gemini_configured": bool(GEMINI_API_KEY),
        "ocr_configured": Path(
            pytesseract.pytesseract.tesseract_cmd
        ).exists(),
        "model": GEMINI_MODEL
    }


# ==================================================
# 6. FIREBASE AUTHENTICATION
# ==================================================

def get_current_user(authorization: str | None):

    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Authorization header is missing."
        )

    authorization = authorization.strip()

    if not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization format. Expected Bearer token."
        )

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Firebase ID token is empty."
        )

    try:
        decoded_token = auth.verify_id_token(token)
        uid = decoded_token.get("uid")

        if not uid:
            raise ValueError("Firebase token does not contain a UID.")

        return uid

    except Exception:
        logger.exception("Firebase token verification failed.")
        raise HTTPException(
            status_code=401,
            detail="Firebase rejected the token. Please sign in again."
        )


# ==================================================
# 7. ACCOUNT HELPER
# ==================================================

def get_customer_account(uid):

    account_ref = db.collection("Accounts").document(uid)
    account = account_ref.get()

    if account.exists:
        data = account.to_dict()
    else:
        accounts = (
            db.collection("Accounts")
            .where("customerId", "==", uid)
            .limit(1)
            .stream()
        )

        account = next(accounts, None)

        if account is None:
            raise HTTPException(
                status_code=404,
                detail="No bank account found."
            )

        account_ref = account.reference
        data = account.to_dict()

    if data.get("customerId") != uid:
        raise HTTPException(
            status_code=403,
            detail="Account ownership verification failed."
        )

    if data.get("status") != "active":
        raise HTTPException(
            status_code=403,
            detail="Your account is not active."
        )

    return account_ref, data


# ==================================================
# 8. BALANCE INQUIRY
# ==================================================

@app.get("/balance")
def get_balance(
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    account_ref, data = get_customer_account(uid)

    return {
        "accountNumber": data.get("accountNumber"),
        "accountType": data.get("accountType"),
        "balance": data.get("balance"),
        "currency": data.get("currency", "PKR")
    }


# ==================================================
# 9. DEPOSIT / WITHDRAWAL MODEL
# ==================================================

class AmountRequest(BaseModel):
    amount: int = Field(gt=0, le=10000000)


# ==================================================
# 10. COMMON MONEY TRANSACTION
# ==================================================

def process_money_transaction(uid, amount, transaction_type):

    account_ref, account_data = get_customer_account(uid)
    transaction = db.transaction()
    transaction_ref = db.collection("Transactions").document()

    @firestore.transactional
    def update_account(transaction):

        snapshot = account_ref.get(transaction=transaction)

        if not snapshot.exists:
            raise HTTPException(
                status_code=404, detail="Bank account not found."
            )

        data = snapshot.to_dict()

        if data.get("customerId") != uid:
            raise HTTPException(
                status_code=403,
                detail="Account ownership verification failed."
            )

        if data.get("status") != "active":
            raise HTTPException(
                status_code=403, detail="Your account is not active."
            )

        current_balance = data.get("balance", 0)

        if not isinstance(current_balance, (int, float)):
            raise HTTPException(
                status_code=500, detail="Invalid account balance."
            )

        if transaction_type == "Withdrawal":
            if current_balance < amount:
                raise HTTPException(
                    status_code=400,
                    detail="Insufficient balance for this withdrawal."
                )
            new_balance = current_balance - amount
        else:
            new_balance = current_balance + amount

        now = datetime.now(timezone.utc).isoformat()

        transaction.update(account_ref, {"balance": new_balance})

        transaction.set(transaction_ref, {
            "customerId": uid,
            "accountNumber": data.get("accountNumber"),
            "type": transaction_type,
            "amount": amount,
            "currency": data.get("currency", "PKR"),
            "status": "Successful",
            "description": f"{transaction_type} of PKR {amount}",
            "createdAt": now
        })

        return {
            "accountNumber": data.get("accountNumber"),
            "amount": amount,
            "previousBalance": current_balance,
            "newBalance": new_balance,
            "currency": data.get("currency", "PKR"),
            "transactionId": transaction_ref.id
        }

    return update_account(transaction)


# ==================================================
# 11. DEPOSIT
# ==================================================

@app.post("/deposit")
def deposit_money(
    request: AmountRequest,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    result = process_money_transaction(uid, request.amount, "Deposit")

    return {
        "success": True,
        "message": "Money deposited successfully.",
        **result
    }


# ==================================================
# 12. WITHDRAWAL
# ==================================================

@app.post("/withdraw")
def withdraw_money(
    request: AmountRequest,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    result = process_money_transaction(uid, request.amount, "Withdrawal")

    return {
        "success": True,
        "message": "Money withdrawn successfully.",
        **result
    }


# ==================================================
# 13. RECIPIENT VERIFICATION
# ==================================================

@app.get("/recipient/{account_number}")
def verify_recipient(
    account_number: str,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    account_number = account_number.strip()

    if not account_number:
        raise HTTPException(
            status_code=400,
            detail="Please provide a valid account number."
        )

    sender_ref, sender_data = get_customer_account(uid)

    recipient_query = (
        db.collection("Accounts")
        .where("accountNumber", "==", account_number)
        .limit(1)
        .stream()
    )

    recipient_document = next(recipient_query, None)

    if recipient_document is None:
        raise HTTPException(
            status_code=404,
            detail="No account found with this account number."
        )

    recipient_ref = recipient_document.reference
    recipient = recipient_document.to_dict()

    if recipient_ref.id == sender_ref.id or recipient.get("customerId") == uid:
        raise HTTPException(
            status_code=400,
            detail="You cannot transfer money to your own account."
        )

    if recipient.get("status") != "active":
        raise HTTPException(
            status_code=400,
            detail="Recipient account is not active."
        )

    recipient_name = recipient.get("customerName")

    if not recipient_name:
        customer_id = recipient.get("customerId")

        if customer_id:
            customer_document = (
                db.collection("customers").document(customer_id).get()
            )

            if customer_document.exists:
                recipient_name = customer_document.to_dict().get("name")

    if not recipient_name:
        recipient_name = "Account Holder"

    return {
        "success": True,
        "recipientName": recipient_name,
        "accountNumber": account_number,
        "maskedAccountNumber": "****" + account_number[-4:],
        "accountType": recipient.get("accountType", "Bank Account")
    }


# ==================================================
# 14. TRANSFER MODEL
# ==================================================

class TransferRequest(BaseModel):
    recipientAccountNumber: str = Field(min_length=1, max_length=30)
    amount: int = Field(gt=0, le=10000000)


# ==================================================
# 15. MONEY TRANSFER
# ==================================================

@app.post("/transfer")
def transfer_money(
    request: TransferRequest,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    recipient_account_number = request.recipientAccountNumber.strip()

    sender_ref, sender_data = get_customer_account(uid)

    recipient_query = (
        db.collection("Accounts")
        .where("accountNumber", "==", recipient_account_number)
        .limit(1)
        .stream()
    )

    recipient_document = next(recipient_query, None)

    if recipient_document is None:
        raise HTTPException(
            status_code=404,
            detail="Recipient bank account was not found."
        )

    recipient_ref = recipient_document.reference

    if recipient_ref.id == sender_ref.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot transfer money to your own account."
        )

    sender_transaction_ref = db.collection("Transactions").document()
    recipient_transaction_ref = db.collection("Transactions").document()
    transaction = db.transaction()

    @firestore.transactional
    def execute_transfer(transaction):

        sender_snapshot = sender_ref.get(transaction=transaction)
        recipient_snapshot = recipient_ref.get(transaction=transaction)

        if not sender_snapshot.exists or not recipient_snapshot.exists:
            raise HTTPException(
                status_code=404,
                detail="Sender or recipient account was not found."
            )

        sender = sender_snapshot.to_dict()
        recipient = recipient_snapshot.to_dict()

        if sender.get("customerId") != uid:
            raise HTTPException(
                status_code=403,
                detail="Sender account ownership verification failed."
            )

        if sender.get("status") != "active":
            raise HTTPException(
                status_code=403, detail="Your account is not active."
            )

        if recipient.get("status") != "active":
            raise HTTPException(
                status_code=400, detail="Recipient account is not active."
            )

        sender_balance = sender.get("balance", 0)
        recipient_balance = recipient.get("balance", 0)

        if not isinstance(sender_balance, (int, float)):
            raise HTTPException(
                status_code=500, detail="Sender balance is invalid."
            )

        if not isinstance(recipient_balance, (int, float)):
            raise HTTPException(
                status_code=500, detail="Recipient balance is invalid."
            )

        if sender_balance < request.amount:
            raise HTTPException(
                status_code=400,
                detail="Insufficient balance for this transfer."
            )

        sender_currency = sender.get("currency", "PKR")
        recipient_currency = recipient.get("currency", "PKR")

        if sender_currency != recipient_currency:
            raise HTTPException(
                status_code=400,
                detail="Transfers between different currencies are unsupported."
            )

        sender_new_balance = sender_balance - request.amount
        recipient_new_balance = recipient_balance + request.amount

        now = datetime.now(timezone.utc).isoformat()
        sender_account_number = sender.get("accountNumber")
        recipient_account_number = recipient.get("accountNumber")

        transaction.update(sender_ref, {"balance": sender_new_balance})
        transaction.update(recipient_ref, {"balance": recipient_new_balance})

        transaction.set(sender_transaction_ref, {
            "customerId": uid,
            "accountNumber": sender_account_number,
            "type": "Transfer Sent",
            "amount": request.amount,
            "currency": sender_currency,
            "status": "Successful",
            "description": f"Transfer to account {recipient_account_number}",
            "recipientAccountNumber": recipient_account_number,
            "createdAt": now
        })

        transaction.set(recipient_transaction_ref, {
            "customerId": recipient.get("customerId"),
            "accountNumber": recipient_account_number,
            "type": "Transfer Received",
            "amount": request.amount,
            "currency": recipient_currency,
            "status": "Successful",
            "description": f"Transfer received from account {sender_account_number}",
            "senderAccountNumber": sender_account_number,
            "createdAt": now
        })

        return {
            "amount": request.amount,
            "currency": sender_currency,
            "senderAccountNumber": sender_account_number,
            "recipientAccountNumber": recipient_account_number,
            "senderNewBalance": sender_new_balance,
            "recipientNewBalance": recipient_new_balance,
            "senderTransactionId": sender_transaction_ref.id,
            "recipientTransactionId": recipient_transaction_ref.id
        }

    result = execute_transfer(transaction)

    return {
        "success": True,
        "message": "Money transferred successfully.",
        **result
    }


# ==================================================
# 16. TRANSACTION HISTORY
# ==================================================

@app.get("/transactions")
def get_transaction_history(
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    account_ref, account_data = get_customer_account(uid)
    account_number = account_data.get("accountNumber")

    transactions = (
        db.collection("Transactions")
        .where("customerId", "==", uid)
        .where("accountNumber", "==", account_number)
        .stream()
    )

    history = []

    for item in transactions:
        data = item.to_dict()

        history.append({
            "transactionId": item.id,
            "type": data.get("type"),
            "amount": data.get("amount"),
            "currency": data.get("currency", "PKR"),
            "status": data.get("status"),
            "description": data.get("description"),
            "createdAt": data.get("createdAt")
        })

    history.sort(
        key=lambda item: item.get("createdAt") or "",
        reverse=True
    )

    return {
        "success": True,
        "accountNumber": account_number,
        "totalTransactions": len(history),
        "transactions": history[:50]
    }


# ==================================================
# 17. ACCOUNT OPENING MODEL
# ==================================================

class AccountOpeningRequest(BaseModel):
    accountType: str = Field(min_length=1, max_length=20)
    fullName: str = Field(min_length=2, max_length=100)
    cnic: str = Field(min_length=13, max_length=13)
    dob: str = Field(min_length=10, max_length=10)
    phone: str = Field(min_length=11, max_length=15)
    address: str = Field(min_length=5, max_length=250)


# ==================================================
# 18. TEXT NORMALIZATION
# ==================================================

def normalize_text(value):
    value = str(value or "").lower()
    value = re.sub(r"[^\w\s]", " ", value)
    return " ".join(value.split())


def normalize_address(value):
    value = str(value or "").lower().strip()
    value = re.sub(r"[^\w\s]", " ", value)
    return " ".join(value.split())


def normalize_digits(value):
    return re.sub(r"\D", "", str(value or ""))


def normalize_date(value):
    value = str(value or "").strip()

    formats = [
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d.%m.%Y",
        "%Y/%m/%d",
        "%Y.%m.%d"
    ]

    for date_format in formats:
        try:
            return datetime.strptime(
                value, date_format
            ).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return value


# ==================================================
# 19. ACCOUNT NUMBER GENERATION
# ==================================================

def generate_account_number():

    for _ in range(20):
        number = "100" + str(
            secrets.randbelow(90000000) + 10000000
        )

        existing = (
            db.collection("Accounts")
            .where("accountNumber", "==", number)
            .limit(1)
            .stream()
        )

        if next(existing, None) is None:
            return number

    raise HTTPException(
        status_code=500,
        detail="Could not generate an account number. Please try again."
    )


# ==================================================
# 20. ACCOUNT OPENING
# ==================================================

@app.post("/account/open")
def open_bank_account(
    request: AccountOpeningRequest,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):
    uid = get_current_user(authorization)
    account_type = request.accountType.strip().title()

    if account_type not in ["Savings", "Current"]:
        raise HTTPException(
            status_code=400,
            detail="Choose either Savings or Current account."
        )

    cnic = normalize_digits(request.cnic)

    if len(cnic) != 13:
        raise HTTPException(
            status_code=400,
            detail="CNIC must contain exactly 13 digits."
        )

    phone = normalize_digits(request.phone)

    if len(phone) != 11:
        raise HTTPException(
            status_code=400,
            detail="Phone number must contain 11 digits."
        )

    try:
        dob = datetime.strptime(
            request.dob, "%Y-%m-%d"
        ).strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Date of birth must use YYYY-MM-DD format."
        )

    nadra_document = db.collection("NADRA").document(cnic).get()

    if not nadra_document.exists:
        raise HTTPException(
            status_code=404,
            detail="CNIC not found in the simulated NADRA database."
        )

    nadra = nadra_document.to_dict() or {}

    database_name = nadra.get("fullName", nadra.get("name", ""))
    database_dob = nadra.get("dob", nadra.get("date_of_birth", ""))
    database_phone = nadra.get("phone", "")
    database_address = nadra.get("address", "")

    checks = {
        "Full name": (
            normalize_text(request.fullName)
            == normalize_text(database_name)
        ),
        "Date of birth": (
            normalize_date(dob) == normalize_date(database_dob)
        ),
        "Phone number": (
            phone == normalize_digits(database_phone)
        ),
        "Address": (
            normalize_address(request.address)
            == normalize_address(database_address)
        )
    }

    failed_checks = [
        field for field, passed in checks.items() if not passed
    ]

    if failed_checks:
        raise HTTPException(
            status_code=400,
            detail=(
                "Verification failed. These details do not match: "
                + ", ".join(failed_checks)
            )
        )

    existing_accounts = (
        db.collection("Accounts")
        .where("customerId", "==", uid)
        .stream()
    )

    for existing_account in existing_accounts:
        if existing_account.to_dict().get("status") == "active":
            raise HTTPException(
                status_code=409,
                detail="You already have an active bank account."
            )

    initial_deposit = 1000
    account_number = generate_account_number()
    account_ref = db.collection("Accounts").document()
    now = datetime.now(timezone.utc).isoformat()

    account_ref.set({
        "customerId": uid,
        "customerName": database_name,
        "cnic": cnic,
        "accountNumber": account_number,
        "accountType": account_type,
        "balance": initial_deposit,
        "currency": "PKR",
        "status": "active",
        "initialDeposit": initial_deposit,
        "depositMethod": "Demo Cash Deposit",
        "identityVerified": True,
        "createdAt": now
    })

    db.collection("Transactions").add({
        "customerId": uid,
        "accountNumber": account_number,
        "type": "Initial Deposit",
        "method": "Demo Cash Deposit",
        "amount": initial_deposit,
        "currency": "PKR",
        "status": "Successful",
        "description": "Simulated cash deposit for new account",
        "createdAt": now
    })

    return {
        "success": True,
        "message": "Account opened successfully.",
        "accountNumber": account_number,
        "accountType": account_type,
        "initialDeposit": initial_deposit,
        "balance": initial_deposit,
        "currency": "PKR",
        "depositMethod": "Demo Cash Deposit"
    }


# ==================================================
# 21. KYC IMAGE VALIDATION
# ==================================================

def validate_kyc_image(image_bytes):
    """
    Validate that the uploaded bytes contain a decodable image.
    OCR preprocessing intentionally follows the previously successful
    test_ocr.py pipeline: OpenCV grayscale, 2x resize, Tesseract PSM 6.
    """
    try:
        image_array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)

        if image is None:
            raise ValueError("Image decoder returned no image.")

        height, width = image.shape[:2]

        if width < 200 or height < 100:
            raise HTTPException(
                status_code=400,
                detail="The CNIC image is too small. Upload a clearer image."
            )

        return image

    except HTTPException:
        raise
    except Exception:
        logger.exception("Invalid KYC image.")
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is not a valid JPG or PNG image."
        )


# ==================================================
# 22. OCR - SAME PIPELINE AS THE WORKING TEST SCRIPT
# ==================================================

def run_kyc_ocr(image_bytes):
    image = validate_kyc_image(image_bytes)

    try:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

        # Full-card OCR remains useful for layouts and fields outside
        # the main text panel.
        enlarged = cv2.resize(
            gray,
            None,
            fx=2,
            fy=2,
            interpolation=cv2.INTER_CUBIC
        )
        full_text = pytesseract.image_to_string(
            enlarged,
            lang="eng",
            config="--oem 3 --psm 6"
        )

        # On this CNIC layout, full-card OCR can merge the name label
        # and miss the CNIC digits. Read the printed identity fields
        # separately, excluding the portrait and most background art.
        height, width = gray.shape[:2]
        x1 = int(width * 0.30)
        x2 = int(width * 0.75)
        y1 = int(height * 0.20)
        y2 = int(height * 0.70)
        details_crop = gray[y1:y2, x1:x2]

        details_enlarged = cv2.resize(
            details_crop,
            None,
            fx=2,
            fy=2,
            interpolation=cv2.INTER_CUBIC
        )

        # PSM 11 treats the separated field labels and values as
        # individual text regions. This successfully reads the test card.
        details_text = pytesseract.image_to_string(
            details_enlarged,
            lang="eng",
            config="--oem 3 --psm 11"
        )

        # Include both OCR outputs so existing extractors can use whichever
        # contains the clearest version of each field.
        extracted_text = (details_text or "") + "\\n" + (full_text or "")

        logger.info(
            "KYC OCR completed. Full-card characters: %s; "
            "identity-panel characters: %s.",
            len(full_text or ""),
            len(details_text or "")
        )

        return extracted_text.strip()

    except pytesseract.pytesseract.TesseractNotFoundError:
        raise HTTPException(
            status_code=500,
            detail=(
                "Tesseract OCR was not found. Check the TESSERACT_CMD "
                "setting in backend/.env."
            )
        )

    except Exception:
        logger.exception("KYC OCR processing failed.")
        raise HTTPException(
            status_code=500,
            detail="Could not read the uploaded CNIC image."
        )


# ==================================================
# 23. OCR EXTRACTION HELPERS
# ==================================================

def clean_ocr_value(value):
    value = re.sub(r"^[\s:;,\-|]+", "", str(value or ""))
    value = re.sub(r"[\s:;,\-|]+$", "", value)
    return " ".join(value.split())


def get_ocr_lines(ocr_text):
    return [
        clean_ocr_value(line)
        for line in ocr_text.splitlines()
        if clean_ocr_value(line)
    ]


def extract_labeled_value(ocr_text, labels):

    lines = get_ocr_lines(ocr_text)

    for index, line in enumerate(lines):
        for label in labels:
            pattern = (
                r"(?i)^\s*" + label +
                r"\s*[:：\-]?\s*(.*)$"
            )

            match = re.search(pattern, line)

            if match:
                value = clean_ocr_value(match.group(1))

                if not value and index + 1 < len(lines):
                    value = clean_ocr_value(lines[index + 1])

                if value:
                    return value

    return ""


# ==================================================
# 24. CNIC CANDIDATE EXTRACTION
# ==================================================

def extract_cnic_candidates(ocr_text):

    if not ocr_text:
        return []

    candidates = []

    replacements = str.maketrans({
        "O": "0", "o": "0", "Q": "0", "q": "0",
        "I": "1", "i": "1", "l": "1", "|": "1"
    })

    for line in ocr_text.splitlines():

        line = line.strip()

        if not line:
            continue

        for match in re.finditer(
            r"(?<!\d)(?:\d[\s\-]*){13}(?!\d)",
            line
        ):
            number = normalize_digits(match.group(0))
            if len(number) == 13:
                candidates.append(number)

        cleaned = re.sub(r"[^0-9OQoIl|]", "", line)
        cleaned = cleaned.translate(replacements)

        for match in re.finditer(r"\d{13}", cleaned):
            candidates.append(match.group(0))

    cleaned_text = re.sub(
        r"[^0-9OQoIl|\s\-]", " ", ocr_text
    ).translate(replacements)

    for match in re.finditer(
        r"(?<!\d)(?:\d[\s\-]*){13}(?!\d)",
        cleaned_text
    ):
        number = normalize_digits(match.group(0))
        if len(number) == 13:
            candidates.append(number)

    unique_candidates = []

    for candidate in candidates:
        if len(candidate) == 13 and candidate not in unique_candidates:
            unique_candidates.append(candidate)

    return unique_candidates


def find_matching_nadra_record(front_text):

    candidates = extract_cnic_candidates(front_text)

    for candidate in candidates:
        document = (
            db.collection("NADRA")
            .document(candidate)
            .get()
        )

        if document.exists:
            return candidate, document

    return "", None


# ==================================================
# 25. DATE OF BIRTH EXTRACTION
# ==================================================

def extract_dob(ocr_text):

    if not ocr_text:
        return ""

    lines = get_ocr_lines(ocr_text)

    label_pattern = re.compile(
        r"(?i)^\s*(?:date\s+of\s+birth|birth\s+date|d\.?o\.?b\.?)"
        r"(?:\s*[/|]\s*.*)?\s*[:：\-]?\s*(.*)$"
    )

    date_patterns = [
        r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b",
        r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{4}\b"
    ]

    # Prefer a date on the DOB line or immediately below its bilingual label.
    for index, line in enumerate(lines):
        match = label_pattern.search(line)
        if not match:
            continue

        nearby_text = " ".join(lines[index:index + 3])
        for pattern in date_patterns:
            date_match = re.search(pattern, nearby_text)
            if date_match:
                normalized = normalize_date(date_match.group(0))
                try:
                    datetime.strptime(normalized, "%Y-%m-%d")
                    return normalized
                except ValueError:
                    pass
        break

    # Fallback: the DOB is the first valid date on this card; expiry appears later.
    for pattern in date_patterns:
        for match in re.finditer(pattern, ocr_text):
            normalized = normalize_date(match.group(0))
            try:
                datetime.strptime(normalized, "%Y-%m-%d")
                return normalized
            except ValueError:
                continue

    return ""


# ==================================================
# 26. FULL NAME EXTRACTION
# ==================================================

def extract_name(ocr_text):

    if not ocr_text:
        return ""

    lines = get_ocr_lines(ocr_text)

    # CNICs commonly print bilingual labels such as "Name / [Urdu]".
    # OCR may turn the Urdu portion into short Latin-character noise.
    # In that case, the actual name is usually on the following line.
    label_pattern = re.compile(
        r"(?i)^\s*(?:full\s+name|holder\s+name|name)"
        r"(?:\s*[/|]\s*.*)?$"
    )

    # Also support a name printed on the same line after a simple label.
    inline_pattern = re.compile(
        r"(?i)^\s*(?:full\s+name|holder\s+name|name)"
        r"\s*[:：\-]\s*(.+)$"
    )

    for index, line in enumerate(lines):
        inline_match = inline_pattern.match(line)
        if inline_match:
            candidate = clean_ocr_value(inline_match.group(1))
        elif label_pattern.match(line):
            candidate = ""
        else:
            continue

        # Short OCR fragments such as "eb" are not valid names.
        if len(re.sub(r"[^A-Za-z]", "", candidate)) < 3:
            candidate = ""

        if not candidate and index + 1 < len(lines):
            next_line = lines[index + 1]
            if not re.match(
                r"(?i)^(?:father(?:'s)?\s+name|date\s+of\s+birth|"
                r"dob|cnic|address|gender|nationality|expiry)",
                next_line
            ):
                candidate = next_line

        if not candidate:
            continue

        candidate = re.split(
            r"(?i)\b(?:father(?:'s)?\s+name|date\s+of\s+birth|"
            r"birth\s+date|DOB|CNIC|Address|Gender|Nationality|"
            r"Expiry\s+Date)\b",
            candidate
        )[0]

        candidate = re.sub(r"[^A-Za-zÀ-ÿ\s.'-]", " ", candidate)
        candidate = " ".join(candidate.split()).strip(" .'-")

        if len(re.sub(r"[^A-Za-z]", "", candidate)) >= 3:
            return candidate

    return ""


# ==================================================
# 27. KYC NAME COMPARISON
# ==================================================

def names_match(extracted_name, database_name):

    if not extracted_name or not database_name:
        return False

    return normalize_text(extracted_name) == normalize_text(database_name)


# ==================================================
# 28. KYC DOCUMENT VERIFICATION
# ==================================================

@app.get("/kyc/status")
def get_kyc_status(
    authorization: str | None = Header(
        default=None,
        alias="Authorization"
    )
):
    """
    Return the signed-in customer's saved KYC result.
    The Firebase UID is used as the KYC document ID.
    """
    uid = get_current_user(authorization)
    kyc_snapshot = db.collection("KYC").document(uid).get()

    if not kyc_snapshot.exists:
        return {
            "success": True,
            "exists": False,
            "verified": False,
            "status": "Not Started",
            "message": "You have not completed KYC verification yet."
        }

    data = kyc_snapshot.to_dict() or {}
    saved_status = str(data.get("status", "Pending"))
    is_verified = saved_status.strip().lower() == "verified"

    return {
        "success": True,
        "exists": True,
        "verified": is_verified,
        "status": saved_status,
        "message": data.get("message", ""),
        "extractedDetails": data.get("extractedDetails", {}),
        "checks": data.get("checks", {}),
        "updatedAt": data.get("updatedAt")
    }


@app.post("/kyc/verify")
async def verify_kyc_document(
    front_image: UploadFile = File(...),
    reverify: bool = Form(False),
    authorization: str | None = Header(
        default=None,
        alias="Authorization"
    )
):

    uid = get_current_user(authorization)

    # A previously verified customer must explicitly request re-verification.
    existing_kyc = db.collection("KYC").document(uid).get()
    if existing_kyc.exists:
        existing_data = existing_kyc.to_dict() or {}
        existing_status = str(existing_data.get("status", ""))
        if existing_status.strip().lower() == "verified" and not reverify:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Your KYC is already verified. "
                    "Choose the re-verification option if you want to verify again."
                )
            )

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/jpg"
    }

    if front_image.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail="Upload the front side of your CNIC as a JPG or PNG image."
        )

    front_bytes = await front_image.read()

    if not front_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded CNIC image is empty."
        )

    if len(front_bytes) > MAX_KYC_IMAGE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="The CNIC image must be 5 MB or smaller."
        )

    # OCR runs only on the front side.
    front_text = run_kyc_ocr(front_bytes)

    extracted_name = extract_name(front_text)
    extracted_dob = extract_dob(front_text)

    # Match the OCR CNIC candidates against Firestore NADRA documents.
    extracted_cnic, nadra_document = find_matching_nadra_record(
        front_text
    )

    extracted_details = {
        "fullName": extracted_name,
        "cnic": extracted_cnic,
        "dob": extracted_dob
    }

    checks = {
        "cnic": False,
        "fullName": False,
        "dob": False
    }

    status = "Pending"

    # No exact CNIC document was found.
    if not extracted_cnic or nadra_document is None:

        message = (
            "The CNIC number could not be confidently matched with "
            "the simulated NADRA database. Please upload a clearer "
            "front-side CNIC image."
        )

    else:

        nadra_data = nadra_document.to_dict() or {}

        database_name = (
            nadra_data.get("fullName")
            or nadra_data.get("name")
            or ""
        )

        database_dob = (
            nadra_data.get("dob")
            or nadra_data.get("date_of_birth")
            or nadra_data.get("dateOfBirth")
            or ""
        )

        checks["cnic"] = extracted_cnic == nadra_document.id

        # Name comparison ignores case, punctuation and extra spaces,
        # but requires the actual normalized names to match.
        checks["fullName"] = names_match(
            extracted_name,
            database_name
        )

        checks["dob"] = (
            bool(extracted_dob)
            and bool(database_dob)
            and normalize_date(extracted_dob)
            == normalize_date(database_dob)
        )

        # Missing/unreadable fields mean Pending.
        missing_details = (
            not extracted_name
            or not extracted_dob
            or not database_name
            or not database_dob
        )

        if all(checks.values()):

            status = "Verified"
            message = (
                "KYC verification completed successfully. "
                "The CNIC number, full name and date of birth "
                "match the simulated NADRA record."
            )

        elif missing_details:

            status = "Pending"
            message = (
                "The CNIC was matched with the simulated NADRA database, "
                "but the name or date of birth could not be read completely. "
                "Please upload a clearer front-side image or request manual review."
            )

        else:

            status = "Rejected"
            message = (
                "The CNIC was found in the simulated NADRA database, "
                "but the readable name or date of birth does not match "
                "the stored record."
            )

    # Save the latest KYC result. No image is saved.
    kyc_record = {
        "customerId": uid,
        "cnic": extracted_cnic,
        "extractedDetails": extracted_details,
        "checks": checks,
        "status": status,
        "message": message,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "imageStorage": "Processed in memory; image not saved"
    }

    db.collection("KYC").document(uid).set(
        kyc_record,
        merge=True
    )

    return {
        "success": True,
        "status": status,
        "message": message,
        "extractedDetails": extracted_details,
        "checks": checks,
        "imagesSaved": False,
        "note": (
            "Academic demonstration using a fictional NADRA database. "
            "This is not real NADRA verification."
        )
    }


# ==================================================
# 29. GEMINI CHAT MODEL
# ==================================================

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


SYSTEM_INSTRUCTION = """
You are the official AI Banking Employee of an academic banking project.

IDENTITY:
- Your name is AI Banking Assistant.
- You represent this project's simulated banking service.
- Be friendly, professional and conversational.
- Address the customer by name naturally.

RESPONSIBILITIES:
- General banking information.
- Explain Savings and Current accounts.
- Guide customers through account opening.
- Explain simulated identity verification.
- Explain balance inquiries, deposits and transfers.
- Answer general questions naturally.

ACCOUNT OPENING:
- Ask whether the customer wants a Savings or Current account.
- Then ask for full name, 13-digit CNIC, date of birth (YYYY-MM-DD),
  phone number and address.
- Explain that details are checked against the project's simulated
  NADRA database.
- The backend performs actual verification and account creation.
- Never claim an account has been opened unless the backend confirms it.

KYC:
- The KYC demonstration accepts one front-side CNIC image.
- OCR extracts CNIC, full name and date of birth.
- These details are compared with the fictional NADRA database.
- Address is not part of this KYC process.
- Never claim to connect to real NADRA.

SECURITY:
- Never invent account balances or account numbers.
- Never claim a transaction succeeded without backend confirmation.
- Never request passwords, PINs or OTPs.
- Never expose another customer's information.
- Never claim to connect to a real bank.

PROJECT:
- This is an academic simulation using Firebase and Gemini.
- Initial deposits are simulated demo cash deposits.
- Real banking transactions and real NADRA verification are unsupported.

Keep responses clear, helpful and reasonably concise.
"""


# ==================================================
# 30. GEMINI REST API
# ==================================================

def ask_gemini(message: str, customer_name: str):

    if not GEMINI_API_KEY:
        raise RuntimeError(
            "Gemini API key is missing. Check backend/.env."
        )

    prompt = f"""
Customer name: {customer_name}

Customer message:
{message}
"""

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{GEMINI_MODEL}:generateContent"
    )

    payload = {
        "systemInstruction": {
            "parts": [{"text": SYSTEM_INSTRUCTION}]
        },
        "contents": [{
            "role": "user",
            "parts": [{"text": prompt}]
        }],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 600
        }
    }

    request_data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=request_data,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": GEMINI_API_KEY
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            response_data = json.loads(
                response.read().decode("utf-8")
            )

        candidates = response_data.get("candidates", [])

        if not candidates:
            raise RuntimeError("Gemini returned no response.")

        parts = (
            candidates[0]
            .get("content", {})
            .get("parts", [])
        )

        reply = "\n".join(
            part["text"] for part in parts if "text" in part
        ).strip()

        if not reply:
            raise RuntimeError("Gemini returned an empty response.")

        return reply

    except urllib.error.HTTPError as error:

        error_body = error.read().decode(
            "utf-8", errors="replace"
        )

        logger.error(
            "Gemini HTTP Error %s: %s",
            error.code,
            error_body
        )

        if error.code == 503:
            raise RuntimeError(
                "Gemini is temporarily overloaded. Please try again."
            )

        if error.code == 429:
            raise RuntimeError(
                "Gemini API quota or rate limit reached."
            )

        if error.code == 400:
            raise RuntimeError(
                "Gemini rejected the request. Check API configuration."
            )

        raise RuntimeError(
            f"Gemini API returned HTTP {error.code}."
        )

    except urllib.error.URLError as error:

        logger.error("Gemini connection error: %s", str(error))

        raise RuntimeError(
            "Could not connect to Gemini. Check your internet connection."
        )


# ==================================================
# 31. GEMINI CHAT ENDPOINT
# ==================================================

@app.post("/chat")
def chat_with_gemini(
    request: ChatRequest,
    authorization: str | None = Header(
        default=None, alias="Authorization"
    )
):

    uid = get_current_user(authorization)

    customer_ref = db.collection("customers").document(uid)
    customer = customer_ref.get()

    customer_data = (
        customer.to_dict() if customer.exists else {}
    )

    customer_name = customer_data.get("name", "Customer")

    try:
        reply = ask_gemini(request.message, customer_name)

        return {
            "reply": reply,
            "model": GEMINI_MODEL
        }

    except Exception as error:

        logger.exception(
            "Chat request failed for customer UID: %s",
            uid
        )

        raise HTTPException(
            status_code=502,
            detail=str(error)
        )


# ==================================================
# 32. LOAN APPLICATION MODULE
# ==================================================

from loanfeature import create_loan_router

app.include_router(
    create_loan_router(
        db=db,
        get_current_user=get_current_user,
        run_kyc_ocr=run_kyc_ocr,
        find_matching_nadra_record=find_matching_nadra_record,
        extract_name=extract_name,
        extract_dob=extract_dob,
        names_match=names_match,
        normalize_date=normalize_date,
        base_dir=BASE_DIR,
    )
)
