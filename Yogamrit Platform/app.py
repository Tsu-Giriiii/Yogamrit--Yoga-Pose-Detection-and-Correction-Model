import base64
import os
import time

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request

from asana_guide import get_asana_info, list_asana_entries
from yogamrit_engine import (
    DEFAULT_MODEL_KEY,
    MODEL_FILES,
    PREDICTIONS,
    ModelRegistry,
    SessionManager,
)

app = Flask(__name__)

registry = ModelRegistry()
session_manager = SessionManager(registry)


def _decode_image_from_request() -> np.ndarray | None:
    if "image" in request.files:
        raw = request.files["image"].read()
        arr = np.frombuffer(raw, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)

    payload = request.get_json(silent=True) or {}
    img_b64 = payload.get("image_b64")
    if not img_b64:
        return None

    if "," in img_b64:
        img_b64 = img_b64.split(",", 1)[1]

    raw = base64.b64decode(img_b64)
    arr = np.frombuffer(raw, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify(
        {
            "status": "ok",
            "default_model": DEFAULT_MODEL_KEY,
            "models": registry.list_models(),
            "supported_poses": PREDICTIONS,
        }
    )


@app.route("/api/guide", methods=["GET"])
def api_guide_all():
    return jsonify({"poses": list_asana_entries()})


@app.route("/api/guide/<path:pose_name>", methods=["GET"])
def api_guide_one(pose_name: str):
    info = get_asana_info(pose_name)
    if not info:
        return jsonify({"error": "Pose not found"}), 404
    return jsonify(info)


@app.route("/api/models/load", methods=["POST"])
def api_load_model():
    payload = request.get_json(silent=True) or {}
    model_key = payload.get("model_key", DEFAULT_MODEL_KEY)
    if model_key not in MODEL_FILES:
        return jsonify({"error": "Unsupported model key"}), 400
    registry.get_model(model_key)
    return jsonify({"status": "loaded", "models": registry.list_models()})


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    t_req = time.perf_counter()
    frame = _decode_image_from_request()
    t_dec = time.perf_counter()
    if frame is None:
        return jsonify({"error": "Valid image frame is required"}), 400

    if request.files:
        session_id = request.form.get("session_id")
        model_key = request.form.get("model_key", DEFAULT_MODEL_KEY)
        mirror = request.form.get("mirror", "true").lower() == "true"
        show_all_points = request.form.get("show_all_points", "true").lower() == "true"
        force_detect = request.form.get("force_detect", "false").lower() == "true"
        return_frame = request.form.get("return_frame", "true").lower() == "true"
    else:
        payload = request.get_json(silent=True) or {}
        session_id = payload.get("session_id")
        model_key = payload.get("model_key", DEFAULT_MODEL_KEY)
        mirror = bool(payload.get("mirror", True))
        show_all_points = bool(payload.get("show_all_points", True))
        force_detect = bool(payload.get("force_detect", False))
        return_frame = bool(payload.get("return_frame", True))

    if model_key not in MODEL_FILES:
        return jsonify({"error": f"Unsupported model key: {model_key}"}), 400

    analyzer = session_manager.get_or_create(session_id)
    result = analyzer.analyze_frame(
        frame_bgr=frame,
        model_key=model_key,
        mirror=mirror,
        show_all_points=show_all_points,
        force_detect=force_detect,
        return_frame=return_frame,
    )
    
    result["guide"] = get_asana_info(result.get("pose"))
    result["timing"]["decode_ms"] = round((t_dec - t_req) * 1000, 1)
    result["timing"]["server_ms"] = round((time.perf_counter() - t_req) * 1000, 1)
    return jsonify(result)


@app.route("/api/session/reset", methods=["POST"])
def api_reset_session():
    payload = request.get_json(silent=True) or {}
    session_id = payload.get("session_id")
    if not session_id:
        return jsonify({"error": "session_id is required"}), 400
    reset_ok = session_manager.reset_session(session_id)
    return jsonify({"reset": reset_ok, "session_id": session_id})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
