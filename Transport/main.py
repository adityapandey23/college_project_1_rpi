# pi_stream_robust.py — USB webcam MJPEG server for Raspberry Pi
# pip install flask opencv-python

from flask import Flask, Response
import cv2, time
from threading import Thread, Lock

# ---- CONFIG ----
CAM_INDEX = 0
CAM_WIDTH, CAM_HEIGHT = 640, 480     # Lower if needed: e.g., 480x360 or 320x240
CAM_FPS = 30                         # What the camera runs at (if supported)
SERVE_FPS = 10                       # What we actually stream (throttle)
JPEG_QUALITY = 60                    # Lower = less CPU/BW
DOWNSCALE_TO = None                  # e.g., (480, 360) or (320, 240); or None to keep CAM_* size
USE_MJPG_FROM_CAMERA = True          # Ask the camera to output MJPG to reduce CPU
CAPTURE_BUFFERSIZE = 1               # Reduce buffering
# ---------------

app = Flask(__name__)

cap = cv2.VideoCapture(CAM_INDEX)
if USE_MJPG_FROM_CAMERA:
    # Request MJPG from the camera so *camera* does JPEG compression
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    cap.set(cv2.CAP_PROP_FOURCC, fourcc)

# Try to set camera properties (may be ignored by some webcams)
cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAM_WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_HEIGHT)
cap.set(cv2.CAP_PROP_FPS,          CAM_FPS)
cap.set(cv2.CAP_PROP_BUFFERSIZE,   CAPTURE_BUFFERSIZE)

# Shared latest frame
_last_frame = None
_last_lock = Lock()
_running = True

def _capture_loop():
    global _last_frame, _running
    while _running:
        ok = cap.grab()  # grab to keep up with camera, then retrieve
        if not ok:
            time.sleep(0.01)
            continue
        ok, frame = cap.retrieve()
        if not ok:
            continue

        # Optional downscale before encoding (saves CPU/BW)
        if DOWNSCALE_TO is not None:
            frame = cv2.resize(frame, DOWNSCALE_TO, interpolation=cv2.INTER_AREA)

        with _last_lock:
            _last_frame = frame

# Start capture thread
t = Thread(target=_capture_loop, daemon=True)
t.start()

def mjpeg():
    global _last_frame
    if not cap.isOpened():
        raise RuntimeError("Cannot open camera")

    encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY]
    frame_interval = 1.0 / max(1, SERVE_FPS)
    next_send = time.time()

    while True:
        now = time.time()
        if now < next_send:
            # Sleep a bit to respect SERVE_FPS and reduce CPU
            time.sleep(min(0.005, next_send - now))
            continue
        next_send += frame_interval

        # Get the most recent frame only (drop old frames)
        with _last_lock:
            frame = None if _last_frame is None else _last_frame.copy()

        if frame is None:
            time.sleep(0.01)
            continue

        ok, buf = cv2.imencode(".jpg", frame, encode_params)
        if not ok:
            continue
        jpg = buf.tobytes()
        yield (b"--frame\r\n"
               b"Content-Type: image/jpeg\r\n"
               b"Content-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" +
               jpg + b"\r\n")

@app.route("/video_feed")
def video_feed():
    return Response(mjpeg(), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/health")
def health():
    return "ok", 200

if __name__ == "__main__":
    try:
        app.run(host="0.0.0.0", port=5000, threaded=True)
    finally:
        _running = False
        t.join(timeout=1.0)
        cap.release()
