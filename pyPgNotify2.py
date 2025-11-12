#!/usr/bin/env python3
"""
Postgres Notify Tray – a minimal PyQt5 system‑tray app that listens to
PostgreSQL LISTEN/NOTIFY and shows a corner popup on each event.

Updated: Toast now persists until clicked to close.
"""
import json
import os
import sys
from dataclasses import dataclass

from PyQt5 import QtCore, QtGui, QtWidgets
import psycopg2

@dataclass
class DbSettings:
    id: str
    dsn: str
    channel: str = "new_post"

class DbSettingsDialog(QtWidgets.QDialog):
    def __init__(self, settings: DbSettings = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Database Settings")
        self.setMinimumWidth(400)

        self.settings = settings if settings else DbSettings(id="", dsn="", channel="new_post")

        layout = QtWidgets.QVBoxLayout(self)

        form_layout = QtWidgets.QFormLayout()

        self.id_input = QtWidgets.QLineEdit(self.settings.id)
        self.id_input.setPlaceholderText("Unique ID for this connection")
        form_layout.addRow("ID:", self.id_input)

        self.dsn_input = QtWidgets.QLineEdit(self.settings.dsn)
        self.dsn_input.setPlaceholderText("e.g., dbname=mydb user=myuser password=mypass host=localhost port=5432")
        form_layout.addRow("DSN:", self.dsn_input)

        self.channel_input = QtWidgets.QLineEdit(self.settings.channel)
        self.channel_input.setPlaceholderText("e.g., new_post")
        form_layout.addRow("Channel:", self.channel_input)

        layout.addLayout(form_layout)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_settings(self) -> DbSettings:
        return DbSettings(
            id=self.id_input.text().strip(),
            dsn=self.dsn_input.text().strip(),
            channel=self.channel_input.text().strip()
        )


class PostgresListener(QtCore.QObject):
    notification = QtCore.pyqtSignal(str, dict, str)

    def __init__(self, db_settings: DbSettings, parent=None):
        super().__init__(parent)
        self.db_settings = db_settings
        self.conn = None
        self.sock_notifier = None
        self._connect()

    def _connect(self):
        self.conn = psycopg2.connect(self.db_settings.dsn)
        self.conn.set_session(autocommit=True)
        cur = self.conn.cursor()
        cur.execute(f"LISTEN \"{self.db_settings.channel}\"")
        cur.close()
        fd = self.conn.fileno()
        self.sock_notifier = QtCore.QSocketNotifier(fd, QtCore.QSocketNotifier.Read, self)
        self.sock_notifier.activated.connect(self._receive)

    @QtCore.pyqtSlot()
    def _receive(self):
        try:
            self.conn.poll()
            while self.conn.notifies:
                note = self.conn.notifies.pop(0)
                raw = note.payload or ""
                parsed = {}
                if raw:
                    try:
                        parsed = json.loads(raw)
                    except Exception:
                        parsed = {"text": raw}
                self.notification.emit(raw, parsed, self.db_settings.id)
        except Exception as e:
            QtCore.qWarning(f"Listener error for {self.db_settings.id}: {e}. Will retry in 3s")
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
            QtCore.qInfo(f"Reconnected listener for {self.db_settings.id}")
        except Exception as e:
            QtCore.qWarning(f"Reconnect failed for {self.db_settings.id}: {e}. Retrying in 5s")
            QtCore.QTimer.singleShot(5000, self._reconnect)

class Toast(QtWidgets.QWidget):
    def __init__(self, title: str, message: str, parent=None):
        super().__init__(parent, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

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

        self.setStyleSheet(
            """
            #container { background: rgba(30, 30, 30, 220); border-radius: 12px; }
            #title { color: white; font-weight: 600; }
            QLabel { color: #dddddd; }
            """
        )

        # Close on click
        self.mousePressEvent = self.close_on_click

        self.opacity = QtWidgets.QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity)
        self.fade_anim = QtCore.QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade_anim.setDuration(280)
        self.fade_anim.setStartValue(0.0)
        self.fade_anim.setEndValue(1.0)

        self.move_anim = QtCore.QPropertyAnimation(self, b"pos", self)
        self.move_anim.setDuration(280)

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

    def close_on_click(self, event):
        self.fade_anim.setDirection(QtCore.QAbstractAnimation.Backward)
        end_pos = QtCore.QPoint(self.pos().x(), self.pos().y() + 20)
        self.move_anim.setStartValue(self.pos())
        self.move_anim.setEndValue(end_pos)
        self.move_anim.finished.connect(self.close)
        self.fade_anim.start()
        self.move_anim.start()

class TrayApp(QtWidgets.QSystemTrayIcon):
    def __init__(self, icon: QtGui.QIcon, parent=None):
        super().__init__(icon, parent)
        self.app_name = "Postgres Notify Tray"
        self.setToolTip(self.app_name)
        self.menu = QtWidgets.QMenu()
        self.db_settings_list: list[DbSettings] = []
        self.listeners: dict[str, PostgresListener] = {}

        self.action_add_db = self.menu.addAction("Add Database")
        self.action_add_db.triggered.connect(self._add_database)

        self.action_configure_dbs = self.menu.addAction("Configure Databases")
        self.action_configure_dbs.triggered.connect(self._configure_databases)

        self.menu.addSeparator()

        self.action_quit = self.menu.addAction("Quit")
        self.action_quit.triggered.connect(QtWidgets.QApplication.quit)
        self.setContextMenu(self.menu)

    def _add_database(self):
        dialog = DbSettingsDialog(parent=self.parent())
        if dialog.exec_() == QtWidgets.QDialog.Accepted:
            settings = dialog.get_settings()
            if settings.id and settings.dsn:
                if any(s.id == settings.id for s in self.db_settings_list):
                    QtWidgets.QMessageBox.warning(self.parent(), "Duplicate ID", f"A database with ID '{settings.id}' already exists. Please use a unique ID.")
                    return
                self.db_settings_list.append(settings)
                self._save_settings()
                self._start_listener(settings)
                self._update_db_menu()
            else:
                QtWidgets.QMessageBox.warning(self.parent(), "Invalid Settings", "ID and DSN cannot be empty.")

    def _configure_databases(self):
        current_settings_ids = [s.id for s in self.db_settings_list]
        if not current_settings_ids:
            QtWidgets.QMessageBox.information(self.parent(), "No Databases", "No databases configured yet. Add one first.")
            return

        # Create a dialog to list, edit, and remove databases
        config_dialog = QtWidgets.QDialog(self.parent())
        config_dialog.setWindowTitle("Configure Databases")
        config_layout = QtWidgets.QVBoxLayout(config_dialog)

        db_list_widget = QtWidgets.QListWidget()
        for db_id in current_settings_ids:
            db_list_widget.addItem(db_id)
        config_layout.addWidget(db_list_widget)

        buttons_layout = QtWidgets.QHBoxLayout()
        edit_button = QtWidgets.QPushButton("Edit")
        remove_button = QtWidgets.QPushButton("Remove")
        buttons_layout.addWidget(edit_button)
        buttons_layout.addWidget(remove_button)
        config_layout.addLayout(buttons_layout)

        dialog_buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        dialog_buttons.accepted.connect(config_dialog.accept) # Connect Close to accept
        config_layout.addWidget(dialog_buttons)

        def edit_selected_db():
            selected_item = db_list_widget.currentItem()
            if selected_item:
                selected_id = selected_item.text()
                original_settings = next((s for s in self.db_settings_list if s.id == selected_id), None)
                if original_settings:
                    dialog = DbSettingsDialog(settings=original_settings, parent=config_dialog)
                    if dialog.exec_() == QtWidgets.QDialog.Accepted:
                        new_settings = dialog.get_settings()
                        if new_settings.id and new_settings.dsn:
                            # Check for ID change and uniqueness
                            if new_settings.id != original_settings.id and any(s.id == new_settings.id for s in self.db_settings_list if s.id != original_settings.id):
                                QtWidgets.QMessageBox.warning(config_dialog, "Duplicate ID", f"A database with ID '{new_settings.id}' already exists. Please use a unique ID.")
                                return

                            # Remove old and add new
                            self.db_settings_list = [s for s in self.db_settings_list if s.id != original_settings.id]
                            self.db_settings_list.append(new_settings)
                            self._save_settings()
                            self._stop_listener(original_settings.id)
                            self._start_listener(new_settings)
                            self._update_db_menu()
                            db_list_widget.clear()
                            for s in self.db_settings_list:
                                db_list_widget.addItem(s.id)
                        else:
                            QtWidgets.QMessageBox.warning(config_dialog, "Invalid Settings", "ID and DSN cannot be empty.")

        def remove_selected_db():
            selected_item = db_list_widget.currentItem()
            if selected_item:
                selected_id = selected_item.text()
                reply = QtWidgets.QMessageBox.question(config_dialog, "Remove Database", f"Are you sure you want to remove '{selected_id}'?",
                                                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
                if reply == QtWidgets.QMessageBox.Yes:
                    self._stop_listener(selected_id)
                    self.db_settings_list = [s for s in self.db_settings_list if s.id != selected_id]
                    self._save_settings()
                    self._update_db_menu()
                    db_list_widget.takeItem(db_list_widget.row(selected_item))

        edit_button.clicked.connect(edit_selected_db)
        remove_button.clicked.connect(remove_selected_db)

        config_dialog.exec_()


    def _start_listener(self, settings: DbSettings):
        if settings.id in self.listeners:
            self._stop_listener(settings.id)
        listener = PostgresListener(settings)
        listener.notification.connect(self._on_notification)
        self.listeners[settings.id] = listener
        QtCore.qInfo(f"Started listener for {settings.id}")

    def _stop_listener(self, db_id: str):
        if db_id in self.listeners:
            listener = self.listeners.pop(db_id)
            listener.conn.close() # Close connection explicitly
            listener.deleteLater() # Schedule for deletion
            QtCore.qInfo(f"Stopped listener for {db_id}")

    def _on_notification(self, raw: str, parsed: dict, db_id: str):
        settings = next((s for s in self.db_settings_list if s.id == db_id), None)
        if not settings:
            QtCore.qWarning(f"Received notification for unknown DB ID: {db_id}")
            return

        title = f"PostgreSQL ({settings.id}): {settings.channel}"
        body = ""
        if parsed:
            for key in ("title", "name", "id", "text"):
                if key in parsed:
                    body = f"{key}: {parsed[key]}" if key != "text" else str(parsed[key])
                    break
            if not body:
                body = json.dumps(parsed, ensure_ascii=False)
        else:
            body = raw or "New event"
        self.show_notification(title, body)

    def show_notification(self, title: str, message: str):
        # For now, always use toast. Tray balloon can be an option later.
        toast = Toast(title, message)
        toast.show_at_bottom_right()

    def _load_settings(self):
        pg_dbs_json = os.getenv("PG_DBS")
        if pg_dbs_json:
            try:
                db_configs = json.loads(pg_dbs_json)
                self.db_settings_list = [DbSettings(**cfg) for cfg in db_configs]
            except json.JSONDecodeError as e:
                QtCore.qWarning(f"Error decoding PG_DBS from .env: {e}")
        else:
            # If no PG_DBS, try to load from old PG_DSN/PG_CHANNEL
            dsn = os.getenv("PG_DSN")
            channel = os.getenv("PG_CHANNEL", "new_post")
            if dsn:
                default_id = "default"
                # Ensure unique ID if 'default' already exists in PG_DBS
                if any(s.id == default_id for s in self.db_settings_list):
                    i = 1
                    while any(s.id == f"default_{i}" for s in self.db_settings_list):
                        i += 1
                    default_id = f"default_{i}"

                self.db_settings_list.append(DbSettings(id=default_id, dsn=dsn, channel=channel))
                self._save_settings() # Save to new format

    def _save_settings(self):
        db_configs = [s.__dict__ for s in self.db_settings_list]
        pg_dbs_json = json.dumps(db_configs, ensure_ascii=False)
        # Use python-dotenv's set_key function to write to .env
        try:
            from dotenv import set_key
            set_key('.env', 'PG_DBS', pg_dbs_json)
            QtCore.qInfo("Database settings saved to .env")
        except Exception as e:
            QtCore.qWarning(f"Failed to save settings to .env: {e}")

    def _update_db_menu(self):
        # Clear existing DB actions and re-add
        # Keep the first two actions (Add/Configure) and the last (Quit)
        actions_to_remove = self.menu.actions()[2:-1]
        for action in actions_to_remove:
            self.menu.removeAction(action)

        if self.db_settings_list:
            self.menu.insertSeparator(self.action_quit)
            for settings in self.db_settings_list:
                action_text = f"Stop {settings.id}" if settings.id in self.listeners else f"Start {settings.id}"
                action = self.menu.addAction(action_text)
                action.triggered.connect(lambda checked, s_id=settings.id: self._toggle_listener(s_id))
            self.menu.insertSeparator(self.action_quit) # Separator before Quit

    def _toggle_listener(self, db_id: str):
        if db_id in self.listeners:
            self._stop_listener(db_id)
        else:
            settings = next((s for s in self.db_settings_list if s.id == db_id), None)
            if settings:
                self._start_listener(settings)
        self._update_db_menu() # Update menu to reflect state change

def build_icon() -> QtGui.QIcon:
    pix = QtGui.QPixmap(64, 64)
    pix.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setBrush(QtGui.QBrush(QtGui.QColor(46, 125, 50)))
    p.setPen(QtCore.Qt.NoPen)
    p.drawEllipse(0, 0, 64, 64)
    p.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255)))
    p.drawRect(28, 16, 8, 32)
    p.end()
    return QtGui.QIcon(pix)

def main():
    try:
        from dotenv import load_dotenv, set_key
        load_dotenv()
    except Exception:
        pass

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Postgres Notify Tray")

    tray = TrayApp(build_icon())
    tray._load_settings()

    # Start all listeners from loaded settings
    for settings in tray.db_settings_list:
        tray._start_listener(settings)

    tray._update_db_menu()
    tray.show()

    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
