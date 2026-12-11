import ast
import base64
import copy
import csv
import io
import itertools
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
CHART_INTERVAL = 1.5  # seconds between chart re-renders (set to 0 to revert to per-frame)


def calculate_angle(a, b, c):
    a = np.array(a)
    b = np.array(b)
    c = np.array(c)

    radians = np.arctan2(c[1] - b[1], c[0] - b[0]) - np.arctan2(
        a[1] - b[1], a[0] - b[0]
    )
    angle = np.abs(radians * 180 / np.pi)

    if angle > 180:
        angle = 360 - angle

    return angle


def preprocess_data(landmark_list_pts):
    temp_list = copy.deepcopy(landmark_list_pts)

    base_x, base_y = 0, 0
    for idx, lp in enumerate(temp_list):
        if idx == 0:
            base_x, base_y = lp[0], lp[1]

        temp_list[idx][0] -= base_x
        temp_list[idx][1] -= base_y

    temp_list = list(itertools.chain.from_iterable(temp_list))
    max_val = max(list(map(abs, temp_list)))

    if max_val == 0:
        return [0.0 for _ in temp_list]

    def normalize_(n):
        return n / max_val

    temp_list = list(map(normalize_, temp_list))
    return temp_list


def landmark_list(frame, pose):
    height, width, _ = frame.shape
    landmarks = []

    for landmark in pose:
        lx = min(int(landmark[0] * width), width - 1)
        ly = min(int(landmark[1] * height), height - 1)
        landmarks.append([lx, ly])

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
                    predict_model = self.model.predict(data, verbose=0)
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
        self.points_new_coll = [0 for _ in range(len(POSES) + 1)]
        self.frames_processed = 0
        self.pose_counts: Dict[str, int] = {name: 0 for name in ALL_CLASSES}
        self.last_chart_time = 0.0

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
    ) -> Dict[str, Any]:
        with self.lock:
            t_start = time.perf_counter()
            infer_ms = 0.0
            self.last_used = time.time()
            if show_all_points is not None:
                self.show_all_points = show_all_points

            model = self.registry.get_model(model_key)

            frame = cv2.flip(frame_bgr, 1) if mirror else frame_bgr.copy()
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
            orientation_used: Optional[str] = None
            frame_red = 0
            frame_yellow = 0
            frame_green = 0

            if results.pose_landmarks:
                points_arr = [0 for _ in range(len(POSES) + 1)]
                for idx, lm in enumerate(results.pose_landmarks.landmark):
                    lm_name = self.mp_pose.PoseLandmark(idx).name
                    if lm_name in POSES:
                        index_pose = POSES.index(lm_name)
                        points_arr[index_pose] = np.array((lm.x, lm.y))

                points_arr[-1] = np.array(
                    (
                        (points_arr[9][0] + points_arr[10][0]) / 2,
                        (points_arr[9][1] + points_arr[10][1]) / 2,
                    )
                )
                self.points_new_coll = np.array(points_arr)

                if self.perform_detect:
                    self.perform_detect = False
                    norm = landmark_list(frame, self.points_new_coll)
                    t_inf = time.perf_counter()
                    predict_model, prediction = model.predict(np.array([norm]))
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
                    points = self.registry.data[self.prev_text][1:-1]
                    points_flip = self.registry.data_flip[self.prev_text][1:-1]

                    non_flip, flip = 0, 0
                    new_angles, ref_angles, ref_flip_angles = [], [], []
                    for i in range(2, len(points_new) - 2):
                        av = 1 if (i == 6 or i == 8) else 2
                        angle_new = round(
                            calculate_angle(
                                points_new[i - 2], points_new[i], points_new[i + av]
                            )
                        )
                        angle_ref = round(
                            calculate_angle(points[i - 2], points[i], points[i + av])
                        )
                        angle_ref_flip = round(
                            calculate_angle(
                                points_flip[i - 2], points_flip[i], points_flip[i + av]
                            )
                        )

                        new_angles.append(angle_new)
                        ref_angles.append(angle_ref)
                        ref_flip_angles.append(angle_ref_flip)

                        if abs(angle_new - angle_ref) > self.angle_threshold:
                            non_flip += abs(angle_new - angle_ref)
                        if abs(angle_new - angle_ref_flip) > self.angle_threshold:
                            flip += abs(angle_new - angle_ref_flip)

                    use_flip = non_flip > flip
                    orientation_used = "Mirrored" if use_flip else "Standard"

                    self.accuracy_history.append([len(points_new), 0, 0])
                    segment_labels = POSES[1:]  # corresponds to points_new indices

                    for i in range(2, len(points_new) - 2):
                        av = 1 if (i == 6 or i == 8) else 2
                        clr = (0, 255, 0)  # Green

                        angle_new = new_angles[i - 2]
                        angle = (ref_angles[i - 2], ref_flip_angles[i - 2])[use_flip]

                        if self.show_all_points:
                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i - 2][0] * width),
                                    int(points_new[i - 2][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )
                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i + av][0] * width),
                                    int(points_new[i + av][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )
                            cv2.line(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                (
                                    int(points_new[i + av][0] * width),
                                    int(points_new[i + av][1] * height),
                                ),
                                clr,
                                1,
                            )

                        deviation = abs(angle_new - angle)
                        status = "accurate"
                        if deviation > self.angle_threshold:
                            if (
                                abs(self.angle_threshold - deviation)
                                > INCORRECT_ANGLE_THRESHOLD
                            ):
                                clr = (0, 0, 255)  # Red
                                self.accuracy_history[-1][1] += 1
                                frame_red += 1
                                status = "flawed"
                            else:
                                clr = (0, 255, 255)  # Yellow
                                self.accuracy_history[-1][2] += 1
                                frame_yellow += 1
                                status = "imperfect"

                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i - 2][0] * width),
                                    int(points_new[i - 2][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )
                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i + av][0] * width),
                                    int(points_new[i + av][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )
                            cv2.line(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                (
                                    int(points_new[i + av][0] * width),
                                    int(points_new[i + av][1] * height),
                                ),
                                clr,
                                1,
                            )

                        if self.show_all_points:
                            cv2.line(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                (
                                    int(points_new[i - 2][0] * width),
                                    int(points_new[i - 2][1] * height),
                                ),
                                clr,
                                1,
                            )
                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )

                        if deviation > self.angle_threshold:
                            cv2.line(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                (
                                    int(points_new[i - 2][0] * width),
                                    int(points_new[i - 2][1] * height),
                                ),
                                clr,
                                1,
                            )
                            cv2.circle(
                                frame,
                                (
                                    int(points_new[i][0] * width),
                                    int(points_new[i][1] * height),
                                ),
                                4,
                                clr,
                                -1,
                            )
                            self.incorrect += 1

                        joint_details.append(
                            {
                                "joint": segment_labels[i].replace("_", " ").title(),
                                "measured_angle": int(angle_new),
                                "reference_angle": int(angle),
                                "deviation": int(deviation),
                                "status": status,
                            }
                        )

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

            if self.accuracy_history:
                self.accuracy_history = self.accuracy_history[-PLOT_COUNT_THRESHOLD:]
                self.accuracy = calculate_accuracy(
                    self.accuracy_history, weight=WARNING_ACCURACY_THRESHOLD
                )
                avg_accuracy = round(sum(self.accuracy) / len(self.accuracy), 2)
                latest_accuracy = round(self.accuracy[-1], 2)
                if (now - self.last_chart_time) >= CHART_INTERVAL:
                    self.last_chart_time = now
                    pie_b64 = base64.b64encode(
                        create_pie_chart(self.accuracy_history)
                    ).decode("ascii")
                    line_b64 = base64.b64encode(
                        create_line_plot(self.accuracy)
                    ).decode("ascii")

            t_charts = time.perf_counter()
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
