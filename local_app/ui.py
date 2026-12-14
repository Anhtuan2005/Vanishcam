"""A local camera desk: one clear next action and a separate clean video output.

Human: someone joining a call, who needs disappearance to work without diagnosing
models. Domain: viewfinder, room plate, silhouette, target lock, tally, recovery.
Signature: a three-stage path above the viewfinder, with explicit target consent.
Hierarchy: next action / subject image, then camera setup, then folded preferences.
Palette: plaster canvas, viewfinder charcoal, tally green, exposure amber, error red,
silver hardware borders. Quiet inset controls; no dashboard metrics in the main flow.
Segoe UI for native Windows readability; 12/13/18/22 px type and 4 px spacing grid.
Only the control panel contains status/selection labels. Meeting video stays clean.
"""
from __future__ import annotations

import sys
import os
from dataclasses import replace
import cv2
from PySide6.QtCore import Qt, QTimer, Signal, QRectF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPen, QPalette
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QPushButton, QProgressBar, QScrollArea, QSizePolicy, QSpinBox, QStyledItemDelegate,
    QStyle, QTabWidget, QVBoxLayout, QWidget)

try:
    from .desktop_worker import DesktopWorker
    from .settings import Settings, load_settings, save_settings
    from .ui_state import Journey, journey
    from .session_identity import IdentityMemory
except ImportError:
    from desktop_worker import DesktopWorker
    from settings import Settings, load_settings, save_settings
    from ui_state import Journey, journey
    from session_identity import IdentityMemory


INK = "#232B28"
CANVAS = "#F3F2EE"
SURFACE = "#E9EAE4"
ACCENT = "#27685A"
MUTED = "#65716B"
BORDER = "#D5DBD3"

STYLE = f"""
QWidget {{ font-family: 'Segoe UI'; font-size: 13px; color: {INK}; }}
QMainWindow, QScrollArea, #panelBody {{ background: {CANVAS}; }}
QLabel {{ background: transparent; }}
QLabel[role='title'] {{ font-size: 26px; font-weight: 650; }}
QLabel[role='journey'] {{ font-size: 18px; font-weight: 600; }}
QLabel[role='local'] {{ color: {ACCENT}; font-size: 11px; font-weight: 600; }}
QLabel[role='section'] {{ font-size: 15px; font-weight: 600; }}
QLabel[role='hint'] {{ color: {MUTED}; font-size: 12px; }}
QLabel[role='notice'] {{ color: {MUTED}; background: transparent; padding: 0; }}
QLabel[role='notice'][tone='warning'] {{ color: #75551D; background: #EEE7D5; border-radius: 6px; }}
QLabel[role='notice'][tone='error'] {{ color: #8C3530; background: #F3E2DD; border-radius: 6px; }}
QLabel[role='step'] {{ color: {MUTED}; font-size: 11px; padding: 6px 4px; border-bottom: 2px solid {BORDER}; }}
QLabel[role='step'][current='true'] {{ color: {ACCENT}; border-color: {ACCENT}; font-weight: 600; }}
QPushButton {{ background: #E4E8E1; border: 1px solid {BORDER}; border-radius: 6px;
              padding: 8px 12px; min-height: 22px; font-weight: 600; }}
QPushButton:hover {{ background: #D8E2D8; }}
QPushButton:pressed {{ background: #C8D8CC; }}
QPushButton:focus {{ border: 2px solid {ACCENT}; }}
QPushButton:disabled {{ color: #88928B; background: #E7E9E3; }}
QPushButton[primary='true'] {{ background: {ACCENT}; color: #F3F6F0; border-color: {ACCENT}; }}
QPushButton[primary='true']:hover {{ background: #1E5649; }}
QPushButton[primary='true']:disabled {{ background: #A7BAB0; border-color: #A7BAB0; color: #EEF1EB; }}
QPushButton[quiet='true'] {{ border-color: transparent; background: transparent; color: {MUTED}; padding: 4px 6px; min-height: 18px; }}
QPushButton[quiet='true']:hover {{ background: #E4E8E1; color: {INK}; }}
QProgressBar {{ border: none; background: #DDE4DB; max-height: 4px; min-height: 4px; }}
QProgressBar::chunk {{ background: {ACCENT}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 4px; }}
QTabBar::tab {{ background: {SURFACE}; padding: 7px 10px; color: {MUTED}; }}
QTabBar::tab:selected {{ background: {CANVAS}; color: {INK}; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{ background: {SURFACE}; border: 1px solid {BORDER};
    border-radius: 4px; padding: 6px; min-height: 24px; selection-background-color: {ACCENT}; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {CANVAS}; color: {INK};
    border: 1px solid {BORDER}; selection-background-color: {ACCENT};
    selection-color: #F3F6F0; outline: none; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 4px 8px; }}
QComboBox QAbstractItemView::item:selected {{ background: {ACCENT}; color: #F3F6F0; }}
QCheckBox {{ spacing: 8px; min-height: 28px; }}
QFrame[divider='true'] {{ background: {BORDER}; max-height: 1px; }}
QScrollArea {{ border: none; }}
"""


