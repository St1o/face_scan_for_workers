"""Desktop prototype from the diploma: camera, employee list and live access tab.

Run this file in PyCharm. It opens immediately; no accounts or passwords are
needed to start. Employee enrolment is performed inside the application.
"""

from __future__ import annotations

import base64
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2

import deep_vision as core


LEVELS = {"Низкий": "visitor", "Средний": "worker", "Высокий": "admin"}
LEVEL_NAMES = {-1: "Нет доступа", 0: "Низкий", 1: "Средний", 2: "Высокий"}


class DeepVisionApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Deep Vision — сотрудники и доступ")
        self.root.geometry("1080x740")
        self.db = core.connect()
        self.vision = core.Vision()
        self.vision.train(self.db)
        self.camera = None
        self.photo = None
        self.current_level = -1
        self.current_people = "Никого нет перед камерой"
        self.pending_key = None
        self.pending_count = 0
        self.registration = None
        self.smile_count = 0
        self.last_smile = 0.0
        self.tick_count = 0
        self.document = self._read_document()

        self._build_ui()
        self._refresh_employees()
        self._show_access()
        self._open_camera()
        self.root.after(100, self._tick)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _read_document(self):
        row = self.db.execute(
            "SELECT value FROM settings WHERE key='demo_message'"
        ).fetchone()
        return row["value"] if row else "Демонстрационный документ. Высокий уровень может его изменять."

    def _build_ui(self):
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=12)
        trainer = ttk.Frame(self.tabs, padding=12)
        employees = ttk.Frame(self.tabs, padding=12)
        access = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(trainer, text="Камера и обучение")
        self.tabs.add(employees, text="Сотрудники")
        self.tabs.add(access, text="Проверка доступа")

        trainer.columnconfigure(0, weight=3)
        trainer.columnconfigure(1, weight=2)
        trainer.rowconfigure(1, weight=1)
        ttk.Label(trainer, text="Камера включается при открытии программы.").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )
        self.preview = ttk.Label(trainer, text="Открываю камеру…", anchor="center")
        self.preview.grid(row=1, column=0, sticky="nsew", padx=(0, 15))
        self.camera_status = tk.StringVar(value="Подключение камеры…")
        ttk.Label(trainer, textvariable=self.camera_status, wraplength=630).grid(
            row=2, column=0, sticky="w", pady=8
        )

        form = ttk.LabelFrame(trainer, text="Добавить сотрудника", padding=14)
        form.grid(row=1, column=1, sticky="new")
        self.name = self._entry(form, 0, "Имя")
        self.phone = self._entry(form, 1, "Телефон (необязательно)")
        self.birth = self._entry(form, 2, "Дата рождения (необязательно)")
        ttk.Label(form, text="Уровень доступа").grid(row=6, column=0, sticky="w")
        self.role = ttk.Combobox(
            form, values=list(LEVELS), state="readonly", width=24
        )
        self.role.set("Низкий")
        self.role.grid(row=7, column=0, sticky="ew", pady=(2, 12))
        self.add_button = ttk.Button(form, text="Снять лицо и добавить", command=self._begin_enroll)
        self.add_button.grid(row=8, column=0, sticky="ew")
        ttk.Label(
            form,
            text="Встаньте перед камерой. После нажатия программа сама снимет 8 кадров."
                 " Поворачивайте голову понемногу.",
            wraplength=260,
        ).grid(row=9, column=0, sticky="w", pady=(12, 0))
        ttk.Button(form, text="3D-скан с RealSense", command=self._scan3d).grid(
            row=10, column=0, sticky="ew", pady=(15, 0)
        )

        self.table = ttk.Treeview(
            employees, columns=("id", "name", "phone", "birth", "level"),
            show="headings", height=18,
        )
        for key, title, width in (
            ("id", "ID", 50), ("name", "Имя", 210),
            ("phone", "Телефон", 180), ("birth", "Дата рождения", 155),
            ("level", "Доступ", 110),
        ):
            self.table.heading(key, text=title)
            self.table.column(key, width=width)
        self.table.pack(fill="both", expand=True)
        ttk.Button(employees, text="Удалить выбранного сотрудника", command=self._delete_person).pack(
            anchor="e", pady=10
        )

        self.access_status = tk.StringVar()
        ttk.Label(access, textvariable=self.access_status, font=("Arial", 15)).pack(
            anchor="w", pady=(0, 15)
        )
        ttk.Label(
            access,
            text="Высокий уровень — чтение и запись; средний — только чтение; "
                 "низкий и неопознанный — содержимое скрыто.",
            wraplength=880,
        ).pack(anchor="w", pady=(0, 10))
        self.hidden = ttk.Label(access, text="Документ недоступен", font=("Arial", 14))
        self.text = tk.Text(access, height=18, wrap="word", font=("Arial", 12))
        self.text.bind("<KeyRelease>", self._save_document)
        self.signal_status = tk.StringVar(value="Сигнал: не обнаружен")
        ttk.Label(access, textvariable=self.signal_status).pack(anchor="w", pady=12)

    @staticmethod
    def _entry(container, row, label):
        ttk.Label(container, text=label).grid(row=row * 2, column=0, sticky="w")
        field = ttk.Entry(container, width=27)
        field.grid(row=row * 2 + 1, column=0, sticky="ew", pady=(2, 10))
        return field

    def _open_camera(self):
        if self.camera is not None:
            return
        capture = cv2.VideoCapture(0)
        if capture.isOpened():
            self.camera = capture
            self.camera_status.set("Камера работает. Программа готова.")
        else:
            capture.release()
            self.camera_status.set("Камера не найдена или занята другой программой.")

    def _tick(self):
        if not self.root.winfo_exists():
            return
        if self.camera is None:
            self.tick_count += 1
            if self.tick_count % 30 == 0:
                self._open_camera()
            self.root.after(100, self._tick)
            return
        ok, frame = self.camera.read()
        if not ok:
            self.camera.release()
            self.camera = None
            self.current_level = -1
            self.current_people = "Никого нет перед камерой"
            self._show_access()
            self.camera_status.set("Камера перестала передавать изображение; переподключаю…")
            self.root.after(100, self._tick)
            return
        gray, boxes = self.vision.detect(frame)
        if self.registration is not None:
            self._collect_sample(gray, boxes)
        self._update_access(gray, boxes)
        for x, y, w, h in boxes:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (55, 175, 65), 2)
        # Tkinter supports base64 PNG images without an extra imaging package.
        resized = cv2.resize(frame, (640, 480))
        success, png = cv2.imencode(".png", resized)
        if success:
            self.photo = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
            self.preview.configure(image=self.photo, text="")
        self.tick_count += 1
        self.root.after(100, self._tick)

    def _begin_enroll(self):
        if self.registration is not None:
            self.registration = None
            self.add_button.configure(text="Снять лицо и добавить")
            self.camera_status.set("Запись отменена; сотрудник не добавлен.")
            return
        name = self.name.get().strip()
        if not name:
            messagebox.showinfo("Имя", "Укажите имя сотрудника.")
            return
        if self.camera is None:
            messagebox.showinfo("Камера", "Сначала подключите веб-камеру.")
            return
        self.registration = {
            "name": name, "phone": self.phone.get().strip(),
            "birth_date": self.birth.get().strip(), "role": LEVELS[self.role.get()],
            "samples": [], "last_capture": 0.0,
        }
        self.add_button.configure(text="Отменить запись")
        self.camera_status.set("Запись началась: держите в кадре только одно лицо.")

    def _collect_sample(self, gray, boxes):
        if len(boxes) != 1:
            self.camera_status.set("Для записи нужен ровно один человек в кадре.")
            return
        job = self.registration
        now = time.monotonic()
        if now - job["last_capture"] < 0.45:
            return
        image = self.vision.crop(gray, boxes[0])
        if cv2.Laplacian(image, cv2.CV_64F).var() < 30:
            self.camera_status.set("Кадр размытый. Остановитесь и посмотрите в камеру.")
            return
        success, png = cv2.imencode(".png", image)
        if not success:
            return
        job["samples"].append(png.tobytes())
        job["last_capture"] = now
        self.camera_status.set(f"Снято {len(job['samples'])}/{core.MIN_SAMPLES} кадров")
        if len(job["samples"]) < core.MIN_SAMPLES:
            return
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO users(name, role, phone, birth_date) VALUES(?,?,?,?)",
                (job["name"], job["role"], job["phone"], job["birth_date"]),
            )
            self.db.executemany(
                "INSERT INTO samples(user_id,image) VALUES(?,?)",
                ((cursor.lastrowid, sample) for sample in job["samples"]),
            )
        core.log_event(self.db, "enrolled", "Added from desktop app", cursor.lastrowid)
        self.registration = None
        self.add_button.configure(text="Снять лицо и добавить")
        self.vision = core.Vision()
        self.vision.train(self.db)
        self._refresh_employees()
        self.name.delete(0, "end")
        self.phone.delete(0, "end")
        self.birth.delete(0, "end")
        self.camera_status.set("Сотрудник добавлен. Теперь его лицо можно распознать.")

    def _update_access(self, gray, boxes):
        roles = []
        people = []
        recognized = []
        for box in boxes:
            candidate, _ = self.vision.predict(
                self.vision.crop(gray, box), core.DEFAULT_MAX_DISTANCE
            )
            row = self.db.execute(
                "SELECT id,name,role FROM users WHERE id=? AND active=1", (candidate,)
            ).fetchone() if candidate is not None else None
            if row:
                roles.append(row["role"])
                people.append(row["name"])
                recognized.append((row, box))
            else:
                roles.append(None)
                people.append("Неизвестный человек")
        proposed = core.effective_level(roles)
        label = ", ".join(people) if people else "Никого нет перед камерой"
        key = (proposed, label)
        if proposed < self.current_level:
            self.pending_key, self.pending_count = None, 0
            self.current_level, self.current_people = proposed, label
            self._show_access()
        elif key != self.pending_key:
            self.pending_key, self.pending_count = key, 1
        else:
            self.pending_count += 1
            if self.pending_count >= 3 and (
                proposed != self.current_level or label != self.current_people
            ):
                self.current_level, self.current_people = proposed, label
                self._show_access()
        if len(recognized) == 1 and len(boxes) == 1 and proposed >= 0:
            if self.vision.is_smiling(gray, boxes[0]):
                self.smile_count += 1
            else:
                self.smile_count = 0
            if self.smile_count >= 4 and time.monotonic() - self.last_smile > 6:
                self.last_smile = time.monotonic()
                self.smile_count = 0
                self.signal_status.set(f"Сигнал: улыбка ({recognized[0][0]['name']})")
                core.log_event(self.db, "smile_signal", "Smile detected",
                               recognized[0][0]["id"])
        else:
            self.smile_count = 0

    def _show_access(self):
        self.access_status.set(
            f"{self.current_people}  ·  {LEVEL_NAMES[self.current_level]}"
        )
        self.text.pack_forget()
        self.hidden.pack_forget()
        if self.current_level < 1:
            self.hidden.pack(anchor="w", pady=25)
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            return
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.document)
        self.text.configure(state="normal" if self.current_level >= 2 else "disabled")
        self.text.pack(fill="both", expand=True)

    def _save_document(self, _event):
        if self.current_level < 2:
            return
        content = self.text.get("1.0", "end-1c")
        if content != self.document:
            self.document = content
            with self.db:
                self.db.execute(
                    "INSERT INTO settings(key,value) VALUES('demo_message',?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (content,)
                )

    def _refresh_employees(self):
        for item in self.table.get_children():
            self.table.delete(item)
        for row in self.db.execute(
            "SELECT id,name,phone,birth_date,role FROM users WHERE active=1 ORDER BY id"
        ):
            level = next(label for label, role in LEVELS.items() if role == row["role"])
            self.table.insert("", "end", iid=str(row["id"]), values=(
                row["id"], row["name"], row["phone"], row["birth_date"], level
            ))

    def _delete_person(self):
        selection = self.table.selection()
        if not selection:
            messagebox.showinfo("Сотрудники", "Выберите строку в списке.")
            return
        identifier = int(selection[0])
        if not messagebox.askyesno("Удаление", "Удалить сотрудника и его снимки лица?"):
            return
        with self.db:
            self.db.execute("DELETE FROM users WHERE id=?", (identifier,))
        self.vision = core.Vision()
        self.vision.train(self.db)
        self.current_level = -1
        self.current_people = "Никого нет перед камерой"
        self._show_access()
        self._refresh_employees()

    def _scan3d(self):
        selection = self.table.selection()
        if not selection:
            messagebox.showinfo("3D-скан", "Выберите сотрудника во вкладке «Сотрудники».")
            return
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        try:
            core.scan3d(self.db, int(selection[0]), None)
        except (RuntimeError, KeyboardInterrupt) as exc:
            messagebox.showinfo("3D-скан", str(exc))
        finally:
            self._open_camera()

    def _close(self):
        if self.camera is not None:
            self.camera.release()
        self.db.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    DeepVisionApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
