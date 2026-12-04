
import cv2
import pytesseract
import re
import json
from pathlib import Path

# Tesseract configuration
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Image location
image_path = Path("TEST Id card.png")


def extract_cnic_details(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    # 1. Extract CNIC number (13 digits)
    cnic_match = re.search(
        r"(?<!\d)(\d{5}[- ]?\d{7}[- ]?\d)(?!\d)",
        text
    )
    cnic = re.sub(r"\D", "", cnic_match.group(1)) if cnic_match else None

    # 2. Extract date of birth
    dob_match = re.search(
        r"\b(19\d{2}|20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b",
        text
    )
    dob = dob_match.group(0).replace("/", "-").replace(".", "-") if dob_match else None

    # 3. Extract name from the line after the Name label
    name = None

    for i, line in enumerate(lines):
        if re.search(r"\bName\b", line, re.IGNORECASE):
            for next_line in lines[i + 1:]:
                if re.search(r"\bCNIC\b|شناختی", next_line, re.IGNORECASE):
                    break

                candidate = re.sub(
                    r"[^A-Za-z .'-]",
                    "",
                    next_line
                ).strip()

                if candidate:
                    words = candidate.split()

                    # Remove short OCR noise at the end
                    while words and len(words[-1]) <= 2:
                        words.pop()

                    if words:
                        name = " ".join(words)
                        break
            break

    # 4. Extract address text after Address label
    address_lines = []
    inside_address = False

    for line in lines:
        if re.search(r"\bAddress\b", line, re.IGNORECASE):
            inside_address = True
            continue

        if inside_address:
            if re.search(
                r"Holder.?s Signature|Valid Up To|Date of Expiry",
                line,
                re.IGNORECASE
            ):
                break

            # Remove symbols and very short OCR noise
            cleaned = re.sub(r"[^A-Za-z0-9 ,'-]", " ", line)
            words = cleaned.split()
            words = [
                word for word in words
                if len(word) > 2 or word.isdigit()
            ]

            if words:
                address_lines.append(" ".join(words))

    address = " ".join(address_lines) if address_lines else None

    return {
        "name": name,
        "cnic": cnic,
        "date_of_birth": dob,
        "address": address
    }


# ---------------------------------
# Read and process the image
# ---------------------------------

if not image_path.exists():
    print("ERROR: Image not found:", image_path)
    raise SystemExit

image = cv2.imread(str(image_path))

if image is None:
    print("ERROR: Could not open image.")
    raise SystemExit

gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
gray = cv2.resize(gray, None, fx=2, fy=2)

# OCR text extraction
ocr_text = pytesseract.image_to_string(
    gray,
    lang="eng",
    config="--oem 3 --psm 6"
)

# Extract structured details
details = extract_cnic_details(ocr_text)

print("\n========== EXTRACTED KYC DETAILS ==========\n")
print(json.dumps(details, indent=4, ensure_ascii=False))
print("\n===========================================\n")
