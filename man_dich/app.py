"""Cửa sổ điều khiển, biểu tượng thanh menu và phần nối các bộ phận với nhau."""
import sys
import threading
from collections import deque

from PySide6.QtCore import QObject, QRect, QUrl, Signal
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget)

from . import capture, config, download
from .capture import Rect
from .history import LIMIT, HistoryPanel, Sentence
from .languages import TARGETS
from .macos import activate_app, use_accessory_mode
from .ocr import LIVE_SIDE, SCREEN_SIDE, OcrEngine
from .options import OptionsPanel, place_panel
from .overlay import InPlaceOverlay, RegionFrame, RegionSelector, SpeechOverlay, SubtitleOverlay, WordCard
from .session import LiveSession, RegionJob
from .speech.asr import LANGUAGES
from .speech.models import SPEECH_MODELS
from .speech.quan import QuanModel
from .speech.whisper import WhisperModel
from .speech.huggingface import HuggingFaceASR
from .speech.sherpa import SherpaASR
from .speech.tinyasr import TinyASRONNX, DEFAULT_REPO as TINYASR_DEFAULT_REPO
from .speech.session import SpeechSession
from .textutil import normalize
from .translators import ENGINES, TranslateError, make_translator, parse_names

if sys.platform == "win32":
    from .windows.audio import SystemAudio
    from .windows.capture import ScreenCapturer
    from .windows.hotkeys import PREFIX, HotKeys
else:
    from .capture import ScreenCapturer
    from .hotkeys import PREFIX, HotKeys
    from .speech.audio import SystemAudio

LIVE, REGION = "live", "region"
HINTS = {
    LIVE: "Kéo chuột bao quanh dải phụ đề · Esc để huỷ",
    REGION: "Kéo chuột bao quanh vùng cần dịch · Esc để huỷ",
}


def tray_icon() -> QIcon:
    if not config.MAC:
        return QIcon(str(config.APP_ICON))  # thanh tác vụ có thể sáng hoặc tối: dùng logo có nền
    icon = QIcon(str(config.PROJECT_DIR / "man_dich" / "logo.svg"))
    icon.setIsMask(True)  # macOS chỉ lấy hình, tự đổi màu theo thanh menu sáng hoặc tối
    return icon


