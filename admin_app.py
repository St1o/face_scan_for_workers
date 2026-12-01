"""Administrator application: personnel, live status, permissions and history."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import deep_vision as vision
import demo_files
import platform_data as data
import ui_style


class AdminApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Deep Vision — администратор")
        self.root.geometry("1200x790")
        self.root.minsize(980, 650)
        ui_style.apply(self.root)
        ui_style.help_menu(self.root, ui_style.ADMIN_HELP)
        self.db = data.connect()
        demo_files.ensure_files()
        self.shown_pending = set()
        self.selected_id = None
        self._build_ui()
        self._refresh()
        self.root.after(2500, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build_ui(self):
        self.alert = tk.StringVar(value="Заявок на доступ: 0")
        ttk.Label(self.root, text="DEEP VISION · АДМИНИСТРАТОР", foreground=ui_style.BLUE,
                  font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
        ttk.Label(self.root, textvariable=self.alert, font=("Segoe UI", 14, "bold")).pack(
            anchor="w", padx=14, pady=10
        )
        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=8)
        people_tab = ttk.Frame(self.tabs, padding=10)
        permissions_tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(people_tab, text="Персонал и статусы")
        self.tabs.add(permissions_tab, text="Доступ к файлам")
        uploads_tab = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(uploads_tab, text="Новые файлы")

        self.people = ttk.Treeview(
            people_tab, columns=("id","name","role","approval","online","file"),
            show="headings", height=16
        )
        for key, text, width in (
            ("id","ID",48),("name","Имя",175),("role","Уровень",90),
            ("approval","Заявка",120),("online","Статус",85),("file","Открыт файл",260)
        ):
            self.people.heading(key, text=text)
            self.people.column(key, width=width)
        self.people.pack(fill="both", expand=True)
        self.people.bind("<<TreeviewSelect>>", self._select)
        controls = ttk.Frame(people_tab)
        controls.pack(fill="x", pady=10)
        ttk.Label(controls, text="Уровень:").pack(side="left")
        self.role = ttk.Combobox(controls, values=list(data.LEVEL_LABELS.values()),
                                 state="readonly", width=13)
        self.role.pack(side="left", padx=6)
        ttk.Button(controls, text="Назначить / изменить", style="Accent.TButton", command=self._approve).pack(side="left", padx=5)
        ttk.Button(controls, text="Карточка и история", command=self._details).pack(side="left", padx=5)
        ttk.Button(controls, text="Снять лицо", command=self._enroll).pack(side="left", padx=5)
        ttk.Button(controls, text="Удалить", command=self._disable).pack(side="left", padx=5)
        note_row = ttk.Frame(people_tab)
        note_row.pack(fill="x", pady=5)
        ttk.Label(note_row, text="Замечание:").pack(side="left")
        self.note = ttk.Entry(note_row, width=65)
        self.note.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(note_row, text="Отправить сотруднику", command=self._send_note).pack(side="left")
        form = ttk.LabelFrame(people_tab, text="Добавить сотрудника администратором", padding=9)
        form.pack(fill="x", pady=10)
        self.fields = {}
        for i, (key, label) in enumerate((
            ("name","Имя"),("phone","Телефон"),("birth_date","Дата рождения")
        )):
            ttk.Label(form, text=label).grid(row=0, column=i, sticky="w", padx=4)
            entry = ttk.Entry(form, width=25)
            entry.grid(row=1, column=i, padx=4, pady=6)
            self.fields[key] = entry
        ttk.Button(form, text="Добавить", command=self._add_person).grid(row=1, column=3, padx=8)
        ttk.Label(form, text="Затем выберите сотрудника в таблице и нажмите «Снять лицо»."
                  ).grid(row=2, column=0, columnspan=4, sticky="w")

        ttk.Label(permissions_tab, text="Выберите сотрудника на вкладке «Персонал и статусы»."
                  ).pack(anchor="w", pady=5)
        self.permission_title = tk.StringVar(value="Сотрудник не выбран")
        ttk.Label(permissions_tab, textvariable=self.permission_title,
                  font=("Arial", 14)).pack(anchor="w", pady=10)
        self.permission_table = ttk.Treeview(
            permissions_tab, columns=("file", "level", "access"), show="headings", height=15
        )
        for key, label, width in (
            ("file","Файл",420),("level","Требуемый уровень",180),
            ("access","Доступ сотрудника",180)
        ):
            self.permission_table.heading(key, text=label)
            self.permission_table.column(key, width=width)
        self.permission_table.pack(fill="both", expand=True)
        ttk.Label(permissions_tab, text="При повышении уровня доступны также файлы нижних уровней."
                  ).pack(anchor="w", pady=6)

        ttk.Label(uploads_tab, text="Добавить файл или папку. Уровень задаёт администратор.").pack(anchor="w", pady=6)
        upload_controls = ttk.Frame(uploads_tab)
        upload_controls.pack(fill="x", pady=6)
        ttk.Label(upload_controls, text="Уровень файла:").pack(side="left")
        self.file_role = ttk.Combobox(upload_controls, state="readonly", width=13,
                                      values=list(data.LEVEL_LABELS.values()))
        self.file_role.set("Низкий")
        self.file_role.pack(side="left", padx=8)
        ttk.Button(upload_controls, text="Добавить файл", style="Accent.TButton", command=self._add_file).pack(side="left", padx=5)
        ttk.Button(upload_controls, text="Создать папку", command=self._add_folder).pack(side="left", padx=5)
        ttk.Label(uploads_tab, text="Заявки сотрудников: выберите строку, назначьте уровень и примите решение.").pack(anchor="w", pady=10)
        self.requests = ttk.Treeview(uploads_tab, columns=("id", "owner", "filename"), show="headings", height=12)
        for key, label, width in (("id", "ID", 60), ("owner", "Сотрудник", 210), ("filename", "Файл", 420)):
            self.requests.heading(key, text=label)
            self.requests.column(key, width=width)
        self.requests.pack(fill="both", expand=True)
        decision = ttk.Frame(uploads_tab)
        decision.pack(anchor="e", pady=8)
        ttk.Button(decision, text="Разрешить", command=lambda: self._decide_file(True)).pack(side="left", padx=5)
        ttk.Button(decision, text="Отклонить", command=lambda: self._decide_file(False)).pack(side="left", padx=5)

    def _chosen_file_role(self):
        return next((key for key, label in data.LEVEL_LABELS.items() if label == self.file_role.get()), "visitor")

    def _add_file(self):
        path = filedialog.askopenfilename(parent=self.root, title="Выберите файл",
            filetypes=[("Документы и видео", "*.docx *.xlsx *.mp4 *.txt")])
        if path:
            try:
                data.add_file(self.db, path, role=self._chosen_file_role())
            except (OSError, ValueError) as exc:
                messagebox.showwarning("Добавление файла", str(exc))
            self._refresh()

    def _add_folder(self):
        from tkinter import simpledialog
        name = simpledialog.askstring("Новая папка", "Название папки:", parent=self.root)
        if name is not None:
            try:
                data.add_file(self.db, name, role=self._chosen_file_role(), directory=True)
            except (OSError, ValueError) as exc:
                messagebox.showwarning("Создание папки", str(exc))
            self._refresh()

    def _decide_file(self, approved):
        selection = self.requests.selection()
        if not selection:
            messagebox.showinfo("Заявки", "Выберите файл в списке заявок")
            return
        try:
            data.decide_file(self.db, int(selection[0]), approved, self._chosen_file_role())
        except ValueError as exc:
            messagebox.showwarning("Заявки", str(exc))
        self._refresh()

    def _refresh(self):
        selected = self.selected_id
        online = data.online_sessions(self.db)
        for row in self.people.get_children():
            self.people.delete(row)
        for person in self.db.execute("SELECT * FROM users WHERE active=1 ORDER BY id DESC"):
            session = online.get(person["id"])
            file_record = data.item(session["current_file"], self.db) if session and session["current_file"] else None
            self.people.insert("", "end", iid=str(person["id"]), values=(
                person["id"], person["name"], data.LEVEL_LABELS[person["role"]],
                "Ожидает" if person["approval"] == "pending" else "Выдан",
                "Онлайн" if session else "Не в сети", file_record["name"] if file_record else "—"
            ))
        if selected is not None and self.people.exists(str(selected)):
            self.people.selection_set(str(selected))
        self._refresh_permissions()
        for row in self.requests.get_children():
            self.requests.delete(row)
        for row in data.file_requests(self.db):
            self.requests.insert("", "end", iid=str(row["id"]),
                                 values=(row["id"], row["owner_name"], row["filename"]))
        self.alert.set(f"Новых сотрудников: {data.pending_count(self.db)} · Заявок на файлы: {len(data.file_requests(self.db))}")

    def _select(self, _event=None):
        selection = self.people.selection()
        if not selection:
            return
        self.selected_id = int(selection[0])
        person = self.db.execute("SELECT role FROM users WHERE id=?", (self.selected_id,)).fetchone()
        if person:
            self.role.set(data.LEVEL_LABELS[person["role"]])
        self._refresh_permissions()

    def _refresh_permissions(self):
        for entry in self.permission_table.get_children():
            self.permission_table.delete(entry)
        if self.selected_id is None:
            return
        person = self.db.execute("SELECT name,role,approval FROM users WHERE id=?",
                                 (self.selected_id,)).fetchone()
        if not person:
            return
        self.permission_title.set(f"{person['name']} · {data.LEVEL_LABELS[person['role']]}")
        for record in data.catalog(self.db):
            self.permission_table.insert("", "end", values=(
                record["name"], record["level"],
                "Есть" if data.can_open(self.db, self.selected_id, record["key"]) else "Нет"
            ))

    def _require_selected(self):
        if self.selected_id is None:
            messagebox.showinfo("Сотрудник", "Сначала выберите сотрудника в таблице")
            return False
        return True

    def _approve(self):
        if not self._require_selected():
            return
        role = next((key for key, label in data.LEVEL_LABELS.items() if label == self.role.get()), None)
        if not role:
            messagebox.showinfo("Доступ", "Выберите уровень доступа")
            return
        data.approve(self.db, self.selected_id, role)
        self._refresh()

    def _add_person(self):
        try:
            identifier = data.add_employee(self.db,
                self.fields["name"].get(), self.fields["phone"].get(),
                self.fields["birth_date"].get(), approved=True
            )
        except ValueError as exc:
            messagebox.showinfo("Сотрудник", str(exc))
            return
        for field in self.fields.values():
            field.delete(0, "end")
        self.selected_id = identifier
        self._refresh()
        messagebox.showinfo("Сотрудник", "Профиль создан с низким уровнем."
                            " Выберите уровень и снимите лицо сотрудника.")

    def _enroll(self):
        if not self._require_selected():
            return
        messagebox.showinfo("Снимки лица", "В камере должен быть один человек. Нажмите пробел"
                            " восемь раз, меняя положение головы; Q отменяет запись.")
        try:
            vision.enroll(self.db, self.selected_id, demo_2d=True)
        except (RuntimeError, KeyboardInterrupt) as exc:
            messagebox.showwarning("Камера", str(exc))

    def _disable(self):
        if not self._require_selected():
            return
        if not messagebox.askyesno("Удалить сотрудника", "Отключить доступ? История сохранится."):
            return
        data.disable(self.db, self.selected_id)
        self.selected_id = None
        self.permission_title.set("Сотрудник не выбран")
        self._refresh()

    def _send_note(self):
        if not self._require_selected():
            return
        try:
            data.add_remark(self.db, self.selected_id, self.note.get())
        except ValueError as exc:
            messagebox.showinfo("Замечание", str(exc))
            return
        self.note.delete(0, "end")
        messagebox.showinfo("Замечание", "Отправлено. Сотрудник увидит его во время работы.")

    def _history_text(self, user_id):
        person = self.db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not person:
            return "Сотрудник не найден"
        lines = [f"История: {person['name']} (ID {user_id})", ""]
        for event in self.db.execute(
            "SELECT at,item_key,action FROM file_history WHERE user_id=? ORDER BY id DESC", (user_id,)
        ):
            item = data.item(event["item_key"], self.db)
            lines.append(f"{event['at']} | Открыт: {item['name'] if item else event['item_key']}")
        if len(lines) == 2:
            lines.append("Файлы пока не открывались")
        lines.extend(("", "Другие действия:"))
        for event in self.db.execute(
            "SELECT timestamp,kind,detail FROM events WHERE user_id=? ORDER BY id DESC", (user_id,)
        ):
            labels = {"login": "Вход по лицу", "logout": "Выход", "role_changed": "Изменён уровень доступа",
                      "face_enrolled": "Сохранено лицо", "registration": "Регистрация", "deactivated": "Доступ отключён",
                      "remark": "Замечание", "file_requested": "Запрос на добавление файла",
                      "file_added": "Добавлен файл", "file_approved": "Файл одобрен", "file_rejected": "Файл отклонён",
                      "enrolled": "Добавлен сотрудник", "smile_signal": "Обнаружена улыбка",
                      "access_granted": "Доступ разрешён", "access_denied": "Доступ запрещён",
                      "scan3d": "Трёхмерное сканирование"}
            detail = {"Face verified": "Лицо подтверждено", "Employee signed out": "Сотрудник вышел",
                      "Face samples saved": "Сохранены снимки лица", "New employee profile": "Новый сотрудник",
                      "Administrator removed user": "Администратор отключил доступ",
                      "Added from desktop app": "Добавлен через приложение",
                      "Smile detected": "Обнаружена улыбка"}.get(event['detail'], event['detail'])
            lines.append(f"{event['timestamp']} | {labels.get(event['kind'], event['kind'])} | {detail}")
        lines.extend(("", "Замечания:"))
        for note in self.db.execute("SELECT at,text FROM remarks WHERE user_id=? ORDER BY id DESC", (user_id,)):
            lines.append(f"{note['at']} | {note['text']}")
        return "\n".join(lines)

    def _details(self):
        if not self._require_selected():
            return
        person = self.db.execute("SELECT * FROM users WHERE id=?", (self.selected_id,)).fetchone()
        window = tk.Toplevel(self.root)
        window.title(f"Карточка и журнал: {person['name']}")
        window.geometry("820x610")
        ttk.Label(window, text=(
            f"ID: {person['id']}   Имя: {person['name']}   Телефон: {person['phone']}"
            f"   Дата рождения: {person['birth_date']}\n"
            f"Статус: {'Ожидает назначения' if person['approval']=='pending' else 'Доступ назначен'}"
        ), wraplength=780).pack(anchor="w", padx=14, pady=14)
        log = tk.Text(window, wrap="word")
        log.insert("1.0", self._history_text(self.selected_id))
        log.configure(state="disabled")
        log.pack(fill="both", expand=True, padx=14)
        user_id = self.selected_id
        def export():
            path = filedialog.asksaveasfilename(parent=window,
                title="Сохранить журнал", defaultextension=".txt",
                initialfile=f"history-{user_id}.txt",
                filetypes=[("Текст", "*.txt")])
            if path:
                from pathlib import Path
                Path(path).write_text(self._history_text(user_id), encoding="utf-8")
        ttk.Button(window, text="Сохранить журнал в файл", command=export).pack(pady=10)

    def _poll(self):
        pending = self.db.execute(
            "SELECT id FROM users WHERE active=1 AND approval='pending' ORDER BY id"
        ).fetchall()
        self._refresh()
        for person in pending:
            if person["id"] not in self.shown_pending:
                self.shown_pending.add(person["id"])
                self.selected_id = person["id"]
                self._refresh()
                self._details()
                messagebox.showinfo("Новый сотрудник", "Получена новая заявка."
                                    " Проверьте карточку и назначьте уровень доступа.")
        self.root.after(2500, self._poll)

    def _close(self):
        self.db.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    AdminApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
