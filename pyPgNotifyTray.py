#!/usr/bin/env python3
"""
Postgres Notify Tray – a minimal PyQt5 system‑tray app that listens to
PostgreSQL LISTEN/NOTIFY and shows a corner popup on each event.

Features
- Runs in the system tray
- Optional native notification (tray balloon) + a sleek bottom‑right toast
- Uses QSocketNotifier on the PostgreSQL socket (no busy waiting)
- JSON payloads supported

Quick start
  pip install PyQt5 psycopg2-binary python-dotenv
  export PG_DSN="dbname=yourdb user=youruser password=secret host=127.0.0.1 port=5432"
  export PG_CHANNEL="new_post"
  python postgres_notify_tray.py

SQL to emit NOTIFY from inserts (example):
  CREATE OR REPLACE FUNCTION notify_new_post() RETURNS trigger AS $$
  DECLARE
    payload text;
  BEGIN
    payload := row_to_json(NEW)::text;  -- or customize
    PERFORM pg_notify('new_post', payload);
    RETURN NEW;
  END; $$ LANGUAGE plpgsql;

  DROP TRIGGER IF EXISTS trg_notify_new_post ON posts;
  CREATE TRIGGER trg_notify_new_post
  AFTER INSERT ON posts
  FOR EACH ROW EXECUTE FUNCTION notify_new_post();

Systemd user service (optional):
  # ~/.config/systemd/user/postgres-notify-tray.service
  [Unit]
  Description=Postgres Notify Tray
  After=network-online.target

  [Service]
  Type=simple
  Environment=PG_DSN=dbname=yourdb user=youruser password=secret host=127.0.0.1 port=5432
  Environment=PG_CHANNEL=new_post
  ExecStart=/usr/bin/python3 /path/to/postgres_notify_tray.py
  Restart=on-failure

  [Install]
  WantedBy=default.target

Then enable/start with:
  systemctl --user enable --now postgres-notify-tray.service
"""
import json
import os
import sys
from dataclasses import dataclass

from PyQt5 import QtCore, QtGui, QtWidgets
import psycopg2


@dataclass
class Settings:
    dsn: str
    channel: str = "new_post"
    use_tray_balloon: bool = True
    toast_duration_ms: int = 4500
    app_name: str = "Postgres Notify Tray"


class PostgresListener(QtCore.QObject):
    notification = QtCore.pyqtSignal(str, dict)  # (raw_payload, parsed_json)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.conn = None
        self.sock_notifier = None
        self._connect()

    def _connect(self):
        # Establish connection and LISTEN
        self.conn = psycopg2.connect(self.settings.dsn)
        self.conn.set_session(autocommit=True)
        cur = self.conn.cursor()
        cur.execute(f"LISTEN \"{self.settings.channel}\";")
        cur.close()
        # Watch the file descriptor for readability
        fd = self.conn.fileno()
        self.sock_notifier = QtCore.QSocketNotifier(fd, QtCore.QSocketNotifier.Read, self)
        self.sock_notifier.activated.connect(self._receive)

    @QtCore.pyqtSlot()
    def _receive(self):
        try:
            self.conn.poll()
            # Drain all pending notifications
            while self.conn.notifies:
                note = self.conn.notifies.pop(0)
                raw = note.payload or ""
                parsed = {}
                if raw:
                    try:
                        parsed = json.loads(raw)
                    except Exception:
                        parsed = {"text": raw}
                self.notification.emit(raw, parsed)
        except Exception as e:
            # Attempt a simple reconnect with a backoff timer
            QtCore.qWarning(f"Listener error: {e}. Will retry in 3s")
            self.sock_notifier.setEnabled(False)
            QtCore.QTimer.singleShot(3000, self._reconnect)

    def _reconnect(self):
        try:
            if self.conn:
                try:
                    self.conn.close()
                except Exception:
                    pass
            self._connect()
            self.sock_notifier.setEnabled(True)
        except Exception as e:
            QtCore.qWarning(f"Reconnect failed: {e}. Retrying in 5s")
            QtCore.QTimer.singleShot(5000, self._reconnect)


