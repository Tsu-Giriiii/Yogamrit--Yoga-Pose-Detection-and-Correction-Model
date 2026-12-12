import ast
import base64
import csv
import io
import math
import os
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import mediapipe as mp
import numpy as np
import tensorflow as tf
import torch
import torch.nn as nn
from tensorflow.keras.models import load_model  # type: ignore

BASE_DIR = Path(__file__).resolve().parent
CORRECTION_CSV = BASE_DIR / "Correction_Data" / "data_correction_v3.csv"
FINAL_MODELS_DIR = BASE_DIR / "Model" / "FinalModels"

MODEL_FILES = {
    "dnn": {
        "key": "dnn",
        "label": "DNN Classifier",
        "filename": "DNN_Model.keras",
        "framework": "TensorFlow / Keras",
        "path": str(FINAL_MODELS_DIR / "DNN_Model.keras"),
    },
    "lstm": {
        "key": "lstm",
        "label": "LSTM Classifier",
        "filename": "LSTM_Model.pth",
        "framework": "PyTorch",
        "path": str(FINAL_MODELS_DIR / "LSTM_Model.pth"),
    },
}
DEFAULT_MODEL_KEY = "dnn"

PREDICTIONS = [
    "Hasta Uttanasan",
    "Panchim Uttanasan",
    "Vrikshasana",
    "Vajrasana",
    "Taadasana",
    "Padmasana",
    "Bhujangasana",
]
ALL_CLASSES = PREDICTIONS + ["No Asana"]

POSES = (
    "NOSE",
    "LEFT_INDEX",
    "RIGHT_INDEX",
    "LEFT_WRIST",
    "RIGHT_WRIST",
    "LEFT_ELBOW",
    "RIGHT_ELBOW",
    "LEFT_SHOULDER",
    "RIGHT_SHOULDER",
    "LEFT_HIP",
    "RIGHT_HIP",
    "LEFT_KNEE",
    "RIGHT_KNEE",
    "LEFT_ANKLE",
    "RIGHT_ANKLE",
    "LEFT_FOOT_INDEX",
    "RIGHT_FOOT_INDEX",
)

PREDICT_THRESHOLD = 0.8
DEBOUNCE_TIME = 1.0
INCORRECT_ANGLE_THRESHOLD = 30
MIN_INCORRECT = 3
MIN_THRESHOLD = 10
MAX_THRESHOLD = 30
THRESHOLD_MULTIPLIER = 2
DEBOUNCE_THRESHOLD_TIME = 1.0
PLOT_COUNT_THRESHOLD = 50
WARNING_ACCURACY_THRESHOLD = 0.25
CHART_INTERVAL = 2.5  # seconds between background chart re-renders (set to 0 to revert to per-frame)

# Precomputed MediaPipe -> POSES index mapping (avoids enum lookups per frame)
MP_POSE_INDEX_PAIRS: Tuple[Tuple[int, int], ...] = tuple(
    (pose_idx, int(mp.solutions.pose.PoseLandmark[name]))
    for pose_idx, name in enumerate(POSES)
)

# Precomputed 12 joint triplets over points_new (POSES[1:], length 16): (idx_a, idx_b, idx_c, label)
JOINT_TRIPLETS: Tuple[Tuple[int, int, int, str], ...] = tuple(
    (
        i - 2,
        i,
        i + (1 if (i == 6 or i == 8) else 2),
        POSES[1 + i].replace("_", " ").title(),
    )
    for i in range(2, len(POSES) - 3)
)


def calculate_angle(a, b, c) -> float:
    radians = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(
        a[1] - b[1], a[0] - b[0]
    )
    angle = abs(radians * 180.0 / math.pi)
    if angle > 180.0:
        angle = 360.0 - angle
    return angle


def preprocess_data(landmark_list_pts) -> List[float]:
    if not landmark_list_pts:
        return []

    base_x, base_y = landmark_list_pts[0][0], landmark_list_pts[0][1]
    flat: List[float] = []
    max_val = 0.0
    for lx, ly in landmark_list_pts:
        dx = lx - base_x
        dy = ly - base_y
        flat.append(dx)
        flat.append(dy)
        ax = abs(dx)
        ay = abs(dy)
        if ax > max_val:
            max_val = ax
        if ay > max_val:
            max_val = ay

    if max_val == 0:
        return [0.0] * len(flat)

    inv_max = 1.0 / max_val
    return [v * inv_max for v in flat]