def label(text, role=None):
    item = QLabel(text)
    item.setWordWrap(True)
    if role:
        item.setProperty("role", role)
    return item


class VideoView(QWidget):
    clicked = Signal(int, int, int)
    key_pressed = Signal(int)
    closed = Signal()

    def __init__(self, selector=False):
        super().__init__()
        self.selector = selector
        self.selection_allowed = True
        self.auto_acquiring = False
        self.frame = None
        self.frame_id = 0
        self.people, self.selected = [], None
        self.video_rect = QRectF()
        self.empty_message = "Mở camera để thấy hình của bạn ở đây."
        self.setMinimumSize(240, 135)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Chọn người từ camera thật" if selector else "Video gửi tới cuộc họp")

    def set_frame(self, frame, frame_id, people=(), selected=None):
        self.frame = frame
        self.frame_id, self.people, self.selected = frame_id, people, selected
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#171E1B"))
        self.video_rect = QRectF()
        if self.frame is None:
            if self.selector:
                painter.setPen(QPen(QColor("#53685D"), 1))
                inset, length = 18, 16
                for x, y, dx, dy in ((inset, inset, 1, 1), (self.width()-inset, inset, -1, 1),
                                     (inset, self.height()-inset, 1, -1), (self.width()-inset, self.height()-inset, -1, -1)):
                    painter.drawLine(x, y, x + dx * length, y)
                    painter.drawLine(x, y, x, y + dy * length)
                painter.setPen(QColor("#B6C6BC"))
                painter.setFont(QFont("Segoe UI", 10))
                painter.drawText(self.rect().adjusted(24, 24, -24, -24),
                                 Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.empty_message)
            return
        h, w = self.frame.shape[:2]
        ratio = min(self.width() / w, self.height() / h)
        rect = QRectF((self.width() - w * ratio) / 2, (self.height() - h * ratio) / 2, w * ratio, h * ratio)
        self.video_rect = rect
        image = QImage(self.frame.data, w, h, self.frame.strides[0], QImage.Format.Format_BGR888)
        painter.drawImage(rect, image)
        if self.selector:
            for person in self.people:
                chosen = person is self.selected
                painter.setPen(QPen(QColor("#6EE3AF" if chosen else "#DBE6DE"), 3 if chosen else 1))
                x1, y1, x2, y2 = person.box
                painter.drawRect(QRectF(rect.x() + x1 * ratio, rect.y() + y1 * ratio,
                                        (x2 - x1) * ratio, (y2 - y1) * ratio))
                painter.setFont(QFont("Segoe UI", 8))
                text = "Đang theo dõi" if chosen else "Đang xác minh…"
                badge = QRectF(rect.x() + x1 * ratio, rect.y() + y1 * ratio,
                               painter.fontMetrics().horizontalAdvance(text) + 12, 20)
                painter.fillRect(badge, QColor(ACCENT if chosen else "#171E1B"))
                painter.setPen(QColor("#F3F6F0"))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, event):
        if self.selection_allowed and self.frame is not None and self.video_rect.contains(event.position()):
            h, w = self.frame.shape[:2]
            x = int((event.position().x() - self.video_rect.x()) / self.video_rect.width() * w)
            y = int((event.position().y() - self.video_rect.y()) / self.video_rect.height() * h)
            self.clicked.emit(self.frame_id, min(w - 1, x), min(h - 1, y))
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        self.key_pressed.emit(event.key())

    def closeEvent(self, event):
        self.closed.emit()
        event.accept()


def camera_choices():
    try:
        from pygrabber.dshow_graph import FilterGraph
        names = FilterGraph().get_input_devices()
        return [(i, name) for i, name in enumerate(names)
                if not any(word in name.lower() for word in ("obs", "unity", "virtual"))]
    except Exception:
        # No probing/opening cameras during discovery. Index is explicit when names are unavailable.
        return [(i, f"Camera {i}") for i in range(6)]


