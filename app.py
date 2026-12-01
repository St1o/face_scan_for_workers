"""Deep Vision launcher: two separate desktop applications in one project."""
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import ttk


def main():
    window = tk.Tk()
    window.title("Deep Vision")
    window.geometry("410x250")
    ttk.Label(window, text="Deep Vision", font=("Arial", 19)).pack(pady=(25, 8))
    ttk.Label(window, text="Выберите приложение").pack(pady=5)
    for text, script in (("Сотрудник", "employee_app.py"),
                         ("Администратор", "admin_app.py")):
        ttk.Button(window, text=text, width=26,
            command=lambda name=script: subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve().parent / name)],
                cwd=str(Path(__file__).resolve().parent)
            )).pack(pady=8)
    window.mainloop()


if __name__ == "__main__":
    main()
