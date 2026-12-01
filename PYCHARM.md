# Запуск в PyCharm 2021.2.2 с Python 3.10 (Windows)

## Забрать проект с GitHub

Откройте терминал Windows в каталоге, где хотите хранить проект:

~~~powershell
git clone https://github.com/St1o/face_scan_for_workers.git
~~~

В PyCharm выберите **File → Open** и укажите папку `face_scan_for_workers`. Если проект уже скачан, откройте его существующую папку и выполните `git pull` во вкладке **Terminal** PyCharm.

## Настроить Python 3.10

Во вкладке **Terminal** PyCharm выполните:

~~~powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

Откройте **File → Settings → Project: face_scan_for_workers → Python Interpreter → Add Interpreter → Existing environment**. Выберите `<папка проекта>\.\.venv\Scripts\python.exe`. Проверьте, что справа указано Python 3.10.

Если команды `py -3.10` нет, укажите полный путь к установленному `python.exe` версии 3.10. Для камеры RealSense вместо последней команды используйте `-r requirements-3d.txt`. Для обычной веб-камеры устанавливать RealSense не нужно.

## Проверить запуск с обычной веб-камерой

В том же терминале:

~~~powershell
.\.venv\Scripts\python.exe deep_vision.py init
.\.venv\Scripts\python.exe deep_vision.py add-user "Алексей" --role admin
.\.venv\Scripts\python.exe deep_vision.py list-users
.\.venv\Scripts\python.exe deep_vision.py enroll 1 --demo-2d
.\.venv\Scripts\python.exe deep_vision.py run --zone workplace --demo-2d
~~~

Номер в команде `enroll` возьмите из ответа `add-user`, если он отличается от 1. При регистрации лица нажмите пробел восемь раз, меняя положение головы. После запуска клиента появится отдельное окно камеры; **Q** закрывает его.

Чтобы запускать клиент кнопкой **Run**, откройте **Run → Edit Configurations**, создайте конфигурацию **Python**, укажите:

- **Script path:** `deep_vision.py` в папке проекта;
- **Parameters:** `run --zone workplace --demo-2d`;
- **Python interpreter:** созданный `.\.venv\Scripts\python.exe`;
- **Working directory:** папка проекта.

Для тестов в терминале:

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

## Обновление проекта

Перед работой скачайте последние изменения: `git pull` в терминале PyCharm. Если менялся `requirements.txt`, повторите установку зависимостей. База `deep_vision.sqlite3` и ваши сканы остаются на вашем компьютере: они исключены из Git.

**Ограничение:** `--demo-2d` работает без глубины и подходит только для проверки интерфейса и логики. Для 3D-сканирования нужен подключённый совместимый датчик RealSense. Он создаёт облако точек одного кадра, а не завершённую 3D-модель.