class Toast(QtWidgets.QWidget):
    def __init__(self, title: str, message: str, duration_ms: int, parent=None):
        super().__init__(parent, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.duration_ms = duration_ms

        # Card-styled container
        container = QtWidgets.QFrame(self)
        container.setObjectName("container")
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        title_lbl = QtWidgets.QLabel(title)
        title_lbl.setObjectName("title")
        title_lbl.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        msg_lbl = QtWidgets.QLabel(message)
        msg_lbl.setWordWrap(True)
        msg_lbl.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)

        layout.addWidget(title_lbl)
        layout.addWidget(msg_lbl)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(container)

        # Simple stylesheet
        self.setStyleSheet(
            """
            #container { background: rgba(30, 30, 30, 220); border-radius: 12px; }
            #title { color: white; font-weight: 600; }
            QLabel { color: #dddddd; }
            """
        )

        # Fade + slide animation
        self.opacity = QtWidgets.QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity)
        self.fade_anim = QtCore.QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade_anim.setDuration(280)
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)

        self.move_anim = QtCore.QPropertyAnimation(self, b"pos", self)
        self.move_anim.setDuration(280)

        # Auto close
        self.close_timer = QtCore.QTimer(self)
        self.close_timer.setSingleShot(True)
        self.close_timer.timeout.connect(self.hide_with_anim)

    def show_at_bottom_right(self):
        screen = QtWidgets.QApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.adjustSize()
        margin = 16
        final_pos = QtCore.QPoint(geo.right() - self.width() - margin, geo.bottom() - self.height() - margin)
        start_pos = QtCore.QPoint(final_pos.x(), final_pos.y() + 20)
        self.move(start_pos)
        self.fade_anim.setDirection(QtCore.QAbstractAnimation.Forward)
        self.move_anim.setStartValue(start_pos)
        self.move_anim.setEndValue(final_pos)
        self.show()
        self.fade_anim.start()
        self.move_anim.start()
        self.close_timer.start(self.duration_ms)

    def hide_with_anim(self):
        # reverse animation then close
        cur_pos = self.pos()
        end_pos = QtCore.QPoint(cur_pos.x(), cur_pos.y() + 20)
        self.fade_anim.setDirection(QtCore.QAbstractAnimation.Backward)
        self.move_anim.setStartValue(cur_pos)
        self.move_anim.setEndValue(end_pos)
        self.move_anim.finished.connect(self.close)
        self.fade_anim.start()
        self.move_anim.start()


class TrayApp(QtWidgets.QSystemTrayIcon):
    def __init__(self, settings: Settings, icon: QtGui.QIcon, parent=None):
        super().__init__(icon, parent)
        self.settings = settings
        self.setToolTip(settings.app_name)
        self.menu = QtWidgets.QMenu()
        self.action_quit = self.menu.addAction("Quit")
        self.action_quit.triggered.connect(QtWidgets.QApplication.quit)
        self.setContextMenu(self.menu)

    def show_notification(self, title: str, message: str):
        if self.settings.use_tray_balloon:
            # Native desktop notification where supported
            self.showMessage(title, message, QtWidgets.QSystemTrayIcon.Information, self.settings.toast_duration_ms)
        # Always show our custom toast as well for consistent placement
        toast = Toast(title, message, self.settings.toast_duration_ms)
        toast.show_at_bottom_right()


def build_icon() -> QtGui.QIcon:
    # Simple in-memory icon (fallback). You can replace with a .png path.
    pix = QtGui.QPixmap(64, 64)
    pix.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setBrush(QtGui.QBrush(QtGui.QColor(46, 125, 50)))
    p.setPen(QtCore.Qt.NoPen)
    p.drawEllipse(0, 0, 64, 64)
    p.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255)))
    p.drawRect(28, 16, 8, 32)  # a tiny "i" icon
    p.end()
    return QtGui.QIcon(pix)


def main():
    # Load settings from env / .env
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass

    dsn = os.getenv("PG_DSN", "dbname=postgres user=postgres password=postgres123 host=127.0.0.1 port=5432")
    channel = os.getenv("PG_CHANNEL", "new_post")

    if not dsn:
        print("Error: set PG_DSN (e.g. 'dbname=postgres user=postgres password=secret host=127.0.0.1 port=5432')")
        sys.exit(1)

    settings = Settings(dsn=dsn, channel=channel)

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(settings.app_name)

    tray = TrayApp(settings, build_icon())
    tray.show()

    listener = PostgresListener(settings)

    def on_notification(raw: str, parsed: dict):
        # Choose a concise title/body from payload
        title = f"PostgreSQL: {settings.channel}"
        body = ""
        if parsed:
            # Try common keys; fallback to compact JSON
            for key in ("title", "name", "id", "text"):
                if key in parsed:
                    body = f"{key}: {parsed[key]}" if key != "text" else str(parsed[key])
                    break
            if not body:
                body = json.dumps(parsed, ensure_ascii=False)
        else:
            body = raw or "New event"
        tray.show_notification(title, body)

    listener.notification.connect(on_notification)

    # Keep a reference to prevent GC
    tray.listener = listener

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
