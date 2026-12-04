
from datetime import date
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore


# Connect to existing Firebase project
BASE_DIR = Path(__file__).resolve().parent
cred_path = BASE_DIR / "firebase-credentials.json"

if not firebase_admin._apps:
    cred = credentials.Certificate(str(cred_path))
    firebase_admin.initialize_app(cred)

db = firestore.client()


# 20 fictional demo customers
customers = [
    ("Zikria Sultan", "2002-05-15", "03000000001", "House 272 , Lahore Press Club housing scheme, Lahore"),
    ("M.Faizan", "2001-08-20", "03000000002", "House 45, Iqbal Town, Lahore"),
    ("Waleed Tasneem", "2003-02-10", "03000000003", "Street 8, DHA rahbar, Lahore"),
    ("Ahaz Rauf", "2000-11-25", "03000000004", "Band Road, Lahore"),
    ("M.Rayyan", "2004-04-12", "03000000005", "House 9, Johar Town, Lahore"),
    ("Zain Abbas", "1999-07-18", "03000000006", "Street 4, Gulberg, Lahore"),
    ("Ali Hassan", "2002-09-30", "03000000007", "House 17, Garden Town, Lahore"),
    ("Usama Tariq", "2001-01-05", "03000000008", "House 32, Valencia Town, Lahore"),
    ("Saad Ahmed", "2003-12-22", "03000000009", "Street 6, Township, Lahore"),
    ("Daniyal Shah", "1998-03-14", "03000000010", "House 14, Cantt, Lahore"),
    ("Ayesha Malik", "2002-06-09", "03000000011", "House 19, Johar Town, Lahore"),
    ("Fatima Noor", "2001-10-17", "03000000012", "Street 3, Model Town, Lahore"),
    ("Hira Ahmed", "2004-01-28", "03000000013", "House 27, Faisal Town, Lahore"),
    ("Maham Raza", "2000-05-06", "03000000014", "House 11, Gulberg, Lahore"),
    ("Zoya Khan", "2003-08-13", "03000000015", "Street 9, Wapda Town, Lahore"),
    ("Maryam Ali", "1999-12-02", "03000000016", "House 6, Garden Town, Lahore"),
    ("Abdullah Khan", "2002-02-19", "03000000017", "House 31, DHA Phase 6, Lahore"),
    ("Ibrahim Shah", "2001-04-23", "03000000018", "Street 5, Valencia Town, Lahore"),
    ("Muneeb Ahmed", "2003-07-07", "03000000019", "House 22, Township, Lahore"),
    ("Rayyan Malik", "2000-09-11", "03000000020", "House 8, Cantt, Lahore"),
]


def calculate_age(dob):
    birth_date = date.fromisoformat(dob)
    today = date.today()

    return (
        today.year - birth_date.year
        - ((today.month, today.day) < (birth_date.month, birth_date.day))
    )


batch = db.batch()

for index, (name, dob, phone, address) in enumerate(customers, start=1):

    # Clearly fictional demo CNICs
    cnic = f"999990000{index:04d}"

    document = {
        "fullName": name,
        "cnic": cnic,
        "dob": dob,
        "age": calculate_age(dob),
        "phone": phone,
        "address": address,
        "isDemoRecord": True
    }

    reference = db.collection("NADRA").document(cnic)
    batch.set(reference, document)

batch.commit()

print("SUCCESS: 20 fictional NADRA demo records uploaded!")
print("Firestore collection: NADRA")
