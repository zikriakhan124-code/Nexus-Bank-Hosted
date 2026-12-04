
import { initializeApp } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-app.js";

import {
    initializeAuth,
    inMemoryPersistence
} from "https://www.gstatic.com/firebasejs/11.10.0/firebase-auth.js";

import { getFirestore } from "https://www.gstatic.com/firebasejs/11.10.0/firebase-firestore.js";

const firebaseConfig = {
    apiKey: "AIzaSyAlGtEJJoG7aLvbFW2vokv1HwJKSi2mxFQ",
    authDomain: "ai-banking-employee.firebaseapp.com",
    projectId: "ai-banking-employee",
    storageBucket: "ai-banking-employee.firebasestorage.app",
    messagingSenderId: "175628100947",
    appId: "1:175628100947:web:c8059d50a6417a42946da6",
    measurementId: "G-HGVJNCQB8Q"
};

const app = initializeApp(firebaseConfig);

export const auth = initializeAuth(app, {
    persistence: inMemoryPersistence
});

export const db = getFirestore(app);
