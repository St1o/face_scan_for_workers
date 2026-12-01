"""Deep Vision: local face identification, access levels and smile signal prototype.

RGB-D mode uses an Intel RealSense depth camera. --demo-2d explicitly disables
depth checks for development. This is a research prototype, not a certified ACS.
"""
from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import getpass
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

import cv2
import numpy as np

DB_PATH = Path(os.environ.get("DEEP_VISION_DB", "deep_vision.sqlite3"))
ROLES = {"visitor": 0, "worker": 1, "admin": 2}
ZONES = {"lobby": 0, "workplace": 1, "administration": 2}
FACE_SIZE = (160, 160)
MIN_SAMPLES = 8
# LBPH scores are distances, not probabilities; calibrate on your own data.
DEFAULT_MAX_DISTANCE = 55.0


def connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('visitor','worker','admin')),
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            image BLOB NOT NULL,
            depth_profile TEXT
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            kind TEXT NOT NULL,
            zone TEXT,
            detail TEXT NOT NULL
        );
    """)
    connection.commit()
    return connection


def make_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return salt.hex() + ":" + digest.hex()


def password_valid(password, record):
    try:
        salt_hex, digest_hex = record.split(":")
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), 310000
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError):
        return False


def setup(connection):
    if connection.execute("SELECT 1 FROM settings WHERE key='admin_hash'").fetchone():
        raise ValueError("Administrator password already exists")
    password = getpass.getpass("New administrator password (at least 12 characters): ")
    repeated = getpass.getpass("Repeat password: ")
    if len(password) < 12 or password != repeated:
        raise ValueError("Passwords differ or are shorter than 12 characters")
    connection.execute(
        "INSERT INTO settings(key,value) VALUES('admin_hash',?)",
        (make_password(password),),
    )
    connection.commit()
    print("Administrator password created.")


def require_admin(connection):
    row = connection.execute(
        "SELECT value FROM settings WHERE key='admin_hash'"
    ).fetchone()
    if row is None:
        raise ValueError("Run 'init' first")
    if not password_valid(getpass.getpass("Administrator password: "), row["value"]):
        raise PermissionError("Invalid password")


def log_event(connection, kind, detail, user_id=None, zone=None):
    connection.execute(
        "INSERT INTO events(timestamp,user_id,kind,zone,detail) VALUES(?,?,?,?,?)",
        (datetime.now(timezone.utc).isoformat(), user_id, kind, zone, detail),
    )
    connection.commit()


def allowed(role, zone):
    return role in ROLES and zone in ZONES and ROLES[role] >= ZONES[zone]


class Camera:
    def __init__(self, demo_2d=False):
        self.demo_2d = demo_2d
        self.pipeline = None
        self.capture = None
        if demo_2d:
            self.capture = cv2.VideoCapture(0)
            if not self.capture.isOpened():
                raise RuntimeError("RGB camera unavailable")
        else:
            try:
                import pyrealsense2 as rs
            except ImportError as exc:
                raise RuntimeError("Install pyrealsense2 or use --demo-2d") from exc
            self.rs = rs
            self.pipeline = rs.pipeline()
            config = rs.config()
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
            config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
            profile = self.pipeline.start(config)
            self.intrinsics = profile.get_stream(rs.stream.color).as_video_stream_profile().get_intrinsics()
            self.align = rs.align(rs.stream.color)

    def read(self):
        if self.demo_2d:
            ok, frame = self.capture.read()
            return (frame, None) if ok else (None, None)
        frames = self.align.process(self.pipeline.wait_for_frames())
        color = frames.get_color_frame()
        depth = frames.get_depth_frame()
        if not color or not depth:
            return None, None
        frame = np.asanyarray(color.get_data())
        raw_depth = np.asanyarray(depth.get_data()).astype(np.float32)
        depth_meters = raw_depth * depth.get_units()
        return frame, depth_meters

    def close(self):
        if self.capture is not None:
            self.capture.release()
        if self.pipeline is not None:
            self.pipeline.stop()


class Vision:
    def __init__(self):
        cascade_dir = cv2.data.haarcascades
        self.faces = cv2.CascadeClassifier(cascade_dir + "haarcascade_frontalface_default.xml")
        self.smiles = cv2.CascadeClassifier(cascade_dir + "haarcascade_smile.xml")
        if self.faces.empty() or self.smiles.empty():
            raise RuntimeError("OpenCV cascade files missing")
        try:
            self.model = cv2.face.LBPHFaceRecognizer.create()
        except AttributeError as exc:
            raise RuntimeError("Install opencv-contrib-python (not opencv-python)") from exc
        self.trained = False

    def detect(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        regions = self.faces.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=6, minSize=(85, 85)
        )
        return gray, list(regions)

    def crop(self, gray, box):
        x, y, w, h = (int(v) for v in box)
        face = gray[y:y+h, x:x+w]
        return cv2.equalizeHist(cv2.resize(face, FACE_SIZE))

    def is_smiling(self, gray, box):
        x, y, w, h = (int(v) for v in box)
        lower_face = gray[y+h//2:y+h, x:x+w]
        return len(self.smiles.detectMultiScale(
            lower_face, scaleFactor=1.7, minNeighbors=25,
            minSize=(max(25, w//4), max(12, h//10))
        )) > 0

    def train(self, connection):
        rows = connection.execute("""
            SELECT s.user_id, s.image FROM samples s
            JOIN users u ON u.id=s.user_id WHERE u.active=1
        """).fetchall()
        images, labels = [], []
        for row in rows:
            image = cv2.imdecode(
                np.frombuffer(row["image"], dtype=np.uint8), cv2.IMREAD_GRAYSCALE
            )
            if image is not None:
                images.append(image)
                labels.append(row["user_id"])
        if images:
            self.model.train(images, np.asarray(labels, dtype=np.int32))
            self.trained = True

    def predict(self, face, max_distance):
        if not self.trained:
            return None, None
        user_id, distance = self.model.predict(face)
        if distance > max_distance:
            return None, distance
        return int(user_id), float(distance)


def depth_profile(depth, box):
    """Sample aligned face depth: rejects missing/flat depth; returns shape vector."""
    if depth is None:
        return None
    x, y, w, h = (int(v) for v in box)
    height, width = depth.shape
    if x < 0 or y < 0 or x+w > width or y+h > height:
        return None
    values = []
    # Interior grid, from forehead through lower face; avoids much background.
    for fy in (0.30, 0.50, 0.70):
        for fx in (0.25, 0.50, 0.75):
            px, py = x + int(w*fx), y + int(h*fy)
            patch = depth[max(0, py-3):py+4, max(0, px-3):px+4]
            valid = patch[(patch > 0.2) & (patch < 3.0)]
            if len(valid) < 10:
                return None
            values.append(float(np.median(valid)))
    array = np.asarray(values)
    # Depth alone does not establish liveness; this only excludes flat planes.
    if max(array[3], array[5]) - array[4] < 0.012:
        return None
    return (array - array[4]).round(4).tolist()


def depth_matches(connection, user_id, profile, tolerance=0.055):
    if profile is None:
        return False
    rows = connection.execute(
        "SELECT depth_profile FROM samples WHERE user_id=? AND depth_profile IS NOT NULL",
        (user_id,),
    ).fetchall()
    if not rows:
        return False
    candidate = np.asarray(profile)
    for row in rows:
        reference = np.asarray(json.loads(row["depth_profile"]))
        if float(np.median(np.abs(reference - candidate))) <= tolerance:
            return True
    return False


def enroll(connection, user_id, demo_2d):
    user = connection.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if user is None:
        raise ValueError("User ID not found")
    camera = Camera(demo_2d)
    vision = Vision()
    samples = []
    last_capture = 0.0
    try:
        while len(samples) < MIN_SAMPLES:
            frame, depth = camera.read()
            if frame is None:
                continue
            gray, boxes = vision.detect(frame)
            status = f"Samples: {len(samples)}/{MIN_SAMPLES}  SPACE: capture  Q: cancel"
            if len(boxes) == 1:
                x, y, w, h = (int(v) for v in boxes[0])
                cv2.rectangle(frame, (x,y), (x+w,y+h), (0,180,0), 2)
            else:
                status = "Exactly one face must be visible. Q: cancel"
            cv2.putText(frame, status, (10, 25), cv2.FONT_HERSHEY_SIMPLEX,
                        0.55, (0,255,255), 2)
            cv2.imshow("Deep Vision: enrollment", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                raise KeyboardInterrupt("Enrollment cancelled")
            if key != 32 or len(boxes) != 1 or time.monotonic()-last_capture < 0.4:
                continue
            profile = depth_profile(depth, boxes[0]) if not demo_2d else None
            if not demo_2d and profile is None:
                print("No valid face depth. Adjust position and lighting.")
                continue
            image = vision.crop(gray, boxes[0])
            if cv2.Laplacian(image, cv2.CV_64F).var() < 30:
                print("Image blurry; try again.")
                continue
            ok, png = cv2.imencode(".png", image)
            if ok:
                samples.append((user_id, png.tobytes(),
                                json.dumps(profile) if profile is not None else None))
                last_capture = time.monotonic()
        with connection:
            connection.executemany(
                "INSERT INTO samples(user_id,image,depth_profile) VALUES(?,?,?)",
                samples,
            )
        print(f"Saved {len(samples)} face samples for {user['name']}.")
    finally:
        camera.close()
        cv2.destroyAllWindows()


def run_client(connection, zone, demo_2d, max_distance):
    if not connection.execute("SELECT 1 FROM settings WHERE key='admin_hash'").fetchone():
        raise ValueError("Run 'init' first")
    camera = Camera(demo_2d)
    vision = Vision()
    vision.train(connection)
    if not vision.trained:
        camera.close()
        raise ValueError("No enrolled users; add users and enroll them first")
    votes = deque(maxlen=7)
    smiles = 0
    last_decision = ("", 0.0)
    last_smile = 0.0
    try:
        while True:
            frame, depth = camera.read()
            if frame is None:
                continue
            gray, boxes = vision.detect(frame)
            message = "Only one face may be visible"
            candidate = None
            if len(boxes) == 1:
                box = boxes[0]
                x,y,w,h = (int(v) for v in box)
                cv2.rectangle(frame, (x,y), (x+w,y+h), (0,200,0), 2)
                profile = depth_profile(depth, box) if not demo_2d else None
                if not demo_2d and profile is None:
                    message = "Depth invalid - access denied"
                    votes.clear()
                else:
                    candidate, distance = vision.predict(
                        vision.crop(gray, box), max_distance
                    )
                    if candidate is not None and not demo_2d and not depth_matches(
                        connection, candidate, profile
                    ):
                        candidate = None
                        message = "Depth does not match - access denied"
                    votes.append(candidate)
                    if candidate is None and not message.startswith("Depth"):
                        message = "Unknown face"
                    if candidate is not None:
                        user = connection.execute(
                            "SELECT * FROM users WHERE id=? AND active=1", (candidate,)
                        ).fetchone()
                        if user is not None:
                            stable = list(votes).count(candidate) >= 5
                            message = f"{user['name']}: verifying"
                            if stable:
                                granted = allowed(user["role"], zone)
                                message = (f"{user['name']}: " +
                                           ("ACCESS GRANTED" if granted else "ACCESS DENIED"))
                                decision = (candidate, zone, granted)
                                now = time.monotonic()
                                if decision != last_decision[0] or now-last_decision[1] > 10:
                                    log_event(connection, "access_granted" if granted
                                              else "access_denied",
                                              f"LBPH distance {distance:.1f}", candidate, zone)
                                    last_decision = (decision, now)
                                if vision.is_smiling(gray, box):
                                    smiles += 1
                                else:
                                    smiles = 0
                                if smiles >= 4 and now-last_smile > 5:
                                    log_event(connection, "smile_signal",
                                              "Smile detected", candidate, zone)
                                    last_smile = now
                                    smiles = 0
                            else:
                                smiles = 0
            else:
                votes.clear()
                smiles = 0
            cv2.putText(frame, message[:70], (10, 30), cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, (0,255,255), 2)
            cv2.putText(frame, f"Zone: {zone} | {'2D DEMO' if demo_2d else 'RGB-D'} | Q: exit",
                        (10, frame.shape[0]-12), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (255,255,255), 1)
            cv2.imshow("Deep Vision: client", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        camera.close()
        cv2.destroyAllWindows()


def scan3d(connection, user_id, output):
    """Save an aligned RGB-D face point cloud as a PLY file."""
    user = connection.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if user is None:
        raise ValueError("User ID not found")
    camera = Camera(demo_2d=False)
    vision = Vision()
    try:
        while True:
            frame, depth = camera.read()
            if frame is None:
                continue
            gray, boxes = vision.detect(frame)
            if len(boxes) == 1:
                x,y,w,h = (int(v) for v in boxes[0])
                cv2.rectangle(frame,(x,y),(x+w,y+h),(0,200,0),2)
            cv2.putText(frame, "One face | SPACE: save  Q: cancel",
                        (10,25),cv2.FONT_HERSHEY_SIMPLEX,0.6,(0,255,255),2)
            cv2.imshow("Deep Vision: 3D scan",frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                raise KeyboardInterrupt("Scan cancelled")
            if key != 32 or len(boxes) != 1 or depth_profile(depth, boxes[0]) is None:
                continue
            x,y,w,h = (int(v) for v in boxes[0])
            central = depth[y+h//4:y+3*h//4,x+w//4:x+3*w//4]
            valid = central[(central > 0.2) & (central < 3.0)]
            if len(valid) < 20:
                continue
            reference = float(np.median(valid))
            vertices = []
            for row in range(y+h//8, y+7*h//8, 3):
                for col in range(x+w//8, x+7*w//8, 3):
                    z = float(depth[row,col])
                    if z < 0.2 or z > 3.0 or abs(z-reference) > 0.15:
                        continue
                    px,py,pz = camera.rs.rs2_deproject_pixel_to_point(
                        camera.intrinsics,[col,row],z
                    )
                    blue,green,red = (int(v) for v in frame[row,col])
                    vertices.append((px,py,pz,red,green,blue))
            if not vertices:
                continue
            target = Path(output) if output else (
                Path("scans") / f"user-{user_id}-{datetime.now():%Y%m%d-%H%M%S}.ply"
            )
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open("w",encoding="ascii") as ply:
                ply.write("ply\nformat ascii 1.0\n")
                ply.write(f"element vertex {len(vertices)}\n")
                ply.write("property float x\nproperty float y\nproperty float z\n")
                ply.write("property uchar red\nproperty uchar green\nproperty uchar blue\n")
                ply.write("end_header\n")
                for vertex in vertices:
                    ply.write(" ".join(str(v) for v in vertex) + "\n")
            log_event(connection,"scan3d",f"Point cloud: {target}; points: {len(vertices)}",user_id)
            print(f"Saved {len(vertices)} 3D points to {target}")
            return
    finally:
        camera.close()
        cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description="Deep Vision local prototype")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Set initial administrator password")
    add = sub.add_parser("add-user")
    add.add_argument("name")
    add.add_argument("--role", choices=ROLES, default="worker")
    sub.add_parser("list-users")
    change = sub.add_parser("set-role")
    change.add_argument("id", type=int)
    change.add_argument("role", choices=ROLES)
    deactivate = sub.add_parser("deactivate")
    deactivate.add_argument("id", type=int)
    delete = sub.add_parser("delete-user")
    delete.add_argument("id", type=int)
    register = sub.add_parser("enroll")
    register.add_argument("id", type=int)
    register.add_argument("--demo-2d", action="store_true")
    scan = sub.add_parser("scan3d")
    scan.add_argument("id", type=int)
    scan.add_argument("--output")
    audit = sub.add_parser("audit")
    audit.add_argument("--limit", type=int, default=30)
    client = sub.add_parser("run")
    client.add_argument("--zone", choices=ZONES, default="workplace")
    client.add_argument("--demo-2d", action="store_true")
    client.add_argument("--max-distance", type=float, default=DEFAULT_MAX_DISTANCE)
    args = parser.parse_args()
    connection = connect()
    try:
        if args.command == "init":
            setup(connection)
        elif args.command == "run":
            run_client(connection, args.zone, args.demo_2d, args.max_distance)
        else:
            require_admin(connection)
            if args.command == "add-user":
                name = args.name.strip()
                if not name:
                    raise ValueError("Name cannot be blank")
                with connection:
                    cursor = connection.execute(
                        "INSERT INTO users(name,role) VALUES(?,?)", (name, args.role)
                    )
                print(f"Created user ID {cursor.lastrowid}. Enroll this user next.")
            elif args.command == "list-users":
                for row in connection.execute("SELECT id,name,role,active FROM users"):
                    print(dict(row))
            elif args.command == "set-role":
                with connection:
                    cursor = connection.execute(
                        "UPDATE users SET role=? WHERE id=?", (args.role,args.id)
                    )
                if cursor.rowcount != 1:
                    raise ValueError("User ID not found")
            elif args.command == "deactivate":
                with connection:
                    cursor = connection.execute(
                        "UPDATE users SET active=0 WHERE id=?", (args.id,)
                    )
                if cursor.rowcount != 1:
                    raise ValueError("User ID not found")
            elif args.command == "delete-user":
                with connection:
                    cursor = connection.execute("DELETE FROM users WHERE id=?", (args.id,))
                if cursor.rowcount != 1:
                    raise ValueError("User ID not found")
            elif args.command == "enroll":
                enroll(connection, args.id, args.demo_2d)
            elif args.command == "scan3d":
                scan3d(connection, args.id, args.output)
            elif args.command == "audit":
                for row in connection.execute(
                    "SELECT * FROM events ORDER BY id DESC LIMIT ?",
                    (max(0,args.limit),)
                ):
                    print(dict(row))
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, PermissionError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"Error: {exc}")
        raise SystemExit(1)