class ControlWindow(QWidget):
    start = Signal(str)
    stop = Signal()
    pause = Signal()
    again = Signal()
    speech = Signal()
    options = Signal()
    history = Signal()
    download = Signal()
    export = Signal()
    changed = Signal()

    def __init__(self, settings: config.Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle("Elumi")
        self.setFixedWidth(430)

        self.live_button = QPushButton("Dịch phụ đề trực tiếp")
        self.region_button = QPushButton("Dịch một vùng màn hình")
        self.again_button = QPushButton("Dịch tiếp vùng phụ đề cũ")
        self.pause_button = QPushButton()
        self.speech_button = QPushButton("Dịch giọng nói trong video")
        self.stop_button = QPushButton("Dừng dịch")
        for b in (self.live_button, self.again_button, self.speech_button, self.region_button, self.pause_button,
                  self.stop_button):
            b.setMinimumHeight(40)
        self.live_button.setDefault(True)
        self.live_button.clicked.connect(lambda: self.start.emit(LIVE))
        self.region_button.clicked.connect(lambda: self.start.emit(REGION))
        self.again_button.clicked.connect(self.again)
        self.speech_button.clicked.connect(self.speech)
        self.pause_button.clicked.connect(self.pause)
        self.stop_button.clicked.connect(self.stop)

        self.permission_label = QLabel()
        self.permission_label.setWordWrap(True)
        self.permission_button = QPushButton("Mở Cài đặt hệ thống")
        self.permission_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(capture.PERMISSION_URL)))

        self.target = QComboBox()
        for lang in TARGETS.values():
            self.target.addItem(lang.name, lang.code)
        self.target.setCurrentIndex(self.target.findData(settings.target))
        self.engine = QComboBox()
        for engine in ENGINES.values():
            self.engine.addItem(engine.label, engine.id)
        self.engine.setCurrentIndex(self.engine.findData(settings.engine))
        self.speech_model = QComboBox()
        for name, (label, _) in SPEECH_MODELS.items():
            self.speech_model.addItem(label, name)
        self.speech_model.setCurrentIndex(self.speech_model.findData(settings.speech_model))
        self.speech_language = QComboBox()
        self.speech_language.addItem("Tự nhận ra", "")
        for name, (label, _) in LANGUAGES.items():
            self.speech_language.addItem(label, name)
        self.speech_language.setCurrentIndex(max(0, self.speech_language.findData(settings.speech_language)))
        self.speech_show = QComboBox()
        for show, label in (("both", "Lời gốc và bản dịch"), ("translation", "Chỉ bản dịch"),
                            ("source", "Chỉ lời gốc")):
            self.speech_show.addItem(label, show)
        self.speech_show.setCurrentIndex(self.speech_show.findData(settings.speech_show))
        self.model = QLineEdit(settings.claude_model)
        self.local_model = QLineEdit(settings.local_model)
        self.local_model.setPlaceholderText("Mặc định, hoặc đường dẫn tới file .gguf")
        self.speech_whisper_file = QLineEdit(settings.speech_whisper_file)
        self.speech_whisper_file.setPlaceholderText("Đường dẫn model whisper.cpp (.bin)")
        self.speech_hf_repo = QLineEdit(settings.speech_hf_repo)
        self.speech_sherpa_repo = QLineEdit(settings.speech_sherpa_repo)
        self.speech_tinyasr_repo = QLineEdit(settings.speech_tinyasr_repo)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Dán khoá rồi bấm Lưu")
        self.key_button = QPushButton("Lưu")
        self.key_button.clicked.connect(self._save_key)
        key_row = QWidget()
        row = QHBoxLayout(key_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.key, 1)
        row.addWidget(self.key_button)

        self.hf_token = QLineEdit()
        self.hf_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.hf_token.setPlaceholderText("Chấp nhận quyền trước, rồi dán read token")
        self.hf_token_button = QPushButton("Lưu")
        self.hf_token_button.clicked.connect(self._save_hf_token)
        self.hf_access_button = QPushButton("Mở trang xin quyền")
        self.hf_access_button.setToolTip(
            "Đăng nhập và chấp nhận điều kiện ở cả hai trang. Sau đó tạo Hugging Face read token, dán vào ô trên.")
        self.hf_access_button.clicked.connect(self._open_hf_access)
        hf_row = QWidget()
        hf_layout = QHBoxLayout(hf_row)
        hf_layout.setContentsMargins(0, 0, 0, 0)
        hf_layout.addWidget(self.hf_token, 1)
        hf_layout.addWidget(self.hf_token_button)
        hf_access_row = QWidget()
        hf_access_layout = QHBoxLayout(hf_access_row)
        hf_access_layout.setContentsMargins(0, 0, 0, 0)
        hf_access_layout.addWidget(self.hf_access_button)

        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.form.addRow("Dịch sang", self.target)
        self.form.addRow("Dịch bằng", self.engine)
        self.form.addRow("Model Claude", self.model)
        self.form.addRow("Model GGUF dịch", self.local_model)
        self.form.addRow("Khoá API", key_row)
        self.key_row = key_row
        self.names_button = QPushButton("Sửa bảng tên…")
        self.names_button.clicked.connect(self._edit_names)
        self.form.addRow("Tên riêng", self.names_button)
        self.form.addRow("Nghe bằng", self.speech_model)
        self.form.addRow("Model Whisper", self.speech_whisper_file)
        self.form.addRow("Token Hugging Face", hf_row)
        self.form.addRow("Quyền model", hf_access_row)
        self.hf_token_row = hf_row
        self.hf_access_row = hf_access_row
        self.form.addRow("Repo HF ASR", self.speech_hf_repo)
        self.form.addRow("Repo Sherpa-ONNX", self.speech_sherpa_repo)
        self.form.addRow("Repo Sherpa-ONNX offline", self.speech_tinyasr_repo)
        self.form.addRow("Video nói tiếng", self.speech_language)
        self.form.addRow("Giọng nói: hiện", self.speech_show)
        self.options_button = QPushButton("⚙\ufe0e  Phông, cỡ chữ, màu…")
        self.options_button.clicked.connect(self.options)
        self.form.addRow("Kiểu phụ đề", self.options_button)
        self.history_button = QPushButton("☰  Các câu đã qua…")
        self.history_button.clicked.connect(self.history)
        self.form.addRow("Xem lại", self.history_button)
        self.export_button = QPushButton("Xuất transcript ra file TXT…")
        self.export_button.clicked.connect(self.export)
        self.form.addRow("Transcript", self.export_button)

        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.privacy.setStyleSheet("color: gray; font-size: 11px;")
        self.status = QLabel()
        self.status.setWordWrap(True)
        # Bộ dịch trên máy hỏng thì chỉ gợi ý; chữ chỉ ra mạng khi người dùng tự bấm.
        self.switch_button = QPushButton("Chuyển sang Google Translate (gửi chữ qua mạng)")
        self.switch_button.clicked.connect(
            lambda: self.engine.setCurrentIndex(self.engine.findData("google")))
        self.switch_button.hide()
        self.download_button = QPushButton()
        self.download_button.clicked.connect(self.download)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(self.permission_label)
        layout.addWidget(self.permission_button)
        layout.addWidget(self.download_button)
        layout.addWidget(self.live_button)
        layout.addWidget(self.again_button)
        layout.addWidget(self.speech_button)
        layout.addWidget(self.region_button)
        layout.addWidget(self.pause_button)
        layout.addWidget(self.stop_button)
        layout.addSpacing(4)
        layout.addLayout(self.form)
        layout.addWidget(self.status)
        layout.addWidget(self.switch_button)
        layout.addWidget(self.privacy)

        self.target.currentIndexChanged.connect(self._apply)
        self.engine.currentIndexChanged.connect(self._apply)
        self.speech_model.currentIndexChanged.connect(self._apply)
        self.speech_language.currentIndexChanged.connect(self._apply)
        self.speech_show.currentIndexChanged.connect(self._apply)
        self.model.editingFinished.connect(self._apply)
        self.local_model.editingFinished.connect(self._apply)
        self.speech_whisper_file.editingFinished.connect(self._apply)
        self.speech_hf_repo.editingFinished.connect(self._apply)
        self.speech_sherpa_repo.editingFinished.connect(self._apply)
        self.speech_tinyasr_repo.editingFinished.connect(self._apply)
        self._refresh_engine()
        self.set_running(False)

    def _refresh_engine(self):
        engine = ENGINES[self.settings.engine]
        self.form.setRowVisible(self.model, engine.id == "claude")
        self.form.setRowVisible(self.local_model, engine.id == "local")
        self.form.setRowVisible(self.speech_whisper_file, self.speech_model.currentData() == "whisper_custom")
        quan_selected = self.speech_model.currentData() == "quan"
        self.form.setRowVisible(self.hf_token_row, quan_selected)
        self.form.setRowVisible(self.hf_access_row, quan_selected)
        self.form.setRowVisible(self.speech_hf_repo, self.speech_model.currentData() == "hf_custom")
        self.form.setRowVisible(self.speech_sherpa_repo, self.speech_model.currentData() == "sherpa_custom")
        self.form.setRowVisible(self.speech_tinyasr_repo, self.speech_model.currentData() == "tinyasr_custom")
        self.form.setRowVisible(self.key_row, engine.needs_key)
        self.form.setRowVisible(self.names_button, engine.uses_names)
        self.key.clear()
        self.privacy.setText(
            "Chữ và giọng nói được đọc, nghe và dịch ngay trên máy, không gửi đi đâu." if engine.on_device else
            "Chữ và giọng nói được đọc, nghe ngay trên máy. Chỉ phần chữ, không phải hình hay tiếng, gửi tới "
            f"{engine.name} để dịch.")
        self.adjustSize()

    def offer_google(self, offer: bool):
        """Hiện nút chuyển sang Google khi bộ dịch trên máy đang chọn không chạy được."""
        self.switch_button.setVisible(offer and ENGINES[self.settings.engine].on_device)
        self.adjustSize()

    def _apply(self):
        self.settings.target = self.target.currentData()
        self.settings.engine = self.engine.currentData()
        self.settings.speech_model = self.speech_model.currentData()
        self.settings.speech_language = self.speech_language.currentData()
        self.settings.speech_show = self.speech_show.currentData()
        self.settings.claude_model = self.model.text().strip() or config.DEFAULT_CLAUDE_MODEL
        self.settings.local_model = self.local_model.text().strip()
        self.settings.speech_whisper_file = self.speech_whisper_file.text().strip()
        self.settings.speech_hf_repo = self.speech_hf_repo.text().strip()
        self.settings.speech_sherpa_repo = self.speech_sherpa_repo.text().strip()
        self.settings.speech_tinyasr_repo = self.speech_tinyasr_repo.text().strip()
        self._refresh_engine()
        self.changed.emit()

    def _edit_names(self):
        text, ok = QInputDialog.getMultiLineText(
            self, "Bảng tên riêng", "Mỗi dòng một tên, ví dụ: 白月 = Bạch Nguyệt", self.settings.names)
        if ok:
            self.settings.names = text
            self.changed.emit()

    def _save_key(self):
        if not self.key.text().strip():
            return
        try:
            config.save_api_key(self.settings.engine, self.key.text())
        except Exception as e:
            self.status.setText(f"Không lưu được khoá vào {config.KEYCHAIN}: {e}")
            return
        self.key.clear()
        self.status.setText(f"Đã lưu khoá {ENGINES[self.settings.engine].name} vào {config.KEYCHAIN}.")
        self.changed.emit()

    def _save_hf_token(self):
        token = self.hf_token.text().strip()
        if not token:
            return
        try:
            config.save_hf_token(token)
        except Exception as e:
            self.status.setText(f"Không lưu được token vào {config.KEYCHAIN}: {e}")
            return
        self.hf_token.clear()
        self.status.setText(f"Đã lưu Hugging Face token vào {config.KEYCHAIN}.")
        self.changed.emit()

    def _open_hf_access(self):
        QDesktopServices.openUrl(QUrl("https://huggingface.co/qnguyen3/QUAN-Transcribe-1.0"))
        QDesktopServices.openUrl(QUrl("https://huggingface.co/google/embeddinggemma-2"))

    def offer_models(self, names: list[str], downloading: bool = False):
        """Hiện nút tải khi còn thiếu model cho bộ dịch và phần nghe đang chọn."""
        size = download.gigabytes(sum(download.SOURCES[n].size for n in names))
        self.download_button.setText("Dừng tải model" if downloading else f"{download.BUTTON} ({size} GB)")
        self.download_button.setVisible(downloading or bool(names))
        self.adjustSize()

    def set_permission(self, granted: bool):
        self.permission_label.setVisible(not granted)
        self.permission_button.setVisible(not granted)
        self.permission_label.setText("" if granted else capture.permission_message())
        self.adjustSize()

    def set_running(self, running: bool, paused: bool = False):
        self.live_button.setVisible(not running)
        self.speech_button.setVisible(not running)
        self.again_button.setVisible(not running and self.settings.last_region is not None)
        self.pause_button.setText("Tiếp tục dịch" if paused else "Tạm dừng")
        self.pause_button.setVisible(running)
        self.stop_button.setVisible(running)
        self.adjustSize()