class ControlPanel(QMainWindow):
    def __init__(self, args, preferences=None, camera_list=None):
        super().__init__()
        self.args = args
        self.settings = preferences or load_settings()
        self.worker = None
        self.identity_memory = IdentityMemory()
        self.background_memory = {}
        self.closing = False
        self.last_frame = 0
        self.showing_output = False
        self.restart_after_stop = False
        self.waiting_for_stop = False
        self.setWindowTitle("VanishCam · Điều khiển")
        available = self.screen().availableGeometry()
        self.resize(460, min(760, available.height() - 40))
        self.setMinimumWidth(440)
        self.preview = VideoView()
        self.preview.setWindowTitle("Webcam - Preview")
        self.preview.resize(self.settings.width, self.settings.height)
        self.preview.selection_allowed = False
        self.preview.key_pressed.connect(self.shortcut)
        self.preview.closed.connect(lambda: self.command("reveal"))
        body = QWidget()
        body.setObjectName("panelBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)
        brand = QHBoxLayout()
        brand.addWidget(label("VanishCam", "title"), 1)
        brand.addWidget(label("●  Xử lý trên máy", "local"))
        layout.addLayout(brand)

        setup = QFormLayout()
        setup.setSpacing(8)
        self.camera = QComboBox()
        choices = camera_choices() if camera_list is None else camera_list
        for index, name in choices:
            self.camera.addItem(f"{index} · {name}", index)
        if self.camera.findData(self.settings.camera) < 0:
            self.camera.addItem(f"{self.settings.camera} · Camera đã lưu", self.settings.camera)
        self.camera.setCurrentIndex(self.camera.findData(self.settings.camera))
        self.mode = QComboBox()
        for name, value in (("Normal Vanish", "normal"), ("Naruto Vanish", "naruto"),
                            ("Teleport Vanish", "teleport"), ("Spider Web Vanish", "spider"),
                            ("Doctor Strange · Áo choàng & Portal", "mystic")):
            self.mode.addItem(name, value)
        self.mode.setCurrentIndex(self.mode.findData(self.settings.mode))
        setup.addRow("Camera thật", self.camera)
        setup.addRow("Hiệu ứng", self.mode)
        layout.addLayout(setup)
        self.start = QPushButton("Mở camera")
        self.start.setProperty("primary", True)
        self.start.clicked.connect(self.toggle_camera)
        layout.addWidget(self.start)
        steps = QHBoxLayout()
        steps.setSpacing(8)
        self.steps = []
        for text in ("01  Camera & nền", "02  AI theo dõi", "03  Biến mất"):
            item = label(text, "step")
            steps.addWidget(item, 1)
            self.steps.append(item)
        layout.addLayout(steps)
        self.journey_title = label("Mở camera để bắt đầu", "journey")
        layout.addWidget(self.journey_title)
        # Recovery information must be visible at startup, not below a scroll fold.
        # Keep it in the controls only; the clean video view is never annotated.
        self.message = label("Chọn camera rồi bấm Mở camera. Video chỉ xử lý trên máy.", "notice")
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.message)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setAccessibleName("Tiến trình chuẩn bị camera hoặc hiệu ứng")
        self.busy.hide()
        layout.addWidget(self.busy)
        self.automatic_background = QPushButton("Dùng nền tự tạo · không cần ra khỏi hình")
        self.automatic_background.setProperty("primary", True)
        self.automatic_background.clicked.connect(self.use_automatic_background)
        self.automatic_background.hide()
        layout.addWidget(self.automatic_background)
        self.scan_room_button = QPushButton("Quét nền sạch · vẫn ở trong hình")
        self.scan_room_button.clicked.connect(lambda: self.command("scan_room"))
        self.scan_room_button.hide()
        layout.addWidget(self.scan_room_button)

        selection_row = QHBoxLayout()
        self.view_heading = label("Theo dõi người", "section")
        selection_row.addWidget(self.view_heading, 1)
        layout.addLayout(selection_row)
        self.selector = VideoView(selector=True)
        self.selector.setMinimumHeight(190)
        self.selector.setMaximumHeight(230)
        self.selector.selection_allowed = False
        self.selector.key_pressed.connect(self.shortcut)
        layout.addWidget(self.selector)
        self.target_hint = label("AI tự xác minh người · khung xanh là mục tiêu", "hint")
        layout.addWidget(self.target_hint)
        self.effect_actions = QWidget()
        actions = QHBoxLayout(self.effect_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        self.hide_button = QPushButton("Biến mất")
        self.hide_button.setProperty("primary", True)
        self.hide_button.setEnabled(False)
        self.hide_button.clicked.connect(lambda: self.command("vanish"))
        self.reveal_button = QPushButton("Hiện lại")
        self.reveal_button.clicked.connect(lambda: self.command("reveal"))
        self.portal_button = QPushButton("Mở portal")
        self.portal_button.setEnabled(False)
        self.portal_button.clicked.connect(lambda: self.command("portal"))
        self.portal_button.hide()
        actions.addWidget(self.hide_button, 1)
        actions.addWidget(self.portal_button, 1)
        actions.addWidget(self.reveal_button, 1)
        self.effect_actions.hide()
        layout.addWidget(self.effect_actions)
        self.measure_body_button = QPushButton("Đo lại cơ thể")
        self.measure_body_button.setProperty("quiet", True)
        self.measure_body_button.setToolTip("Tháo áo hiện tại và đo lại cổ, vai, thân theo vị trí mới.")
        self.measure_body_button.clicked.connect(lambda: self.command("measure_body"))
        self.measure_body_button.hide()
        layout.addWidget(self.measure_body_button)
        tools = QHBoxLayout()
        self.clean_button = QPushButton("Video cuộc họp")
        self.clean_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarNormalButton))
        self.clean_button.setProperty("quiet", True)
        self.clean_button.setEnabled(False)
        self.clean_button.clicked.connect(self.show_clean_preview)
        tools.addWidget(self.clean_button)
        layout.addLayout(tools)
        self.connection_hint = label("Webcam ảo chưa kết nối", "hint")
        layout.addWidget(self.connection_hint)
        self.performance_hint = label("", "hint")
        layout.addWidget(self.performance_hint)
        self.options_toggle = QPushButton("Thiết lập và kết nối")
        self.options_toggle.setCheckable(True)
        self.options_toggle.setProperty("quiet", True)
        layout.addWidget(self.options_toggle)
        self.options = QTabWidget()
        self.options.hide()
        self.options_toggle.toggled.connect(self.toggle_options)
        layout.addWidget(self.options)
        self.background_details = QWidget()
        background_layout = QVBoxLayout(self.background_details)
        self.options.addTab(self.background_details, "Nền")
        background_layout.addWidget(label("Nền được dùng riêng trong vùng người cần ẩn.", "hint"))
        self.source = QComboBox()
        for text, value in (("Nền ước lượng · nên quét nền sạch trước khi ẩn", "automatic"),
                            ("Chụp phòng trống", "empty"), ("Ảnh có sẵn · cắt giữa, giữ tỉ lệ", "image")):
            self.source.addItem(text, value)
        self.source.setCurrentIndex(self.source.findData(self.settings.background_source))
        background_layout.addWidget(self.source)
        image_row = QHBoxLayout()
        self.path = QLineEdit(self.settings.background_path)
        self.path.setPlaceholderText("Ảnh JPG/PNG trên máy")
        browse = QPushButton("Chọn ảnh")
        browse.clicked.connect(self.browse)
        image_row.addWidget(self.path, 1)
        image_row.addWidget(browse)
        background_layout.addLayout(image_row)
        self.background_button = QPushButton("Tạo / xác nhận lại nền")
        self.background_button.clicked.connect(self.prepare_background)
        background_layout.addWidget(self.background_button)
        background_layout.addWidget(label("Vùng chưa từng được camera nhìn thấy chỉ là ước lượng. Nền phòng trống giữ đồ vật chính xác hơn. Di chuyển camera cần tạo lại nền.", "hint"))
        self.advanced = QWidget()
        form = QFormLayout(self.advanced)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.options.addTab(self.advanced, "Video và cử chỉ")
        self.sensitivity = self.number(.62, .95, self.settings.sensitivity, .01)
        self.normal_seconds = self.number(.2, 10, self.settings.normal_seconds, .1)
        self.naruto_seconds = self.number(.2, 10, self.settings.naruto_seconds, .1)
        self.teleport_seconds = self.number(.2, 10, self.settings.teleport_seconds, .1)
        self.teleport_hold = self.number(.3, 3, self.settings.teleport_hold, .1)
        self.spider_seconds = self.number(.5, 10, self.settings.spider_seconds, .1)
        self.cloak_seconds = self.number(.5, 10, self.settings.cloak_seconds, .1)
        self.void_seconds = self.number(.5, 10, self.settings.void_seconds, .1)
        for title, field in (("Ngưỡng cử chỉ (cao = chặt hơn)", self.sensitivity),
            ("Normal · giây", self.normal_seconds), ("Naruto · giây", self.naruto_seconds),
            ("Teleport · giây", self.teleport_seconds), ("Giữ tư thế Teleport · giây", self.teleport_hold),
            ("Spider Web · giây", self.spider_seconds), ("Áo choàng kéo đi · giây", self.cloak_seconds),
            ("Portal hút vào · giây", self.void_seconds)):
            form.addRow(title, field)
        self.fps = self.number(1, 120, self.settings.fps, 1)
        form.addRow("Giới hạn FPS webcam ảo", self.fps)
        self.resolution = QComboBox()
        for w, h in ((640, 360), (960, 540), (1280, 720)):
            self.resolution.addItem(f"{w} × {h}", f"{w}x{h}")
        resolution_key = f"{self.settings.width}x{self.settings.height}"
        if self.resolution.findData(resolution_key) < 0:
            self.resolution.addItem(f"{self.settings.width} × {self.settings.height}", resolution_key)
        self.resolution.setCurrentIndex(self.resolution.findData(resolution_key))
        form.addRow("Độ phân giải đầu ra", self.resolution)
        self.mirror = QCheckBox("Lật gương cả preview và webcam ảo")
        self.mirror.setChecked(self.settings.mirror)
        form.addRow(self.mirror)
        self.camera_quality = QComboBox()
        self.camera_quality.addItem("HD tự động nếu webcam hỗ trợ", "auto")
        self.camera_quality.addItem("Tương thích · chế độ gốc của webcam", "native")
        self.camera_quality.setCurrentIndex(self.camera_quality.findData(self.settings.camera_quality))
        form.addRow("Chất lượng nguồn", self.camera_quality)
        self.framing = QComboBox()
        self.framing.addItem("Lấp đầy · cắt giữa, giữ tỉ lệ", "cover")
        self.framing.addItem("Giữ toàn bộ · có thể có viền đen", "contain")
        self.framing.setCurrentIndex(self.framing.findData(self.settings.framing))
        form.addRow("Khung hình", self.framing)
        form.addRow(label("Lấp đầy có thể cắt bớt trên/dưới với webcam 4:3. FPS thực tế tùy webcam/ánh sáng; Tương thích có thể mượt hơn. HD sẽ tự trở về chế độ gốc nếu mở thất bại.", "hint"))
        self.reset_identity_button = QPushButton("Quên mốc nhận diện phiên này")
        self.reset_identity_button.clicked.connect(self.reset_identity)
        form.addRow(self.reset_identity_button)
        form.addRow(label("AI tự nhận lại đúng người bằng khuôn mặt. Mốc chỉ ở RAM và bị bỏ khi đóng ứng dụng; không huấn luyện hoặc gửi dữ liệu ra ngoài.", "hint"))
        self.virtual = QComboBox()
        self.virtual.addItem("Tự kết nối nếu có driver", "auto")
        self.virtual.addItem("Bắt buộc webcam ảo", "required")
        self.virtual.addItem("Chỉ preview (OBS Window Capture)", "off")
        self.virtual.setCurrentIndex({None: 0, True: 1, False: 2}[self.settings.virtual_camera])
        form.addRow("Đầu ra", self.virtual)
        form.addRow(label("Đổi camera hoặc hiệu ứng sẽ tự mở lại. Với thiết lập nâng cao, bấm Áp dụng và mở lại. AI sẽ tự nhận lại người đang dùng.", "hint"))
        self.help_details = QWidget()
        help_layout = QVBoxLayout(self.help_details)
        self.options.addTab(self.help_details, "Cuộc họp")
        help_layout.addWidget(label("Trong Meet / Discord, chọn OBS Virtual Camera làm camera. Nếu VanishCam phát trực tiếp, hãy dừng Virtual Camera trong OBS.", "hint"))
        self.copy_camera = QPushButton("Sao chép tên OBS Virtual Camera")
        self.copy_camera.clicked.connect(self.copy_camera_name)
        help_layout.addWidget(self.copy_camera)
        self.status_text = label("Model: chưa tải\nCamera: chưa mở\nWebcam ảo: chưa kết nối", "hint")
        help_layout.addWidget(self.status_text)
        help_layout.addWidget(label("Chỉ dùng cửa sổ Webcam - Preview nếu chọn OBS Window Capture. Bảng điều khiển không nằm trong video gửi đi.", "hint"))
        help_layout.addWidget(label("SPACE tạo nền · V biến mất · R hiện lại · F toàn màn hình · Q/ESC thoát. Teleport dùng cử chỉ; nút Hiện lại vẫn hoạt động.", "hint"))
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        self.setCentralWidget(scroll)
        for combo in body.findChildren(QComboBox):
            # The default combo menu delegate forces ButtonText on Windows,
            # overriding the selected-text color. Use the stylesheet-aware one.
            combo.setItemDelegate(QStyledItemDelegate(combo))
            combo.setMinimumContentsLength(12)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(33)
        self.apply_journey(journey({}, False, False, 0, False))
        self.mode.currentIndexChanged.connect(self.request_restart)
        self.camera.currentIndexChanged.connect(self.request_restart)

    @staticmethod
    def number(lo, hi, value, step):
        field = QDoubleSpinBox()
        field.setRange(lo, hi)
        field.setDecimals(2)
        field.setSingleStep(step)
        field.setValue(value)
        return field

    @staticmethod
    def set_property(widget, name, value):
        if widget.property(name) != value:
            widget.setProperty(name, value)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.updateGeometry()
            widget.update()

    def apply_journey(self, view, progress=None):
        self.journey_title.setText(view.title)
        self.message.setText(view.detail)
        self.set_property(self.message, "tone", view.tone)
        padding = 10 if view.tone in ("warning", "error") else 0
        self.message.setContentsMargins(padding, padding, padding, padding)
        for index, item in enumerate(self.steps):
            self.set_property(item, "current", index == view.step)
        self.busy.setVisible(view.busy)
        if progress is None:
            self.busy.setRange(0, 0)
        else:
            self.busy.setRange(0, 100)
            self.busy.setValue(round(progress * 100))

    def toggle_options(self, opened):
        self.options.setVisible(opened)
        self.options_toggle.setText("Đóng thiết lập" if opened else "Thiết lập và kết nối")
        if opened:
            QTimer.singleShot(0, self.scroll_to_options)
        else:
            self.centralWidget().verticalScrollBar().setValue(0)

    def scroll_to_options(self):
        self.centralWidget().verticalScrollBar().setValue(self.options.y() - 8)

    def settings_changed(self):
        if not self.worker:
            return False
        desired = self.collect()
        fields = ("camera", "mode", "mirror", "fps", "width", "height", "sensitivity",
                  "normal_seconds", "naruto_seconds", "teleport_seconds", "teleport_hold", "spider_seconds",
                  "cloak_seconds", "void_seconds", "virtual_camera", "camera_quality", "framing")
        return any(getattr(desired, name) != getattr(self.worker.settings, name) for name in fields)

    def request_restart(self, *_):
        if self.worker and self.worker.is_alive():
            self.restart_after_stop = True
            self.waiting_for_stop = True
            self.worker.stop()
            self.start.setEnabled(False)

    def show_clean_preview(self):
        available = self.screen().availableGeometry()
        gap = 16
        space = available.right() - self.frameGeometry().right() - gap
        width = max(320, min(self.settings.width, space if space >= 320 else available.width() * 2 // 3))
        height = min(available.height() - 80, round(width * self.settings.height / self.settings.width))
        self.preview.resize(width, height)
        x = min(self.frameGeometry().right() + gap, available.right() - width)
        self.preview.move(max(available.left(), x), max(available.top(), self.frameGeometry().top()))
        self.preview.show()

    def copy_camera_name(self):
        QApplication.clipboard().setText("OBS Virtual Camera")
        self.copy_camera.setText("Đã sao chép · OBS Virtual Camera")

    def collect(self):
        width, height = map(int, self.resolution.currentData().split("x"))
        return replace(self.settings, camera=self.camera.currentData(), mode=self.mode.currentData(),
            background_source=self.source.currentData(), background_path=self.path.text(), mirror=self.mirror.isChecked(),
            width=width, height=height, fps=self.fps.value(), sensitivity=self.sensitivity.value(),
            normal_seconds=self.normal_seconds.value(), naruto_seconds=self.naruto_seconds.value(),
            teleport_seconds=self.teleport_seconds.value(), teleport_hold=self.teleport_hold.value(),
            spider_seconds=self.spider_seconds.value(),
            cloak_seconds=self.cloak_seconds.value(), void_seconds=self.void_seconds.value(),
            camera_quality=self.camera_quality.currentData(), framing=self.framing.currentData(),
            virtual_camera={"auto": None, "required": True, "off": False}[self.virtual.currentData()]).validate()

    def persist(self):
        self.settings = self.collect()
        try:
            save_settings(self.settings)
        except OSError:
            self.message.setText("Không lưu được thiết lập. Kiểm tra quyền ghi thư mục LocalAppData.")

    def toggle_camera(self):
        if self.worker and self.worker.is_alive():
            self.restart_after_stop = self.settings_changed()
            self.waiting_for_stop = True
            self.worker.stop()
            self.start.setEnabled(False)
            self.start.setText("Đang dừng camera…")
            return
        try:
            # A saved empty image choice must not trap the next launch at setup.
            # Opening the camera starts the advertised automatic background path.
            if self.source.currentData() == "image" and not self.path.text().strip():
                self.source.setCurrentIndex(self.source.findData("automatic"))
            self.persist()
        except ValueError as error:
            self.message.setText(str(error))
            return
        self.worker = DesktopWorker(self.settings, self.args, identity_memory=self.identity_memory,
                                    background_memory=self.background_memory)
        self.last_frame = 0
        self.waiting_for_stop = False
        self.selector.frame = self.preview.frame = None
        self.selector.update()
        self.preview.update()
        self.worker.start()
        self.start.setEnabled(True)
        self.set_property(self.start, "primary", False)
        self.start.setText("Dừng camera")
        self.apply_journey(journey({}, True, False, 0, False))
        available = self.screen().availableGeometry()
        if available.width() >= self.width() + 360:
            self.show_clean_preview()
        if getattr(self.args, "fullscreen", False):
            self.preview.showFullScreen()

    def command(self, name, value=None):
        if self.worker and self.worker.is_alive():
            accepted = self.worker.command(name, value)
            if not accepted:
                self.message.setText("Đang xử lý thao tác trước. Thử lại sau giây lát.")
            return bool(accepted)
        return False

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh nền trên máy", "", "Ảnh (*.jpg *.jpeg *.png *.bmp)")
        if path:
            self.path.setText(path)
            self.source.setCurrentIndex(self.source.findData("image"))

    def prepare_background(self):
        self.command("background", (self.source.currentData(), self.path.text()))

    def use_automatic_background(self):
        self.source.setCurrentIndex(self.source.findData("automatic"))
        self.prepare_background()

    def reset_identity(self):
        if self.worker and self.worker.is_alive():
            self.command("reset_identity")
        else:
            self.identity_memory.clear()

    def shortcut(self, key):
        mode = self.worker.settings.mode if self.worker else self.mode.currentData()
        if key in (Qt.Key.Key_Q, Qt.Key.Key_Escape):
            self.close()
        elif key == Qt.Key.Key_F:
            self.preview.showNormal() if self.preview.isFullScreen() else self.preview.showFullScreen()
        elif key == Qt.Key.Key_Space:
            self.prepare_background()
        elif key == Qt.Key.Key_R and mode != "teleport":
            self.command("reveal")
        elif key == Qt.Key.Key_V and mode != "teleport":
            self.command("vanish")
        elif key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5, Qt.Key.Key_6):
            if not self.worker or not self.worker.is_alive():
                self.mode.setCurrentIndex({Qt.Key.Key_1: 0, Qt.Key.Key_2: 1, Qt.Key.Key_3: 2,
                                           Qt.Key.Key_4: 3, Qt.Key.Key_5: 4, Qt.Key.Key_6: 4}[key])

    def keyPressEvent(self, event):
        self.shortcut(event.key())

    def poll(self):
        if not self.worker:
            return
        item = self.worker.preview.get()
        status = self.worker.status.get() or {}
        self.selector.auto_acquiring = bool(status.get("auto_tracking_armed", True)) and status.get("tracking") not in ("LOST", "UNCERTAIN")
        show_output = status.get("phase") in ("vanishing", "vanished", "appearing")
        self.selector.selector = not show_output
        self.selector.selection_allowed = False
        self.view_heading.setText("Video cuộc họp" if show_output else "Theo dõi người")
        self.target_hint.setText("Đây là video cuộc họp · AI vẫn tự theo dõi ở camera gốc." if show_output
                                else "AI tự xác minh người · khung xanh là mục tiêu · không cần nhấp chọn.")
        if self.worker.settings.mode == "mystic" and status.get("can_hide"):
            shoulders = "Đã đo cổ, vai và thân" if status.get("body_fit_ready") else "Portal sẵn sàng · Đang đo áo"
            self.target_hint.setText(f"{shoulders} · Thấy {status.get('hands_seen', 0)} bàn tay của bạn")
        elif self.worker.settings.mode == "mystic" and status.get("body_fit_ready") is False:
            self.target_hint.setText("Đo theo hình camera · Hạ tay, để rõ cổ, hai vai và phần ngực.")
        if status.get("room_scanning"):
            self.view_heading.setText("Lấy nền phía sau bạn")
            self.target_hint.setText("Vùng vàng còn thiếu nền. Dịch người để camera nhìn thấy vùng đó.")
        stale = False
        if item is not None and self.worker.is_alive():
            import time
            if time.perf_counter() - item[0].completed_at > .75:
                import numpy as np
                self.preview.set_frame(np.zeros_like(item[0].image), item[0].frame_id)
                self.selector.frame = None
                self.selector.update()
                stale = True
        if item is not None and not stale and (item[0].frame_id != self.last_frame or show_output != self.showing_output):
            output, raw, people, selected = item
            self.preview.set_frame(output.image, output.frame_id)
            self.selector.set_frame(output.image if show_output else raw, output.frame_id, people, selected)
            self.last_frame = output.frame_id
            self.showing_output = show_output
        running = self.worker.is_alive()
        needs_background = (self.worker.is_alive() and not status.get("error")
                            and status.get("background_ready") is False)
        self.automatic_background.setVisible(needs_background and not status.get("calibrating"))
        self.automatic_background.setEnabled(needs_background and not status.get("calibrating"))
        scanning = bool(status.get("room_scanning"))
        self.scan_room_button.setVisible(running and bool(status.get("background_ready")))
        self.scan_room_button.setEnabled(not stale and (scanning or status.get("tracking") == "LOCKED"))
        self.scan_room_button.setText("Dừng quét nền" if scanning else
                                     "Quét lại nền sạch" if status.get("background_scanned") else
                                     "Quét nền sạch · vẫn ở trong hình")
        selected = item is not None and item[3] is not None
        mode = self.worker.settings.mode
        view = journey(status, running, item is not None, len(item[2]) if item else 0, selected, mode)
        if stale:
            view = Journey(0, "Video tạm gián đoạn", status.get("message") or "Chờ camera trả hình mới hoặc kết nối lại.", "warning")
        if self.waiting_for_stop or self.closing:
            view = Journey(0, "Đang giải phóng camera", "Đợi hoàn tất trước khi mở lại…", busy=True)
        progress = status.get("room_scan_progress") if scanning else status.get("effect_progress")
        if progress is None and mode == "teleport":
            progress = status.get("teleport_hold_progress")
        self.apply_journey(view, progress)
        self.effect_actions.setVisible(selected or status.get("phase") in ("vanishing", "vanished", "appearing"))
        self.measure_body_button.setVisible(mode == "mystic" and running and status.get("background_ready") is True)
        self.measure_body_button.setEnabled(not stale and status.get("tracking") == "LOCKED")
        self.clean_button.setEnabled(item is not None and not stale)
        self.set_property(self.reveal_button, "primary", status.get("phase") == "vanished")
        self.hide_button.setText({"vanishing": "Đang biến mất…", "vanished": "Đã biến mất", "appearing": "Đang hiện lại…"}.get(status.get("phase"), "Biến mất"))
        magic_waiting = mode == "mystic" and status.get("magic_stage") in ("cloaked", "drawing")
        self.portal_button.setVisible(mode == 'mystic')
        self.portal_button.setEnabled(mode == 'mystic' and not stale and bool(status.get('can_hide'))
                                      and (status.get('phase')=='ready' or magic_waiting) and running)
        if mode == "mystic":
            if status.get("phase") == "ready":
                self.hide_button.setText("Đang đo áo…" if status.get("body_fit_ready") is False else "Gọi áo choàng")
            elif magic_waiting:
                self.hide_button.setText("Đã gọi áo" if status.get('magic_has_cloak',True) else "Gọi áo choàng")
            self.hide_button.setEnabled(not stale and running and status.get('phase')=='ready' and
                bool(status.get('can_summon_cloak',status.get('can_hide') and status.get('body_fit_ready') is not False)))
        else:
            self.hide_button.setEnabled(not stale and bool(status.get("can_hide")) and
                                        status.get("phase") == "ready" and running)
        report = status.get("diagnostics", {})
        backend = status.get("backend", "CPU")
        backend_label = "GPU" if isinstance(backend, str) and backend.startswith("GPU") else "CPU"
        self.performance_hint.setText(f"Camera {report.get('capture_fps', 0)} FPS · Video {report.get('processed_fps', 0)} FPS · AI {backend_label}")
        if mode == "mystic" and status.get("cloak_renderer"):
            self.performance_hint.setText(self.performance_hint.text()+
                (" · Áo 3D GPU" if status['cloak_renderer'].startswith('3D') else " · Áo 2D dự phòng"))
        latency = report.get("read_to_output", {}).get("p95_ms", 0)
        self.status_text.setText(f"Model: {status.get('model', '')}\nCamera gốc: {status.get('capture_resolution', 'đang mở')} · {status.get('capture_backend', '')}\nOutput: {status.get('resolution', '')} · {report.get('processed_fps', 0)} FPS xử lý\n"
            f"Tracking: {status.get('tracking', '')} · Nền: {status.get('background', 'đang chuẩn bị')}\n"
            f"Webcam ảo: {status.get('virtual', '')}\np95 đọc → output: {latency} ms · RAM: {report.get('rss_mb', 0)} MB")
        virtual = status.get("virtual", "")
        if not running or stale or status.get("error"):
            self.connection_hint.setText("Video cuộc họp đã dừng" if item is not None else "Webcam ảo chưa kết nối")
        elif virtual.startswith("Đang phát:"):
            self.connection_hint.setText("Sẵn sàng cho cuộc họp · OBS Virtual Camera")
        elif virtual.startswith("Chỉ preview"):
            self.connection_hint.setText("Chỉ xem trước · mở mục Cuộc họp để kết nối")
        else:
            self.connection_hint.setText("Webcam ảo · " + (virtual or "chưa kết nối"))
        if running and not self.waiting_for_stop and not self.closing:
            self.start.setText("Áp dụng và mở lại" if self.settings_changed() else "Dừng camera")
            self.set_property(self.start, "primary", False)
        if not self.worker.is_alive():
            if self.restart_after_stop and not self.closing:
                self.restart_after_stop = False
                self.toggle_camera()
                return
            self.waiting_for_stop = False
            self.start.setEnabled(True)
            self.start.setText("Mở / kết nối lại camera")
            self.set_property(self.start, "primary", True)
            self.hide_button.setEnabled(False)
            if self.closing:
                self.close()

    def closeEvent(self, event):
        if self.worker and self.worker.is_alive():
            self.closing = True
            self.worker.stop()
            self.message.setText("Đang giải phóng camera và model…")
            event.ignore()
            return
        try:
            self.persist()
        except ValueError:
            pass  # A malformed editor value must not throw through Qt's native close callback.
        self.preview.hide()
        self.identity_memory.clear()
        self.timer.stop()
        event.accept()


def configure_app(app):
    # Qt's offscreen platform on Windows has no font discovery. Use OS fonts,
    # without copying or redistributing proprietary font files.
    if sys.platform == "win32" and "Segoe UI" not in QFontDatabase.families():
        font_dir = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
        for name in ("segoeui.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(os.path.join(font_dir, name))
    app.setStyle("Fusion")
    # A Windows dark system palette must not leak into light popup menus.
    # Stylesheets on QWidget text alone leave native combo views dark underneath.
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, CANVAS), (QPalette.ColorRole.Base, SURFACE),
                        (QPalette.ColorRole.AlternateBase, CANVAS), (QPalette.ColorRole.Text, INK),
                        (QPalette.ColorRole.WindowText, INK), (QPalette.ColorRole.Button, SURFACE),
                        (QPalette.ColorRole.ButtonText, INK), (QPalette.ColorRole.Highlight, ACCENT),
                        (QPalette.ColorRole.HighlightedText, "#F3F6F0"),
                        (QPalette.ColorRole.ToolTipBase, CANVAS), (QPalette.ColorRole.ToolTipText, INK),
                        (QPalette.ColorRole.PlaceholderText, MUTED)):
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#88928B"))
    app.setPalette(palette)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE)


