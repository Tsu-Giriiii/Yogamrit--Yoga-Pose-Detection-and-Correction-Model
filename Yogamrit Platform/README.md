---
title: Yogamrit — AI Yoga Pose Detection & Correction
emoji: 🧘
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
---

# Yogamrit — AI Yoga Pose Detection & Posture Analysis

Yogamrit is a real-time yoga asana classification and posture alignment web platform powered by **MediaPipe Pose**, **TensorFlow/Keras (`DNN_Model.keras`, default)**, **PyTorch (`LSTM_Model.pth`)**, and **Matplotlib**.

## Supported Asanas (7 Poses + No Asana)
1. Hasta Uttanasana (`Hasta Uttanasan`)
2. Paschimottanasana (`Panchim Uttanasan`)
3. Vrikshasana (`Vrikshasana`)
4. Vajrasana (`Vajrasana`)
5. Tadasana (`Taadasana`)
6. Padmasana (`Padmasana`)
7. Bhujangasana (`Bhujangasana`)

## Run Locally

```powershell
cd "Yogamrit Platform"
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:7860` in your browser.

## Public HTTPS Deployment Options

### Option 1: Hugging Face Spaces (Docker SDK — Recommended Free Tier)
1. Create a new Space on Hugging Face with **Docker** SDK (Blank).
2. Push the contents of `Yogamrit Platform/` (the `README.md` frontmatter above already configures `sdk: docker` and `app_port: 7860`).
3. Once built, your app is live on a public HTTPS URL (`https://<username>-yogamrit.hf.space`), enabling mobile webcam access (`getUserMedia`) and QR code scanning during interviews.

### Option 2: Google Cloud Run
```bash
gcloud run deploy yogamrit \
  --source "Yogamrit Platform" \
  --platform managed \
  --memory 2Gi \
  --cpu 2 \
  --allow-unauthenticated \
  --port 7860
```

### Option 3: Instant Local Interview Tunnel (Cloudflare Tunnel)
```bash
# Terminal 1: Start local Flask server
.\.venv\Scripts\python.exe app.py

# Terminal 2: Expose over public HTTPS
cloudflared tunnel --url http://127.0.0.1:7860
```
Open the generated `https://*.trycloudflare.com` URL and click **QR Code** in the top bar so interviewers can scan and test on their own phones.