class Controller(QObject):
    engine_ready = Signal(str, str)  # bộ dịch, lỗi nếu có
    answered = Signal(object, object, str)  # hàm nhận, câu trả lời, lỗi nếu có

    def __init__(self, settings=None, capturer=None, has_permission=capture.has_permission,
                 translator_factory=make_translator, speech_models=None, audio_factory=SystemAudio):
        super().__init__()
        self.settings = settings or config.load_settings()
        self.capturer = capturer or ScreenCapturer()
        self.has_permission = has_permission
        self.translator_factory = translator_factory
        self.speech_models = speech_models or {name: model for name, (_, model) in SPEECH_MODELS.items()}
        self.audio_factory = audio_factory
        self._speech_choice = None  # (model, ngôn ngữ, cách hiện) của phiên giọng nói đang chạy
        self.live_ocr = OcrEngine(LIVE_SIDE)
        self.screen_ocr = OcrEngine(SCREEN_SIDE, merge_gap=0.8)
        self._translator = None
        self.session = self.job = self.overlay = self.frame = self.in_place = None
        self.panel = self.sample = None  # bảng tùy chọn phụ đề và khung mẫu khi chưa dịch gì
        self.sentences = deque(maxlen=LIMIT)  # các câu đã qua, chỉ nằm trong bộ nhớ
        self._said = {}  # câu nói đang chờ bản dịch, theo số thứ tự
        self.history = self.card = None  # bảng các câu đã qua và thẻ nghĩa của từ
        self.selectors = []
        self.hotkeys = None
        self.downloader = None

        self.window = ControlWindow(self.settings)
        self.window.start.connect(self.choose_region)
        self.window.stop.connect(self.stop_live)
        self.window.pause.connect(self.toggle_pause)
        self.window.again.connect(self.live_again)
        self.window.speech.connect(self.start_speech)
        self.window.options.connect(self.toggle_options)
        self.window.history.connect(self.toggle_history)
        self.window.download.connect(self.toggle_download)
        self.window.export.connect(self.export_transcript)
        self.window.changed.connect(self._settings_changed)
        self.engine_ready.connect(self._engine_ready)
        self.answered.connect(self._answered)
        self._prepared = None

        self.tray = QSystemTrayIcon(tray_icon(), self)
        self.tray.setToolTip("Elumi")
        menu = QMenu()
        self.live_action = menu.addAction(f"Dịch phụ đề trực tiếp  {PREFIX}R", lambda: self.choose_region(LIVE))
        self.again_action = menu.addAction(f"Dịch tiếp vùng phụ đề cũ  {PREFIX}D", self.live_again)
        self.speech_action = menu.addAction(f"Dịch giọng nói trong video  {PREFIX}V", self.start_speech)
        menu.addAction("Dịch một vùng màn hình", lambda: self.choose_region(REGION))
        self.pause_action = menu.addAction("Tạm dừng", self.toggle_pause)
        self.stop_action = menu.addAction(f"Dừng dịch  {PREFIX}D", self.stop_live)
        menu.addSeparator()
        menu.addAction("Các câu đã qua", self.toggle_history)
        menu.addAction("Mở cửa sổ Elumi", self.show_window)
        quit_action: QAction = menu.addAction("Thoát")
        quit_action.triggered.connect(QApplication.quit)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self._set_running(False)

    def run(self, ask_permission: bool = True):
        self.tray.show()
        granted = self.has_permission()
        self.window.set_permission(granted)
        self.show_window()
        if not granted and ask_permission:
            capture.request_permission()  # macOS tự hiện hộp thoại của nó
        threading.Thread(target=self.live_ocr.load, daemon=True).start()
        self._prepare_engine()

    def enable_hotkeys(self):
        """Cùng với ⌃⌥ (Ctrl+Alt): D bắt đầu hoặc dừng, P tạm dừng, R chọn vùng mới, V dịch giọng nói."""
        self.hotkeys = HotKeys({"D": self.toggle_live, "P": self.toggle_pause,
                                "R": lambda: self.selectors or self.choose_region(LIVE),
                                "V": self.toggle_speech})
        if self.hotkeys.failed:
            names = ", ".join(PREFIX + k for k in self.hotkeys.failed)
            self.window.status.setText(f"Không dùng được phím tắt {names}: app khác đang giữ.")

    def _prepare_engine(self):
        """Mở sẵn model ở luồng nền; đổi sang bộ dịch khác thì trả lại bộ nhớ."""
        name = self.settings.engine
        if name == self._prepared:
            return
        old, self._prepared = self._prepared, name
        self.window.status.setText("")
        self.window.offer_google(False)
        prepare = ENGINES[name].prepare
        if prepare:
            self.window.status.setText(f"Đang mở model {ENGINES[name].name}…")

        def work():
            if old and ENGINES[old].release:
                ENGINES[old].release()
            if prepare:
                try:
                    prepare()
                    self.engine_ready.emit(name, "")
                except TranslateError as e:
                    self.engine_ready.emit(name, str(e))

        threading.Thread(target=work, name="mo-model", daemon=True).start()

    def _engine_ready(self, name: str, error: str):
        if name == self.settings.engine:
            self.window.status.setText(error or f"Model {ENGINES[name].name} đã sẵn sàng.")
            self.window.offer_google(bool(error))

    # Tải model

    def _missing_models(self) -> list[str]:
        return download.missing(self.settings.engine, self.settings.speech_model)

    def _offer_models(self):
        self.window.offer_models(self._missing_models(), bool(self.downloader))

    def toggle_download(self):
        if self.downloader:
            self.downloader.stop()
            return
        self.downloader = download.Downloader(self._missing_models())
        self.downloader.progressed.connect(self._downloading)
        self.downloader.finished.connect(self._downloaded)
        self.downloader.start()
        self._offer_models()

    def _downloading(self, done: int, total: int):
        self.window.status.setText(f"Đang tải model: {download.gigabytes(done)} / {download.gigabytes(total)} GB")

    def _downloaded(self, error: str):
        self.downloader = None
        self._prepared = None  # lần mở trước đã báo thiếu model
        self._prepare_engine()
        if error:
            self.window.status.setText(error)
        self._offer_models()

    def show_window(self):
        self.window.set_permission(self.has_permission())
        self._offer_models()
        self.window.show()
        activate_app()
        self.window.raise_()

    def _settings_changed(self):
        self._translator, error = None, ""
        speech, wanted = self._speech_choice, self._speech_wanted()
        if speech and speech != wanted:
            self.start_speech()  # đổi model, ngôn ngữ nghe hoặc cách hiện thì mở lại phiên nghe
        elif self.session and not (speech and self.settings.speech_show == "source"):
            # Đang dịch dở thì câu kế tiếp dùng ngay bộ dịch vừa chọn.
            try:
                self.session.use(self._get_translator(), self.settings.target)
            except TranslateError as e:  # ví dụ chưa có khoá: dừng, không lén dùng tiếp bộ cũ
                self.stop_live()
                error = str(e)
        self._prepare_engine()
        self._offer_models()
        self._save_settings()
        if error:
            self.window.status.setText(error)

    def _save_settings(self):
        try:
            config.save_settings(self.settings)
        except OSError as e:
            self.window.status.setText(f"Không lưu được cài đặt: {e}")

    def _get_translator(self):
        if self._translator is None:
            self._translator = self.translator_factory(self.settings)
        return self._translator

    def choose_region(self, mode: str):
        """Kiểm tra quyền trước, rồi mới cho chọn vùng."""
        if not self.has_permission():
            self.show_window()
            return
        self.close_in_place()
        self.close_options()
        self._close_selectors()
        self.window.hide()
        for screen in QGuiApplication.screens():
            selector = RegionSelector(screen, HINTS[mode])
            selector.selected.connect(lambda rect, m=mode: self._region_chosen(m, rect))
            selector.cancelled.connect(self._selection_cancelled)
            self.selectors.append(selector)
            selector.begin()

    def _close_selectors(self):
        for s in self.selectors:
            s.close()
            s.deleteLater()
        self.selectors = []

    def _selection_cancelled(self):
        self._close_selectors()
        self.show_window()

    def _region_chosen(self, mode: str, rect: QRect):
        self._close_selectors()
        try:
            translator = self._get_translator()
        except TranslateError as e:
            self.window.status.setText(str(e))
            self.show_window()
            return
        if mode == LIVE:
            self.start_live(rect, translator)
        else:
            self.translate_once(rect, translator)

    # Dịch phụ đề trực tiếp

    def live_again(self):
        """Dịch tiếp đúng vùng của lần trước, không phải kéo chọn lại."""
        r = self.settings.last_region
        rect = QRect(*r) if r else QRect()
        if self.session or not any(s.geometry().contains(rect) for s in QGuiApplication.screens()):
            if not self.session:  # đã đổi màn hình: vùng cũ không còn
                self.choose_region(LIVE)
            return
        if not self.has_permission():
            self.show_window()
            return
        self.window.hide()
        self._region_chosen(LIVE, rect)

    def toggle_live(self):
        if self.session:
            self.stop_live()
        elif self.settings.last_region:
            self.live_again()
        elif not self.selectors:
            self.choose_region(LIVE)

    def toggle_pause(self):
        if not self.session:
            return
        if self.session.paused:
            self.session.resume()
        else:
            self.session.pause()
        self.overlay.show_paused(self.session.paused)
        self._set_running(True)

    def start_live(self, rect: QRect, translator):
        self.stop_live()
        self.frame = RegionFrame(rect)
        self.frame.resized.connect(self._region_resized)
        self.overlay = SubtitleOverlay(rect, self.settings)
        self._connect_overlay()
        self.session = LiveSession(self.capturer, self.live_ocr, translator, self._remember_region(rect),
                                   self.settings.target)
        self.session.translated.connect(self._live_translated)
        self.session.untranslated.connect(self._live_untranslated)
        self.session.changed.connect(lambda: self.overlay and self.overlay.source_changed())
        self.session.cleared.connect(lambda: self.overlay and self.overlay.source_cleared())
        self.session.noted.connect(self._subtitle_noted)
        self.session.failed.connect(self._live_failed)
        self.frame.show()
        self.overlay.show()
        self.session.start()
        self._set_running(True)

    def _remember_region(self, rect: QRect) -> Rect:
        """Nhớ vùng phụ đề cho lần dịch sau."""
        self.settings.last_region = [rect.x(), rect.y(), rect.width(), rect.height()]
        self._save_settings()
        return Rect(*self.settings.last_region)

    def _region_resized(self, rect: QRect, done: bool):
        """Khung dịch đi theo viền trong lúc kéo; thả chuột rồi mới đọc vùng mới."""
        self.overlay.follow(rect)
        if done:
            self.session.region = self._remember_region(rect)

    def _live_translated(self, _source: str, text: str):
        self._translator_works()
        if self.overlay:
            self.overlay.show_translation(text)

    def _translator_works(self):
        if not self.window.switch_button.isHidden():  # bộ dịch đã chạy lại được
            self.window.status.setText("")
            self.window.offer_google(False)

    def _live_untranslated(self, source: str, why: str):
        if ENGINES[self.settings.engine].on_device:
            self.window.status.setText(why)
            self.window.offer_google(True)
            why += " Mở cửa sổ Elumi để đổi bộ dịch."
        if self.overlay:
            self.overlay.show_untranslated(source, why)

    def _live_failed(self, message: str, fatal: bool):
        if fatal:
            self.stop_live()
            self.window.status.setText(message)
            self.show_window()
        elif self.overlay:
            self.overlay.show_note(message)

    def stop_live(self):
        self.close_options()
        if self.session:
            self.session.stop()
        for w in (self.overlay, self.frame):
            if w:
                w.close()
                w.deleteLater()
        self.session = self.overlay = self.frame = self._speech_choice = None
        self._set_running(False)

    def _connect_overlay(self):
        self.overlay.closed.connect(self.stop_live)
        self.overlay.resized.connect(self._save_settings)
        self.overlay.pause_toggled.connect(self.toggle_pause)
        self.overlay.options_clicked.connect(self.toggle_options)
        self.overlay.history_clicked.connect(self.toggle_history)
        self.overlay.word_clicked.connect(lambda source, word, at: self.look_up(
            source, word, QRect(at.x(), self.overlay.y(), 1, self.overlay.height())))

    # Tùy chọn phụ đề

    def toggle_options(self):
        """Mở bảng tùy chọn cạnh khung phụ đề; chưa dịch gì thì hiện một khung mẫu để xem thử."""
        if self.panel:
            self.close_options()
            return
        self.close_history()
        overlay = self.overlay
        if not overlay:
            screen = self.window.screen() or QGuiApplication.primaryScreen()
            overlay = self.sample = SpeechOverlay(screen.geometry(), self.settings)
            overlay.be_sample()
            overlay.closed.connect(self.close_options)
            overlay.resized.connect(self._save_settings)
            overlay.show()
        overlay.show_sample(True)
        self.panel = OptionsPanel(self.settings)
        self.panel.changed.connect(self._look_changed)
        self.panel.closed.connect(self.close_options)
        screen = QGuiApplication.screenAt(overlay.geometry().center()) or QGuiApplication.primaryScreen()
        self.panel.move(place_panel(overlay.keep_clear(), self.panel.size(), screen.geometry()))
        self.panel.show()

    def _look_changed(self):
        (self.overlay or self.sample).apply_look()
        self._save_settings()

    def close_options(self):
        if self.overlay:
            self.overlay.show_sample(False)
        for w in (self.panel, self.sample):
            if w:
                w.close()
                w.deleteLater()
        self.panel = self.sample = None

    # Xem lại câu và tra từ

    def toggle_history(self):
        if self.history:
            self.close_history()
            return
        self.close_options()  # hai bảng cùng đứng cạnh khung phụ đề
        beside = self.overlay.keep_clear() if self.overlay else self.window.geometry()
        screen = (QGuiApplication.screenAt(beside.center()) or QGuiApplication.primaryScreen()).geometry()
        self.history = HistoryPanel(self.sentences, min(560, round(screen.height() * 0.6)))
        self.history.closed.connect(self.close_history)
        self.history.view.picked.connect(
            lambda source, word, at: self.look_up(source, word, QRect(at.x(), at.y() - 12, 1, 24)))
        self.history.view.wanted.connect(self._translate_missed)
        self.history.move(place_panel(beside, self.history.size(), screen))
        self.history.show()

    def close_history(self):
        if self.history:
            self.history.close()
            self.history.deleteLater()
        self.history = None

    def export_transcript(self):
        if not self.sentences:
            self.window.status.setText("Chưa có câu nào để xuất.")
            return
        path, _ = QFileDialog.getSaveFileName(self.window, "Xuất transcript", "man-dich-transcript.txt",
                                               "Tệp văn bản (*.txt)")
        if not path:
            return
        content = "\n\n".join(
            f"[{sentence.time}]\n{sentence.source}"
            + (f"\n{sentence.text}" if sentence.text and sentence.text != sentence.source else "")
            for sentence in self.sentences)
        try:
            from pathlib import Path
            Path(path).write_text(content + "\n", encoding="utf-8")
        except OSError as e:
            self.window.status.setText(f"Không ghi được file: {e}")
        else:
            self.window.status.setText(f"Đã xuất {len(self.sentences)} câu.")

    def _note(self, source: str, text: str = "") -> Sentence:
        sentence = Sentence(source, text)
        self.sentences.append(sentence)
        if self.history:
            self.history.view.add(sentence)
        return sentence

    def _note_text(self, sentence: Sentence, text: str, error: str = ""):
        sentence.text = text
        if self.history:
            self.history.view.write(sentence, error)

    def _subtitle_noted(self, source: str, text: str):
        last = self.sentences[-1] if self.sentences else None
        if text:
            if sentence := next((s for s in reversed(self.sentences) if s.source == source), None):
                self._note_text(sentence, text)
        elif not last or not normalize(source).startswith(normalize(last.source)):
            self._note(source)
        elif normalize(source) != normalize(last.source):  # phụ đề tự động đang dài thêm: vẫn là câu đó
            last.source = source
            self._note_text(last, "")

    def _translate_missed(self, sentence: Sentence):
        self._ask(lambda translator, target: translator.translate([sentence.source], target)[0],
                  lambda text, error: self._note_text(sentence, text or "", error))

    def look_up(self, source: str, word, near: QRect):
        """Hiện thẻ nghĩa của từ vừa bấm, cạnh chỗ bấm."""
        self.close_card()
        screen = QGuiApplication.screenAt(near.center()) or QGuiApplication.primaryScreen()
        self.card = card = WordCard(word, near, screen.geometry())
        card.closed.connect(self.close_card)
        card.show()
        self._ask(lambda translator, target: translator.define(word.text, source, target),
                  lambda meanings, error: self.card is card and card.show_meaning(meanings or [error]))

    def close_card(self):
        if self.card:
            self.card.close()
            self.card.deleteLater()
        self.card = None

    def _ask(self, question, receiver):
        """Hỏi bộ dịch ở luồng nền; receiver(câu trả lời, lỗi) chạy ở luồng giao diện."""
        target = self.settings.target
        try:
            translator = self._get_translator()
        except TranslateError as e:
            receiver(None, str(e))
            return

        def work():
            try:
                answer, error = question(translator, target), ""
            except TranslateError as e:
                answer, error = None, str(e)
            except Exception as e:
                answer, error = None, f"Lỗi khi dịch: {e}"
            self.answered.emit(receiver, answer, error)

        threading.Thread(target=work, name="tra-tu", daemon=True).start()

    def _answered(self, receiver, answer, error: str):
        receiver(answer, error)

    # Dịch giọng nói

    def toggle_speech(self):
        if self._speech_choice:
            self.stop_live()
        elif not self.selectors:
            self.start_speech()

    def _speech_wanted(self) -> tuple[str, str, str]:
        s = self.settings
        return s.speech_model, s.speech_language, s.speech_show

    def start_speech(self):
        """Nghe tiếng của máy, hiện lời gốc và bản dịch gần đáy màn hình đang dùng."""
        self.stop_live()
        s = self.settings
        model, problem = self.speech_models.get(s.speech_model), ""
        if s.speech_model == "quan":
            model = QuanModel(token=config.load_hf_token())
        elif s.speech_model == "whisper_custom":
            model = WhisperModel(file=s.speech_whisper_file)
        elif s.speech_model == "hf_custom":
            model = HuggingFaceASR(s.speech_hf_repo)
        elif s.speech_model == "sherpa_custom":
            model = SherpaASR(s.speech_sherpa_repo)
        elif s.speech_model == "tinyasr_custom":
            model = TinyASRONNX(s.speech_tinyasr_repo or TINYASR_DEFAULT_REPO)
        if missing := model.missing():
            if s.speech_model == "quan":
                problem = "Thiếu package QUAN-Transcribe. Cài bằng: python -m pip install -r requirements-quan.txt"
            elif s.speech_model == "hf_custom":
                problem = "Thiếu Transformers ASR. Cài bằng: python -m pip install -r requirements-hf-asr.txt"
            elif s.speech_model == "sherpa_custom":
                problem = "Thiếu Sherpa-ONNX. Cài bằng: python -m pip install -r requirements-sherpa-asr.txt"
            elif s.speech_model == "tinyasr_custom":
                problem = "Thiếu Sherpa-ONNX. Cài bằng: python -m pip install -r requirements-sherpa-asr.txt"
            else:
                problem = f"Chưa có model nghe ({', '.join(missing)}). Mở cửa sổ Elumi rồi bấm “{download.BUTTON}”."
        try:
            translator = None if s.speech_show == "source" else self._get_translator()
        except TranslateError as e:
            problem = str(e)
        if problem or not self.has_permission():
            self.window.status.setText(problem)
            self.show_window()
            return
        self.window.hide()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.overlay = SpeechOverlay(screen.geometry(), s)
        self._connect_overlay()
        self._said = {}
        hint = " ".join(name for name, _ in parse_names(s.names))  # để nghe đúng các tên riêng
        self.session = SpeechSession(self.audio_factory(), model, translator, s.target,
                                     s.speech_language, hint)
        self._speech_choice = self._speech_wanted()
        self.session.ready.connect(lambda: self.overlay and self.overlay.show_listening())
        self.session.heard.connect(self._speech_heard)
        self.session.translated.connect(self._speech_translated)
        self.session.untranslated.connect(lambda n, source, why: self._live_untranslated(source, why))
        self.session.failed.connect(self._live_failed)
        self.overlay.show()
        self.session.start()
        self._set_running(True)

    def _speech_heard(self, number: int, text: str, final: bool):
        if final and text:
            self._said[number] = self._note(text)
        if not self.overlay:
            return
        if self.settings.speech_show == "both":
            self.overlay.show_source(number, text, final)
        elif self.settings.speech_show == "source" and text:
            self.overlay.show_speech(number, text, final)

    def _speech_translated(self, number: int, text: str, final: bool):
        self._translator_works()
        if final and number in self._said:
            self._note_text(self._said.pop(number), text)
        elif final and text:  # nói sẵn bằng ngôn ngữ đích
            self._note(text, text)
        if self.overlay:
            self.overlay.show_speech(number, text, final)

    def _set_running(self, running: bool):
        paused = running and self.session.paused
        self.window.set_running(running, paused)
        self.live_action.setEnabled(not running)
        self.speech_action.setEnabled(not running)
        self.again_action.setEnabled(not running and self.settings.last_region is not None)
        self.pause_action.setText(("Tiếp tục dịch" if paused else "Tạm dừng") + f"  {PREFIX}P")
        self.pause_action.setEnabled(running)
        self.stop_action.setEnabled(running)

    # Dịch một vùng

    def translate_once(self, rect: QRect, translator):
        self.tray.setToolTip("Elumi: đang dịch…")
        self.job = RegionJob(self.capturer, self.screen_ocr, translator,
                             Rect(rect.x(), rect.y(), rect.width(), rect.height()),
                             self.settings.target)
        self.job.done.connect(lambda items: self._region_done(rect, items))
        self.job.failed.connect(self._region_failed)
        self.job.start()

    def _region_done(self, rect: QRect, items):
        self.tray.setToolTip("Elumi")
        if not items:
            self._region_failed("Không đọc thấy chữ nào trong vùng đã chọn.")
            return
        self.window.status.setText("")
        self.in_place = InPlaceOverlay(rect, items)
        self.in_place.closed.connect(self.close_in_place)
        self.in_place.show()
        activate_app()
        self.in_place.activateWindow()

    def _region_failed(self, message: str, by_translator: bool = False):
        self.tray.setToolTip("Elumi")
        self.window.status.setText(message)
        self.window.offer_google(by_translator)
        self.show_window()

    def close_in_place(self):
        if self.in_place:
            self.in_place.close()
            self.in_place.deleteLater()
            self.in_place = None

    def shutdown(self):
        if self.hotkeys:
            self.hotkeys.close()
        if self.downloader:
            self.downloader.stop()
        session = self.session
        self.stop_live()
        if isinstance(session, SpeechSession):
            session.stop(2.0)
        self.close_in_place()
        self.close_history()
        self.close_card()
        self._close_selectors()
        self.tray.hide()
        for engine in ENGINES.values():
            if engine.release:
                engine.release()
        for model in self.speech_models.values():
            model.unload()


def create_app(argv) -> QApplication:
    app = QApplication(argv)
    app.setApplicationName("Elumi")
    app.setWindowIcon(QIcon(str(config.APP_ICON)))
    app.setQuitOnLastWindowClosed(False)
    use_accessory_mode()
    return app
