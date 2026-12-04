import firebase_admin
from firebase_admin import credentials, firestore
from pathlib import Path

# Find the credentials file
BASE_DIR = Path(__file__).resolve().parent
cred_path = BASE_DIR / "firebase-credentials.json"

# Connect to Firebase
cred = credentials.Certificate(str(cred_path))
firebase_admin.initialize_app(cred)

# Connect to Firestore
db = firestore.client()

print("Firebase connected successfully!")