def run_desktop(args):
    app = QApplication.instance() or QApplication(sys.argv)
    configure_app(app)
    preferences = load_settings()
    tokens = sys.argv[1:]
    for flag, name in (("--camera", "camera"), ("--width", "width"), ("--height", "height"), ("--fps", "fps")):
        if any(t == flag or t.startswith(flag + "=") for t in tokens):
            setattr(preferences, name, getattr(args, name))
    if args.mode:
        preferences.mode = args.mode
    if args.no_mirror:
        preferences.mirror = False
    if args.virtual_camera is not None:
        preferences.virtual_camera = args.virtual_camera
    preferences.validate()
    window = ControlPanel(args, preferences)
    window.show()
    return app.exec()


def self_test(args):
    """Exercise the packaged Qt plugin, fonts and controls without hardware or settings writes."""
    app = QApplication.instance() or QApplication([])
    configure_app(app)
    window = ControlPanel(args, Settings(), camera_list=[(0, "UI self-test")])
    assert window.collect() == Settings(), "Controls must preserve exact default settings"
    assert window.worker is None and not window.hide_button.isEnabled()
    window.persist = lambda: None
    window.show()
    QTimer.singleShot(100, window.close)
    result = app.exec()
    print("[VanishCam] Desktop UI self-test passed; no camera opened or preferences written.")
    return result