def landmark_list(frame, pose) -> List[float]:
    height, width, _ = frame.shape
    max_x = width - 1
    max_y = height - 1
    landmarks = [
        (min(int(lm[0] * width), max_x), min(int(lm[1] * height), max_y))
        for lm in pose
    ]
    return preprocess_data(landmarks)


def calculate_accuracy(accuracy_history, weight=0.1):
    return [
        (
            (
                accuracy_history[i][0]
                - accuracy_history[i][1]
                - (accuracy_history[i][2] * weight)
            )
            / accuracy_history[i][0]
        )
        * 100
        for i in range(len(accuracy_history))
    ]


def create_pie_chart(accuracy_history) -> bytes:
    """Render Pose Distribution pie chart identically to pose_video.py, thread-safely."""
    arr = np.array(accuracy_history)
    red_sum = np.sum(arr[:, 1])
    yellow_sum = np.sum(arr[:, 2])
    green_sum = np.sum(arr[:, 0]) - red_sum - yellow_sum

    sums = [red_sum, yellow_sum, green_sum]
    colors = ["#ef4444", "#f59e0b", "#10b981"]
    labels = ["Flawed", "Imperfect", "Accurate"]

    filtered_data = [(s, c, l) for s, c, l in zip(sums, colors, labels) if s > 0]
    sums, colors, labels = zip(*filtered_data) if filtered_data else ([], [], [])

    fig = Figure(figsize=(4.4, 3.2), dpi=130)
    ax = fig.add_subplot(111)
    ax.set_title("Pose Distribution", fontsize=11, fontweight="bold", pad=10)
    if sums:
        ax.pie(
            sums,
            colors=colors,
            labels=labels,
            autopct="%1.0f%%",
            startangle=90,
            textprops={"fontsize": 9},
        )
    fig.tight_layout()

    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    return buf.getvalue()


def create_line_plot(accuracy: List[float]) -> bytes:
    """Render Accuracy line plot identically to pose_video.py, thread-safely."""
    fig = Figure(figsize=(4.8, 3.2), dpi=130)
    ax = fig.add_subplot(111)
    ax.plot(accuracy, color="#1f6f5c", linewidth=2.0)
    ax.fill_between(range(len(accuracy)), accuracy, 0, color="#1f6f5c", alpha=0.08)
    ax.set_title("Accuracy", fontsize=11, fontweight="bold", pad=10)
    ax.set_xlabel("Time", fontsize=9)
    ax.set_ylabel("Accuracy (%)", fontsize=9)
    ax.set_yticks([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100])
    ax.set_ylim(0, 105)
    ax.set_xticks([])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.tight_layout()

    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    return buf.getvalue()


class LSTMClassifier(nn.Module):
    def __init__(self, input_size, hidden_size, num_classes, num_layers):
        super().__init__()
        self.lstm = nn.LSTM(input_size, hidden_size, num_layers, batch_first=True)
        self.fc = nn.Linear(hidden_size, num_classes)

    def forward(self, x):
        out, _ = self.lstm(x)
        out = out[:, -1, :]
        out = self.fc(out)
        out = torch.softmax(out, dim=1)
        return out


class Model:
    def __init__(self, model_path):
        self.model_path = model_path
        self.device = None
        self.type = None
        self.model = None
        self._tf_infer = None
        self._lock = threading.Lock()

    def set_type(self):
        match self.model_path:
            case str() if self.model_path.endswith(".keras"):
                self.type = "tf"
            case str() if self.model_path.endswith(".pth"):
                self.type = "torch"
                self.device = torch.device(
                    "cuda" if torch.cuda.is_available() else "cpu"
                )
            case _:
                raise ValueError(f"Unsupported model file type: {self.model_path}")

    def load_model(self):
        if self.type is None:
            self.set_type()

        match self.type:
            case "tf":
                self.model = load_model(self.model_path)

                @tf.function(reduce_retracing=True)
                def _infer(x):
                    return self.model(x, training=False)

                self._tf_infer = _infer
                # Warm up graph once at startup to eliminate first-frame tracing stall
                input_dim = self.model.input_shape[-1] or 36
                _ = self._tf_infer(tf.zeros((1, input_dim), dtype=tf.float32)).numpy()
            case "torch":
                if self.device is None:
                    raise ValueError("Device not set. Please call set_type() first.")
                self.model = LSTMClassifier(
                    input_size=36, hidden_size=16, num_classes=8, num_layers=1
                ).to(self.device)
                self.model.load_state_dict(
                    torch.load(
                        self.model_path,
                        weights_only=True,
                        map_location=self.device,
                    )
                )
                self.model.eval()

    def predict(self, data):
        if self.type is None or self.model is None:
            raise ValueError("Model not loaded.")

        with self._lock:
            match self.type:
                case "tf":
                    tensor = tf.convert_to_tensor(data, dtype=tf.float32)
                    predict_model = self._tf_infer(tensor).numpy()
                    return np.squeeze(predict_model), int(
                        np.argmax(predict_model, axis=1)[0]
                    )
                case "torch":
                    tensor = data.reshape(-1, 1, 36)
                    tensor = torch.tensor(tensor, dtype=torch.float32).to(self.device)
                    with torch.no_grad():
                        predict_model = self.model(tensor)
                        probs = np.squeeze(predict_model.detach().cpu().numpy())
                        return probs, int(torch.argmax(predict_model, dim=1).item())


