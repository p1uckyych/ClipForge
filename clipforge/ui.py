from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import keyword_file, load_settings, save_settings
from .media import sapi_voices, synthesize_sapi
from .worker import RenderWorker


class TTSPreviewWorker(QThread):
    failed = Signal(str)

    def __init__(self, rate: int, voice_id: str, volume: float):
        super().__init__()
        self.rate = rate
        self.voice_id = voice_id
        self.volume = volume

    def run(self):
        try:
            import winsound

            with tempfile.TemporaryDirectory(prefix="clipforge-preview-") as directory:
                audio = Path(directory) / "preview.wav"
                synthesize_sapi(
                    "Привет! Это пример голоса ClipForge.",
                    audio,
                    self.rate,
                    self.voice_id,
                    self.volume,
                )
                winsound.PlaySound(str(audio), winsound.SND_FILENAME)
        except (ImportError, RuntimeError, OSError) as error:
            self.failed.emit(str(error))


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки анализа и озвучки")
        self.settings = load_settings()
        self.preview_worker = None
        layout = QFormLayout(self)
        self.weights = {}
        for key, label in [
            ("audio_weight", "Энергия аудио"),
            ("speech_weight", "Плотность речи"),
            ("scene_weight", "Смены сцен"),
            ("keyword_weight", "Ключевые слова"),
            ("silence_weight", "Штраф тишины"),
        ]:
            field = QDoubleSpinBox()
            field.setRange(0, 5)
            field.setSingleStep(0.1)
            field.setValue(float(self.settings.get(key, 1)))
            self.weights[key] = field
            layout.addRow(label, field)
        self.original_volume = QDoubleSpinBox()
        self.original_volume.setRange(0, 2)
        self.original_volume.setSingleStep(0.05)
        self.original_volume.setValue(float(self.settings.get("original_volume", 0.25)))
        layout.addRow("Громкость исходника при TTS", self.original_volume)
        self.tts_rate = QSpinBox()
        self.tts_rate.setRange(80, 350)
        self.tts_rate.setValue(int(self.settings.get("tts_rate", 175)))
        layout.addRow("Скорость Windows SAPI", self.tts_rate)
        self.tts_voice = QComboBox()
        self.voices = sapi_voices()
        for voice_id, voice_name in self.voices:
            self.tts_voice.addItem(voice_name, voice_id)
        selected_voice = self.settings.get("tts_voice", "")
        voice_index = self.tts_voice.findData(selected_voice)
        if voice_index >= 0:
            self.tts_voice.setCurrentIndex(voice_index)
        layout.addRow("Голос", self.tts_voice)
        self.tts_volume = QDoubleSpinBox()
        self.tts_volume.setRange(0, 1)
        self.tts_volume.setSingleStep(0.05)
        self.tts_volume.setValue(float(self.settings.get("tts_volume", 1.0)))
        layout.addRow("Громкость TTS", self.tts_volume)
        self.preview_button = QPushButton("Прослушать пример")
        self.preview_button.clicked.connect(self.preview_voice)
        layout.addRow(self.preview_button)
        self.keywords = QPlainTextEdit()
        path = keyword_file()
        self.keywords.setPlainText(path.read_text(encoding="utf-8"))
        layout.addRow("Ключевые слова (по одному в строке)", self.keywords)
        buttons = QHBoxLayout()
        save = QPushButton("Сохранить")
        cancel = QPushButton("Отмена")
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addRow(buttons)

    def preview_voice(self):
        if self.preview_worker and self.preview_worker.isRunning():
            return
        self.preview_button.setEnabled(False)
        self.preview_worker = TTSPreviewWorker(
            self.tts_rate.value(),
            str(self.tts_voice.currentData() or ""),
            self.tts_volume.value(),
        )
        self.preview_worker.finished.connect(lambda: self.preview_button.setEnabled(True))
        self.preview_worker.failed.connect(self.preview_failed)
        self.preview_worker.start()

    def preview_failed(self, message: str):
        self.preview_button.setEnabled(True)
        QMessageBox.warning(self, "Не удалось воспроизвести пример", message)

    def save(self):
        self.settings.update({key: field.value() for key, field in self.weights.items()})
        self.settings["original_volume"] = self.original_volume.value()
        self.settings["tts_rate"] = self.tts_rate.value()
        self.settings["tts_voice"] = str(self.tts_voice.currentData() or "")
        self.settings["tts_volume"] = self.tts_volume.value()
        keywords = [line.strip() for line in self.keywords.toPlainText().splitlines() if line.strip()]
        self.settings["keywords"] = keywords
        save_settings(self.settings)
        keyword_file().write_text("\n".join(keywords) + ("\n" if keywords else ""), encoding="utf-8")

    def accept(self):
        self.save()
        if self.preview_worker and self.preview_worker.isRunning():
            self.preview_worker.wait()
        super().accept()

    def reject(self):
        if self.preview_worker and self.preview_worker.isRunning():
            self.preview_worker.wait()
        super().reject()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ClipForge — нарезка коротких видео")
        self.resize(900, 790)
        self.worker = None
        self.settings = load_settings()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setSpacing(12)
        heading = QLabel("CLIPFORGE")
        heading.setObjectName("heading")
        root.addWidget(heading)
        root.addWidget(QLabel("Вставьте ссылку или выберите локальное видео. Анализ и монтаж выполняются локально."))

        self.source = QLineEdit()
        self.source.setPlaceholderText("https://… или путь к видеофайлу")
        source_row = QHBoxLayout()
        source_row.addWidget(self.source)
        source_button = QPushButton("Открыть файл")
        source_button.clicked.connect(self.select_source)
        source_row.addWidget(source_button)
        root.addLayout(source_row)

        self.subtitle_path = QLineEdit()
        self.subtitle_path.setPlaceholderText("Необязательно: собственный файл .srt / .vtt / .ass")
        subtitle_row = QHBoxLayout()
        subtitle_row.addWidget(self.subtitle_path)
        subtitle_button = QPushButton("Субтитры…")
        subtitle_button.clicked.connect(self.select_subtitle)
        subtitle_row.addWidget(subtitle_button)
        root.addLayout(subtitle_row)

        self.banner_path = QLineEdit()
        self.banner_path.setPlaceholderText("Необязательно: изображение баннера")
        banner_row = QHBoxLayout()
        banner_row.addWidget(self.banner_path)
        banner_button = QPushButton("Баннер…")
        banner_button.clicked.connect(self.select_banner)
        banner_row.addWidget(banner_button)
        root.addLayout(banner_row)

        mode_row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Авто (по оценке)", "Равные части", "Вручную"])
        self.clip_length = QSpinBox()
        self.clip_length.setRange(20, 60)
        self.clip_length.setValue(30)
        self.clip_count = QSpinBox()
        self.clip_count.setRange(1, 100)
        self.clip_count.setValue(5)
        mode_row.addWidget(QLabel("Режим"))
        mode_row.addWidget(self.mode, 2)
        mode_row.addWidget(QLabel("Длина, сек"))
        mode_row.addWidget(self.clip_length)
        mode_row.addWidget(QLabel("Клипов"))
        mode_row.addWidget(self.clip_count)
        root.addLayout(mode_row)

        self.manual_ranges = QPlainTextEdit()
        self.manual_ranges.setPlaceholderText("Для режима «Вручную»: 00:01:20-00:02:05 (по одному диапазону в строке)")
        self.manual_ranges.setMaximumHeight(75)
        root.addWidget(self.manual_ranges)

        self.align = QCheckBox("Подгонять границы к паузам или границам фраз")
        self.align.setChecked(True)
        root.addWidget(self.align)

        tts_row = QHBoxLayout()
        self.tts = QCheckBox("Добавить озвучку (Windows SAPI, офлайн)")
        self.tts_source = QComboBox()
        self.tts_source.addItems(["Субтитры клипа", "Мой сценарий", "Заголовок клипа"])
        tts_row.addWidget(self.tts)
        tts_row.addWidget(QLabel("Текст:"))
        tts_row.addWidget(self.tts_source, 1)
        root.addLayout(tts_row)
        self.script = QTextEdit()
        self.script.setPlaceholderText("Введите сценарий (используется в режиме «Мой сценарий»)")
        self.script.setMaximumHeight(80)
        root.addWidget(self.script)

        output_row = QHBoxLayout()
        self.output_dir = QLineEdit(str(Path.home() / "Videos" / "ClipForge"))
        output_button = QPushButton("Папка экспорта…")
        output_button.clicked.connect(self.select_output)
        output_row.addWidget(self.output_dir)
        output_row.addWidget(output_button)
        root.addLayout(output_row)

        action_row = QHBoxLayout()
        self.settings_button = QPushButton("Настройки")
        self.settings_button.clicked.connect(self.open_settings)
        self.start_button = QPushButton("Создать клипы")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_render)
        action_row.addWidget(self.settings_button)
        action_row.addStretch()
        action_row.addWidget(self.start_button)
        root.addLayout(action_row)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Здесь появится ход обработки…")
        root.addWidget(self.log, 1)

        self.mode.currentTextChanged.connect(self.update_mode)
        self.update_mode(self.mode.currentText())
        self.setStyleSheet("""
            QWidget { background: #17191f; color: #e8eaf0; font-size: 13px; }
            QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background: #232630; border: 1px solid #393d49; border-radius: 6px; padding: 8px;
            }
            QPushButton { background: #303440; border: 1px solid #454a58; border-radius: 6px; padding: 9px 14px; }
            QPushButton:hover { background: #3a4050; }
            QPushButton#primary { background: #7858e8; border: 0; font-weight: bold; padding: 11px 20px; }
            QPushButton#primary:hover { background: #8a6cf1; }
            QLabel#heading { color: #a992ff; font-size: 22px; font-weight: bold; letter-spacing: 2px; }
            QProgressBar { background: #232630; border: 0; border-radius: 5px; height: 12px; text-align: center; }
            QProgressBar::chunk { background: #7858e8; border-radius: 5px; }
            QCheckBox { spacing: 8px; }
        """)

    def update_mode(self, mode: str):
        self.manual_ranges.setEnabled(mode == "Вручную")
        self.clip_count.setEnabled(mode != "Вручную")

    def select_source(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите видео", "", "Видео (*.mp4 *.mkv *.mov *.avi *.webm);;Все файлы (*)")
        if path:
            self.source.setText(path)

    def select_subtitle(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите субтитры", "", "Субтитры (*.srt *.vtt *.ass *.ssa)")
        if path:
            self.subtitle_path.setText(path)

    def select_banner(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите баннер", "", "Изображения (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.banner_path.setText(path)

    def select_output(self):
        path = QFileDialog.getExistingDirectory(self, "Папка экспорта", self.output_dir.text())
        if path:
            self.output_dir.setText(path)

    def open_settings(self):
        dialog = SettingsDialog(self)
        dialog.exec()
        self.settings = load_settings()

    def start_render(self):
        source = self.source.text().strip()
        if not source:
            QMessageBox.warning(self, "Не указан источник", "Вставьте ссылку или выберите видеофайл.")
            return
        if self.tts.isChecked() and self.tts_source.currentText() == "Мой сценарий" and not self.script.toPlainText().strip():
            QMessageBox.warning(self, "Нет текста", "Введите текст сценария для озвучки.")
            return
        options = {
            "source": source,
            "subtitle": self.subtitle_path.text().strip(),
            "banner": self.banner_path.text().strip(),
            "output_dir": self.output_dir.text().strip(),
            "mode": self.mode.currentText(),
            "clip_length": self.clip_length.value(),
            "clip_count": self.clip_count.value(),
            "manual_ranges": self.manual_ranges.toPlainText(),
            "align": self.align.isChecked(),
            "tts_enabled": self.tts.isChecked(),
            "tts_source": self.tts_source.currentText(),
            "script": self.script.toPlainText().strip(),
            "settings": self.settings,
        }
        self.start_button.setEnabled(False)
        self.progress.setValue(0)
        self.log.clear()
        self.worker = RenderWorker(options)
        self.worker.log_message.connect(self.log.appendPlainText)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.completed.connect(self.render_completed)
        self.worker.failed.connect(self.render_failed)
        self.worker.start()

    def render_completed(self, folder: str):
        self.start_button.setEnabled(True)
        self.progress.setValue(100)
        self.log.appendPlainText(f"Готово. Файлы сохранены в: {folder}")
        QMessageBox.information(self, "Готово", f"Клипы экспортированы:\n{folder}")

    def render_failed(self, message: str):
        self.start_button.setEnabled(True)
        self.log.appendPlainText(f"ОШИБКА: {message}")
        QMessageBox.critical(self, "Ошибка обработки", message)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("ClipForge")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
