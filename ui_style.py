"""Shared light desktop appearance and short in-app instructions."""
import tkinter as tk
from tkinter import ttk, messagebox

BG = "#F5F5F7"
WHITE = "#FFFFFF"
INK = "#1D1D1F"
MUTED = "#6E6E73"
BLUE = "#007AFF"

INTRO = ("Deep Vision — два окна для работы с файлами по уровням доступа.\n\n"
         "Сотрудник входит по лицу, видит разрешённые файлы и может предложить новый. "
         "Администратор назначает уровень, рассматривает заявки и видит историю действий.\n\n"
         "Для первого входа зарегистрируйте лицо в окне сотрудника, затем назначьте уровень в окне администратора.")

EMPLOYEE_HELP = ("1. Нажмите «Вход» и посмотрите в камеру. Если лицо неизвестно, выберите «Зарегистрироваться».\n\n"
                 "2. Введите имя и при желании телефон и дату рождения. Камера запишет восемь кадров. "
                 "Администратор назначит вам уровень.\n\n"
                 "3. После входа дважды нажмите на доступный файл. Пока он открыт, администратор видит его название.\n\n"
                 "4. «Предложить новый файл» отправляет копию на рассмотрение администратору. "
                 "Откроется для всех сотрудников нужного уровня после одобрения.\n\n"
                 "5. Нажмите «Выйти», когда закончили работу.")

ADMIN_HELP = ("«Персонал и статусы»: выберите сотрудника, назначьте уровень, посмотрите статус, "
              "отправьте замечание или откройте карточку с журналом.\n\n"
              "«Доступ к файлам»: у каждого файла указан требуемый уровень и доступ выбранного сотрудника.\n\n"
              "«Новые файлы»: назначьте уровень и добавьте документ или папку. "
              "Здесь же рассмотрите файлы, предложенные сотрудниками: выберите заявку и нажмите «Разрешить» или «Отклонить».\n\n"
              "Для регистрации нового сотрудника откройте окно сотрудника; после записи лица здесь появится заявка.")


def apply(root):
    root.configure(bg=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=BG, foreground=INK)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=INK)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED)
    style.configure("Title.TLabel", background=BG, foreground=INK, font=("Segoe UI", 19, "bold"))
    style.configure("Card.TFrame", background=WHITE)
    style.configure("Card.TLabel", background=WHITE, foreground=INK)
    style.configure("TLabelFrame", background=BG, bordercolor="#E5E5EA", relief="solid")
    style.configure("TLabelFrame.Label", background=BG, foreground=INK, font=("Segoe UI", 10, "bold"))
    style.configure("TButton", padding=(14, 8), background=WHITE, foreground=INK, bordercolor="#D2D2D7", relief="flat")
    style.map("TButton", background=[("active", "#E9E9EE"), ("disabled", "#F5F5F7")])
    style.configure("Accent.TButton", background=BLUE, foreground=WHITE, bordercolor=BLUE, font=("Segoe UI", 10, "bold"))
    style.map("Accent.TButton", background=[("active", "#0066D6")], foreground=[("active", WHITE)])
    style.configure("Treeview", rowheight=29, background=WHITE, fieldbackground=WHITE, foreground=INK, borderwidth=0)
    style.map("Treeview", background=[("selected", "#DCEBFF")], foreground=[("selected", INK)])
    style.configure("Treeview.Heading", background="#ECECF0", foreground=INK, font=("Segoe UI", 10, "bold"), padding=7)
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(15, 9), background="#E9E9ED", foreground=MUTED)
    style.map("TNotebook.Tab", background=[("selected", WHITE)], foreground=[("selected", INK)])
    style.configure("TEntry", padding=6)
    style.configure("TCombobox", padding=5)


def help_menu(root, text):
    menu = tk.Menu(root)
    help_section = tk.Menu(menu, tearoff=False)
    help_section.add_command(label="Как пользоваться", command=lambda: messagebox.showinfo("Помощь · Deep Vision", text, parent=root))
    help_section.add_command(label="О программе", command=lambda: messagebox.showinfo("О программе", INTRO, parent=root))
    menu.add_cascade(label="Помощь", menu=help_section)
    root.configure(menu=menu)
