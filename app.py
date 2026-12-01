"""Deep Vision launcher: two separate desktop applications in one project."""
from pathlib import Path
import subprocess
import sys
import traceback
import tkinter as tk
from tkinter import messagebox, ttk
import ui_style
from runtime_data import data_dir


def launch(script):
    if getattr(sys, "frozen", False):
        args = [sys.executable, "--employee" if script == "employee_app.py" else "--admin"]
        workdir = None
    else:
        args = [sys.executable, str(Path(__file__).resolve().parent / script)]
        workdir = str(Path(__file__).resolve().parent)
    subprocess.Popen(args, cwd=workdir)


def self_test():
    import platform_data as data
    import demo_files
    import admin_app
    import employee_app
    db = data.connect()
    demo_files.ensure_files()
    assert len(data.catalog(db)) >= 12
    db.close()
    root = tk.Tk()
    root.withdraw()
    ui_style.apply(root)
    admin = admin_app.AdminApp(root)
    root.update_idletasks()
    admin._close()
    root = tk.Tk()
    root.withdraw()
    employee = employee_app.EmployeeApp(root)
    root.update_idletasks()
    employee.close()


def main():
    if "--self-test" in sys.argv:
        self_test()
        return
    if "--employee" in sys.argv:
        from employee_app import main as employee_main
        employee_main()
        return
    if "--admin" in sys.argv:
        from admin_app import main as admin_main
        admin_main()
        return
    window = tk.Tk()
    window.title("Deep Vision")
    window.geometry("480x360")
    window.minsize(450, 340)
    ui_style.apply(window)
    panel = ttk.Frame(window, padding=26)
    panel.pack(fill="both", expand=True)
    ttk.Label(panel, text="●  DEEP VISION", foreground=ui_style.BLUE,
              font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 25))
    ttk.Label(panel, text="Добро пожаловать", style="Title.TLabel").pack(anchor="w")
    ttk.Label(panel, text="Выберите рабочее окно", style="Muted.TLabel").pack(anchor="w", pady=(5, 20))
    for text, script in (("Сотрудник", "employee_app.py"),
                         ("Администратор", "admin_app.py")):
        ttk.Button(panel, text=text, style="Accent.TButton", width=32,
                   command=lambda name=script: launch(name)).pack(anchor="w", pady=5)
    ttk.Button(panel, text="ⓘ  Что это за программа?",
               command=lambda: messagebox.showinfo(
                   "О программе", ui_style.INTRO, parent=window)).pack(anchor="w", pady=(16, 0))
    window.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if getattr(sys, "frozen", False):
            (data_dir() / "startup-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
