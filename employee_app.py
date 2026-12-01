"""Employee application: face login, self-registration, granted files and notices."""
from __future__ import annotations

import base64
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2

import deep_vision as vision
import demo_files
import platform_data as data
import ui_style


class EmployeeApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Deep Vision — сотрудник")
        self.root.geometry("980x720")
        self.root.minsize(780, 590)
        ui_style.apply(self.root)
        ui_style.help_menu(self.root, ui_style.EMPLOYEE_HELP)
        self.db = data.connect()
        demo_files.ensure_files()
        self.camera = None
        self.model = vision.Vision()
        self.model.train(self.db)
        self.state = "idle"
        self.samples = []
        self.last_sample = 0.0
        self.login_started = 0.0
        self.last_candidate = None
        self.streak = 0
        self.user_id = None
        self.session_id = None
        self.viewer = None
        self.open_key = None
        self.video = None
        self.video_photo = None
        self.photo = None
        self._ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self._frame)
        self.root.after(3000, self._poll)

    def _ui(self):
        self.status = tk.StringVar(value="Нажмите «Вход», чтобы проверить лицо")
        ttk.Label(self.root, text="РАБОЧЕЕ МЕСТО · СОТРУДНИК", foreground=ui_style.BLUE,
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=20, pady=(16, 0))
        ttk.Label(self.root, textvariable=self.status, font=("Segoe UI", 15, "bold"), wraplength=850).pack(
            anchor="w", padx=20, pady=16
        )
        self.camera_label = ttk.Label(self.root, text="Камера выключена")
        self.camera_label.pack(pady=5)
        buttons = ttk.Frame(self.root)
        self.login_controls = buttons
        buttons.pack(pady=12)
        self.login_button = ttk.Button(buttons, text="Вход", style="Accent.TButton", command=self.login)
        self.login_button.pack(side="left", padx=8)
        ttk.Button(buttons, text="Повторить", command=self.login).pack(side="left", padx=8)
        ttk.Button(buttons, text="Зарегистрироваться", command=self.registration_form).pack(
            side="left", padx=8
        )
        self.form = ttk.LabelFrame(self.root, text="Новый сотрудник", padding=12)
        ttk.Label(self.form, text="Имя").grid(row=0, column=0, sticky="w")
        self.name = ttk.Entry(self.form, width=24)
        self.name.grid(row=1, column=0, padx=5, pady=5)
        ttk.Label(self.form, text="Телефон").grid(row=0, column=1, sticky="w")
        self.phone = ttk.Entry(self.form, width=24)
        self.phone.grid(row=1, column=1, padx=5, pady=5)
        ttk.Label(self.form, text="Дата рождения").grid(row=0, column=2, sticky="w")
        self.birth = ttk.Entry(self.form, width=24)
        self.birth.grid(row=1, column=2, padx=5, pady=5)
        ttk.Button(self.form, text="Сканировать лицо", command=self.register).grid(
            row=2, column=0, columnspan=3, pady=8
        )
        self.files_frame = ttk.LabelFrame(self.root, text="Мои доступные файлы", padding=12)
        self.files = ttk.Treeview(self.files_frame, columns=("name", "level"), show="headings", height=10)
        self.files.heading("name", text="Файл")
        self.files.heading("level", text="Требуемый уровень")
        self.files.column("name", width=490)
        self.files.column("level", width=170)
        self.files.pack(fill="both", expand=True)
        self.files.bind("<Double-1>", self.open_selected)
        ttk.Button(self.files_frame, text="Открыть выбранный файл", style="Accent.TButton", command=self.open_selected).pack(
            anchor="e", pady=8
        )
        ttk.Button(self.files_frame, text="Предложить новый файл", command=self.request_file).pack(
            anchor="e", pady=4
        )
        ttk.Button(self.files_frame, text="Выйти", command=self.logout).pack(anchor="e")

    def request_file(self):
        if self.session_id is None:
            return
        path = filedialog.askopenfilename(parent=self.root, title="Выберите файл для заявки",
            filetypes=[("Документы и видео", "*.docx *.xlsx *.mp4 *.txt")])
        if path:
            try:
                data.add_file(self.db, path, owner_id=self.user_id)
            except (ValueError, OSError, PermissionError) as exc:
                messagebox.showwarning("Новый файл", str(exc))
            else:
                messagebox.showinfo("Новый файл", "Файл отправлен администратору. Он появится после одобрения.")

    def _start_camera(self):
        if self.camera is None:
            self.camera = cv2.VideoCapture(0)
            if not self.camera.isOpened():
                self.camera.release()
                self.camera = None
                messagebox.showerror("Камера", "Камера не найдена или занята другой программой")
                return False
        return True

    def _stop_camera(self):
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        self.camera_label.configure(image="", text="Камера выключена")
        self.photo = None

    def login(self):
        if self.session_id:
            self.logout()
        self.form.pack_forget()
        self.model = vision.Vision()
        self.model.train(self.db)
        if not self._start_camera():
            return
        self.state = "login"
        self.login_started = time.monotonic()
        self.last_candidate = None
        self.streak = 0
        self.status.set("Смотрим в камеру. Подождите несколько секунд…")

    def registration_form(self):
        if self.session_id:
            self.logout()
        self.state = "idle"
        self.form.pack(fill="x", padx=20, pady=8)
        self.status.set("Введите данные о себе. Уровень доступа назначит администратор.")

    def register(self):
        if not self.name.get().strip():
            messagebox.showinfo("Регистрация", "Введите имя")
            return
        if not self._start_camera():
            return
        self.samples = []
        self.last_sample = 0.0
        self.state = "register"
        self.status.set("Сканирование: смотрите в камеру и слегка поворачивайте голову")

    def _frame(self):
        if self.camera is not None:
            ok, frame = self.camera.read()
            if ok:
                gray, boxes = self.model.detect(frame)
                for x, y, w, h in boxes:
                    cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 190, 70), 2)
                if self.state == "register":
                    self._register_frame(gray, boxes)
                elif self.state == "login":
                    self._login_frame(gray, boxes)
                ok_png, png = cv2.imencode(".png", cv2.resize(frame, (520, 360)))
                if ok_png and self.camera is not None:
                    self.photo = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                    self.camera_label.configure(image=self.photo, text="")
            else:
                self.status.set("Нет изображения с камеры. Нажмите «Повторить»")
                self.state = "idle"
                self._stop_camera()
        self.root.after(100, self._frame)

    def _register_frame(self, gray, boxes):
        if len(boxes) != 1:
            self.status.set("Для регистрации в кадре должно быть ровно одно лицо")
            return
        if time.monotonic() - self.last_sample < 0.45:
            return
        face = self.model.crop(gray, boxes[0])
        if cv2.Laplacian(face, cv2.CV_64F).var() < 30:
            self.status.set("Кадр размыт. Посмотрите в камеру неподвижно")
            return
        ok, png = cv2.imencode(".png", face)
        if not ok:
            return
        self.samples.append(png.tobytes())
        self.last_sample = time.monotonic()
        self.status.set(f"Снято {len(self.samples)}/{vision.MIN_SAMPLES} кадров")
        if len(self.samples) == vision.MIN_SAMPLES:
            user_id = data.add_employee(self.db, self.name.get(), self.phone.get(),
                                        self.birth.get(), approved=False)
            data.enroll(self.db, user_id, self.samples)
            self.state = "idle"
            self._stop_camera()
            self.form.pack_forget()
            self.status.set(f"Заявка №{user_id} отправлена администратору. Ожидайте назначения доступа.")
            messagebox.showinfo("Регистрация", "Лицо сохранено. Администратор получил новую заявку.")

    def _login_frame(self, gray, boxes):
        if len(boxes) == 1 and self.model.trained:
            user_id, _ = self.model.predict(self.model.crop(gray, boxes[0]),
                                             vision.DEFAULT_MAX_DISTANCE)
            if user_id == self.last_candidate and user_id is not None:
                self.streak += 1
            else:
                self.last_candidate, self.streak = user_id, 1
            if self.streak >= 5 and user_id is not None:
                person = self.db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
                self.state = "idle"
                self._stop_camera()
                if not person or not person["active"]:
                    self.status.set("Профиль отключён. Обратитесь к администратору.")
                elif person["approval"] != "approved":
                    self.status.set("Лицо найдено. Администратор ещё не назначил уровень доступа.")
                else:
                    self.user_id = user_id
                    self.session_id = data.start_session(self.db, user_id)
                    self.status.set(f"Вход выполнен: {person['name']} · {data.LEVEL_LABELS[person['role']]}")
                    self.login_controls.pack_forget()
                    self.camera_label.pack_forget()
                    self._refresh_files()
                    self.files_frame.pack(fill="both", expand=True, padx=20, pady=8)
                return
        else:
            self.last_candidate, self.streak = None, 0
        if time.monotonic() - self.login_started > 8:
            self.state = "idle"
            self._stop_camera()
            self.status.set("Лицо не найдено в базе. Нажмите «Повторить» или «Зарегистрироваться».")

    def _refresh_files(self):
        for child in self.files.get_children():
            self.files.delete(child)
        if self.user_id is None:
            return
        for record in data.catalog(self.db):
            if data.can_open(self.db, self.user_id, record["key"]):
                self.files.insert("", "end", iid=record["key"],
                                  values=(record["name"], record["level"]))

    def open_selected(self, _event=None):
        selected = self.files.selection()
        if not selected or self.session_id is None:
            return
        key = selected[0]
        self._close_viewer()
        try:
            data.open_file(self.db, self.session_id, key)
        except PermissionError as exc:
            messagebox.showwarning("Доступ", str(exc))
            self._refresh_files()
            return
        self.open_key = key
        self.viewer = tk.Toplevel(self.root)
        self.viewer.title(data.item(key, self.db)["name"])
        self.viewer.geometry("700x460")
        self.viewer.protocol("WM_DELETE_WINDOW", self._close_viewer)
        if data.item(key, self.db)["kind"] == "mp4":
            self.video = cv2.VideoCapture(str(demo_files.path_for(key, self.db)))
            self.video_label = ttk.Label(self.viewer)
            self.video_label.pack(expand=True)
            self._video_frame()
        else:
            text = tk.Text(self.viewer, wrap="word", font=("Arial", 13))
            try:
                text.insert("1.0", demo_files.preview_text(key, self.db))
            except (OSError, ValueError, KeyError) as exc:
                text.insert("1.0", f"Не удалось прочитать файл: {exc}")
            text.configure(state="disabled")
            text.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Button(self.viewer, text="Закрыть файл", command=self._close_viewer).pack(pady=6)

    def _video_frame(self):
        if self.viewer is None or self.video is None:
            return
        ok, frame = self.video.read()
        if not ok:
            self.video.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.video.read()
        if ok:
            ok_png, png = cv2.imencode(".png", frame)
            if ok_png:
                self.video_photo = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
                self.video_label.configure(image=self.video_photo)
        self.root.after(125, self._video_frame)

    def _close_viewer(self):
        if self.video is not None:
            self.video.release()
            self.video = None
        if self.viewer is not None:
            self.viewer.destroy()
            self.viewer = None
        self.open_key = None
        if self.session_id:
            data.close_file(self.db, self.session_id)

    def _poll(self):
        if self.session_id and self.user_id:
            person = self.db.execute("SELECT role,approval,active,name FROM users WHERE id=?",
                                     (self.user_id,)).fetchone()
            if not person or not person["active"] or person["approval"] != "approved":
                self.logout()
                self.status.set("Доступ отозван администратором")
            else:
                data.heartbeat(self.db, self.session_id)
                self.status.set(f"Онлайн: {person['name']} · {data.LEVEL_LABELS[person['role']]}")
                if self.viewer and not data.can_open(self.db, self.user_id, self.open_key):
                    self._close_viewer()
                self._refresh_files()
                notes = self.db.execute("SELECT id,text FROM remarks WHERE user_id=? AND read_at IS NULL ORDER BY id",
                                        (self.user_id,)).fetchall()
                for note in notes:
                    with self.db:
                        self.db.execute("UPDATE remarks SET read_at=? WHERE id=?", (data.now(), note["id"]))
                    messagebox.showinfo("Сообщение администратора", note["text"])
        self.root.after(3000, self._poll)

    def logout(self):
        self._close_viewer()
        if self.session_id:
            data.end_session(self.db, self.session_id)
        self.session_id = self.user_id = None
        self.files_frame.pack_forget()
        self.camera_label.pack(pady=5)
        self.login_controls.pack(pady=12)
        self.status.set("Вы вышли. Для входа нажмите «Вход».")

    def close(self):
        self.state = "idle"
        self._stop_camera()
        self.logout()
        self.db.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    EmployeeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