def load_reference_data() -> Tuple[Dict[str, List[Tuple[float, float]]], Dict[str, List[Tuple[float, float]]]]:
    data: Dict[str, List[Tuple[float, float]]] = {}
    data_flip: Dict[str, List[Tuple[float, float]]] = {}

    with open(str(CORRECTION_CSV), "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            val = [ast.literal_eval(i) for i in row[1:-1]]
            if int(row[-1]) == 1:
                data_flip[row[0]] = val
            else:
                data[row[0]] = val

    return data, data_flip


class ModelRegistry:
    """Loads DNN_Model.keras eagerly (default) and LSTM_Model.pth lazily or eagerly."""

    def __init__(self):
        self._models: Dict[str, Model] = {}
        self._lock = threading.Lock()
        self.data, self.data_flip = load_reference_data()
        # Precompute static reference joint angles per pose once at startup
        self.ref_angles: Dict[str, Tuple[int, ...]] = {}
        self.ref_flip_angles: Dict[str, Tuple[int, ...]] = {}
        for pose_name, pts in self.data.items():
            body = pts[1:-1]
            self.ref_angles[pose_name] = tuple(
                round(calculate_angle(body[a], body[b], body[c]))
                for a, b, c, _ in JOINT_TRIPLETS
            )
        for pose_name, pts in self.data_flip.items():
            body = pts[1:-1]
            self.ref_flip_angles[pose_name] = tuple(
                round(calculate_angle(body[a], body[b], body[c]))
                for a, b, c, _ in JOINT_TRIPLETS
            )
        # Load default DNN model at startup
        self.get_model(DEFAULT_MODEL_KEY)

    def get_model(self, key: str) -> Model:
        if key not in MODEL_FILES:
            raise ValueError(f"Unknown model key: {key}")
        with self._lock:
            if key not in self._models:
                m = Model(MODEL_FILES[key]["path"])
                m.set_type()
                m.load_model()
                self._models[key] = m
            return self._models[key]

    def list_models(self) -> List[Dict[str, Any]]:
        result = []
        for key, info in MODEL_FILES.items():
            result.append(
                {
                    "key": info["key"],
                    "label": info["label"],
                    "filename": info["filename"],
                    "framework": info["framework"],
                    "is_default": key == DEFAULT_MODEL_KEY,
                    "loaded": key in self._models,
                }
            )
        return result


class SessionAnalyzer:
    """Per-session stateful pose analyzer reusing pose_video.py logic."""

    def __init__(self, registry: ModelRegistry, session_id: str):
        self.registry = registry
        self.session_id = session_id
        self.lock = threading.Lock()
        self.last_used = time.time()

        self.mp_pose = mp.solutions.pose
        self.pose_detector = self.mp_pose.Pose(
            enable_segmentation=False,
            model_complexity=1,
            min_detection_confidence=0.3,
            min_tracking_confidence=0.3,
        )
        self._chart_lock = threading.Lock()
        self._chart_in_flight = False
        self._chart_generation = 0
        self._pending_pie_b64: Optional[str] = None
        self._pending_line_b64: Optional[str] = None

        self.reset()

    def reset(self):
        self.angle_threshold = 15
        self.incorrect = 0
        self.frame_count = 0
        self.debounce_threshold = 0.0
        self.debounce = 0.0
        self._predict: Optional[int] = None
        self.prev_text: Optional[str] = None
        self.prev_accuracy: Optional[float] = None
        self.last_probs: Optional[List[float]] = None
        self.perform_detect = True
        self.accuracy_history: List[List[int]] = []
        self.accuracy: List[float] = []
        self.show_all_points = True
        self.points_new_coll: List[Tuple[float, float]] = [
            (0.0, 0.0) for _ in range(len(POSES) + 1)
        ]
        self.frames_processed = 0
        self.pose_counts: Dict[str, int] = {name: 0 for name in ALL_CLASSES}
        self.last_chart_time = 0.0
        with self._chart_lock:
            self._chart_generation += 1
            self._chart_in_flight = False
            self._pending_pie_b64 = None
            self._pending_line_b64 = None

    def _render_charts_worker(
        self,
        generation: int,
        history_snapshot: List[List[int]],
        accuracy_snapshot: List[float],
    ) -> None:
        pie_b64: Optional[str] = None
        line_b64: Optional[str] = None
        try:
            pie_b64 = base64.b64encode(create_pie_chart(history_snapshot)).decode("ascii")
            line_b64 = base64.b64encode(create_line_plot(accuracy_snapshot)).decode("ascii")
        finally:
            with self._chart_lock:
                if generation == self._chart_generation:
                    self._pending_pie_b64 = pie_b64
                    self._pending_line_b64 = line_b64
                self._chart_in_flight = False

    def close(self):
        try:
            self.pose_detector.close()
        except Exception:
            pass

    def analyze_frame(
        self,
        frame_bgr: np.ndarray,
        model_key: str = DEFAULT_MODEL_KEY,
        mirror: bool = True,
        show_all_points: Optional[bool] = None,
        force_detect: bool = False,
        return_frame: bool = True,
    ) -> Dict[str, Any]:
        with self.lock:
            t_start = time.perf_counter()
            infer_ms = 0.0
            self.last_used = time.time()
            if show_all_points is not None:
                self.show_all_points = show_all_points

            model = self.registry.get_model(model_key)

            if mirror:
                frame = cv2.flip(frame_bgr, 1)
            elif return_frame:
                frame = frame_bgr.copy()
            else:
                frame = frame_bgr
            height, width, _ = frame.shape
            self.frame_count += 1
            self.frames_processed += 1

            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.pose_detector.process(frame_rgb)
            t_pose = time.perf_counter()

            now = time.time()
            if force_detect or (now - self.debounce) > DEBOUNCE_TIME:
                self.debounce = now
                self.perform_detect = True

            landmarks_detected = bool(results.pose_landmarks)
            joint_details: List[Dict[str, Any]] = []
            overlay: Optional[Dict[str, Any]] = None
            orientation_used: Optional[str] = None
            frame_red = 0
            frame_yellow = 0
            frame_green = 0

            if results.pose_landmarks:
                lms = results.pose_landmarks.landmark
                points_arr: List[Tuple[float, float]] = [
                    (lms[mp_idx].x, lms[mp_idx].y)
                    for _, mp_idx in MP_POSE_INDEX_PAIRS
                ]
                points_arr.append(
                    (
                        (points_arr[9][0] + points_arr[10][0]) * 0.5,
                        (points_arr[9][1] + points_arr[10][1]) * 0.5,
                    )
                )
                self.points_new_coll = points_arr

                if self.perform_detect:
                    self.perform_detect = False
                    norm = landmark_list(frame, self.points_new_coll)
                    t_inf = time.perf_counter()
                    predict_model, prediction = model.predict(
                        np.asarray([norm], dtype=np.float32)
                    )
                    infer_ms = (time.perf_counter() - t_inf) * 1000
                    self.last_probs = [float(p) for p in predict_model]

                    if prediction != 7:  # No Asana
                        if predict_model[prediction] >= PREDICT_THRESHOLD:
                            self._predict = prediction

                        if self._predict is not None:
                            self.prev_text = PREDICTIONS[self._predict]
                            self.prev_accuracy = float(predict_model[prediction])
                    else:
                        self.prev_text = "No Asana"
                        self.prev_accuracy = float(predict_model[prediction])

                if self.prev_text and self.prev_text != "No Asana":
                    points_new = self.points_new_coll[1:-1]
                    ref_angles = self.registry.ref_angles[self.prev_text]
                    ref_flip_angles = self.registry.ref_flip_angles[self.prev_text]

                    non_flip, flip = 0, 0
                    new_angles: List[int] = []
                    for idx_j, (a_idx, b_idx, c_idx, _) in enumerate(JOINT_TRIPLETS):
                        angle_new = round(
                            calculate_angle(
                                points_new[a_idx], points_new[b_idx], points_new[c_idx]
                            )
                        )
                        new_angles.append(angle_new)

                        d_std = abs(angle_new - ref_angles[idx_j])
                        if d_std > self.angle_threshold:
                            non_flip += d_std
                        d_flip = abs(angle_new - ref_flip_angles[idx_j])
                        if d_flip > self.angle_threshold:
                            flip += d_flip

                    use_flip = non_flip > flip
                    orientation_used = "Mirrored" if use_flip else "Standard"
                    chosen_refs = ref_flip_angles if use_flip else ref_angles

                    self.accuracy_history.append([len(points_new), 0, 0])
                    overlay_segments: List[List[int]] = []

                    for idx_j, (a_idx, b_idx, c_idx, label) in enumerate(JOINT_TRIPLETS):
                        angle_new = new_angles[idx_j]
                        angle = chosen_refs[idx_j]
                        deviation = abs(angle_new - angle)
                        status = "accurate"
                        status_code = 0
                        if deviation > self.angle_threshold:
                            self.incorrect += 1
                            if (
                                abs(self.angle_threshold - deviation)
                                > INCORRECT_ANGLE_THRESHOLD
                            ):
                                self.accuracy_history[-1][1] += 1
                                frame_red += 1
                                status = "flawed"
                                status_code = 2
                            else:
                                self.accuracy_history[-1][2] += 1
                                frame_yellow += 1
                                status = "imperfect"
                                status_code = 1

                        overlay_segments.append([a_idx, b_idx, c_idx, status_code])
                        joint_details.append(
                            {
                                "joint": label,
                                "measured_angle": int(angle_new),
                                "reference_angle": int(angle),
                                "deviation": int(deviation),
                                "status": status,
                            }
                        )

                    overlay = {
                        "show_all_points": self.show_all_points,
                        "points": [
                            [round(float(p[0]), 4), round(float(p[1]), 4)]
                            for p in points_new
                        ],
                        "segments": overlay_segments,
                    }

                    if return_frame:
                        px_pts = [
                            (int(p[0] * width), int(p[1] * height))
                            for p in points_new
                        ]
                        status_colors = (
                            (0, 255, 0),    # 0: accurate (green)
                            (0, 255, 255),  # 1: imperfect (yellow)
                            (0, 0, 255),    # 2: flawed (red)
                        )
                        # Draw green base first when show_all_points, then errors on top
                        for draw_errors in (False, True):
                            for a_idx, b_idx, c_idx, status_code in overlay_segments:
                                is_err = status_code > 0
                                if is_err != draw_errors:
                                    continue
                                if not is_err and not self.show_all_points:
                                    continue
                                clr = status_colors[status_code]
                                pa, pb, pc = px_pts[a_idx], px_pts[b_idx], px_pts[c_idx]
                                cv2.line(frame, pb, pc, clr, 1)
                                cv2.line(frame, pb, pa, clr, 1)
                                cv2.circle(frame, pa, 4, clr, -1)
                                cv2.circle(frame, pc, 4, clr, -1)
                                cv2.circle(frame, pb, 4, clr, -1)

                    frame_green = max(
                        0, len(points_new) - frame_red - frame_yellow
                    )

            if (now - self.debounce_threshold) > DEBOUNCE_THRESHOLD_TIME:
                if self.frame_count > 0:
                    actual_incorrect = self.incorrect / self.frame_count
                    if actual_incorrect > MIN_INCORRECT:
                        self.angle_threshold = min(
                            MAX_THRESHOLD, self.angle_threshold + THRESHOLD_MULTIPLIER
                        )
                    else:
                        self.angle_threshold = max(
                            MIN_THRESHOLD, self.angle_threshold - THRESHOLD_MULTIPLIER
                        )
                self.debounce_threshold = now
                self.incorrect = 0
                self.frame_count = 0

            if self.prev_text and self.prev_text in self.pose_counts:
                self.pose_counts[self.prev_text] += 1

            t_logic = time.perf_counter()
            pie_b64: Optional[str] = None
            line_b64: Optional[str] = None
            avg_accuracy: Optional[float] = None
            latest_accuracy: Optional[float] = None

            with self._chart_lock:
                if self._pending_pie_b64 is not None:
                    pie_b64 = self._pending_pie_b64
                    self._pending_pie_b64 = None
                if self._pending_line_b64 is not None:
                    line_b64 = self._pending_line_b64
                    self._pending_line_b64 = None

            if self.accuracy_history:
                self.accuracy_history = self.accuracy_history[-PLOT_COUNT_THRESHOLD:]
                self.accuracy = calculate_accuracy(
                    self.accuracy_history, weight=WARNING_ACCURACY_THRESHOLD
                )
                avg_accuracy = round(sum(self.accuracy) / len(self.accuracy), 2)
                latest_accuracy = round(self.accuracy[-1], 2)
                if force_detect:
                    # Synchronous render for single uploaded image requests
                    self.last_chart_time = now
                    pie_b64 = base64.b64encode(
                        create_pie_chart(self.accuracy_history)
                    ).decode("ascii")
                    line_b64 = base64.b64encode(
                        create_line_plot(self.accuracy)
                    ).decode("ascii")
                elif (now - self.last_chart_time) >= CHART_INTERVAL:
                    with self._chart_lock:
                        if not self._chart_in_flight:
                            self.last_chart_time = now
                            self._chart_in_flight = True
                            gen = self._chart_generation
                            hist_copy = [list(row) for row in self.accuracy_history]
                            acc_copy = list(self.accuracy)
                            threading.Thread(
                                target=self._render_charts_worker,
                                args=(gen, hist_copy, acc_copy),
                                daemon=True,
                            ).start()

            t_charts = time.perf_counter()
            annotated_b64: Optional[str] = None
            if return_frame:
                ok, jpg_buf = cv2.imencode(
                    ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82]
                )
                annotated_b64 = (
                    base64.b64encode(jpg_buf.tobytes()).decode("ascii") if ok else None
                )
            t_enc = time.perf_counter()
            timing = {
                "pose_ms": round((t_pose - t_start) * 1000, 1),    # MediaPipe
                "logic_ms": round((t_logic - t_pose) * 1000, 1),   # classify + angles + drawing
                "infer_ms": round(infer_ms, 1),                    # NN only (subset of logic)
                "chart_ms": round((t_charts - t_logic) * 1000, 1),
                "encode_ms": round((t_enc - t_charts) * 1000, 1),  # JPEG + b64
                "engine_ms": round((t_enc - t_start) * 1000, 1),
            }
            
            class_probabilities = None
            if self.last_probs is not None:
                class_probabilities = [
                    {
                        "name": ALL_CLASSES[idx],
                        "probability": round(self.last_probs[idx] * 100.0, 2),
                    }
                    for idx in range(len(ALL_CLASSES))
                ]

            return {
                "session_id": self.session_id,
                "timing": timing,
                "model_key": model_key,
                "model_label": MODEL_FILES[model_key]["label"],
                "landmarks_detected": landmarks_detected,
                "pose": self.prev_text,
                "confidence": (
                    round(self.prev_accuracy * 100.0, 2)
                    if self.prev_accuracy is not None
                    else None
                ),
                "avg_accuracy": avg_accuracy,
                "latest_accuracy": latest_accuracy,
                "accuracy_series": [round(a, 2) for a in self.accuracy],
                "angle_threshold": self.angle_threshold,
                "orientation_used": orientation_used,
                "segment_counts": {
                    "accurate": frame_green,
                    "imperfect": frame_yellow,
                    "flawed": frame_red,
                },
                "joint_details": joint_details,
                "class_probabilities": class_probabilities,
                "pose_counts": dict(self.pose_counts),
                "frames_processed": self.frames_processed,
                "overlay": overlay,
                "annotated_frame_b64": annotated_b64,
                "pie_chart_b64": pie_b64,
                "line_plot_b64": line_b64,
            }


class SessionManager:
    """Thread-safe LRU cache of SessionAnalyzer instances."""

    def __init__(self, registry: ModelRegistry, max_sessions: int = 16):
        self.registry = registry
        self.max_sessions = max_sessions
        self._sessions: "OrderedDict[str, SessionAnalyzer]" = OrderedDict()
        self._lock = threading.Lock()

    def get_or_create(self, session_id: Optional[str]) -> SessionAnalyzer:
        sid = session_id or uuid.uuid4().hex
        with self._lock:
            if sid in self._sessions:
                self._sessions.move_to_end(sid)
                return self._sessions[sid]

            if len(self._sessions) >= self.max_sessions:
                _, oldest = self._sessions.popitem(last=False)
                oldest.close()

            analyzer = SessionAnalyzer(self.registry, sid)
            self._sessions[sid] = analyzer
            return analyzer

    def reset_session(self, session_id: str) -> bool:
        with self._lock:
            if session_id in self._sessions:
                with self._sessions[session_id].lock:
                    self._sessions[session_id].reset()
                return True
            return False
