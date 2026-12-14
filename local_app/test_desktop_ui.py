"""Offscreen Qt interaction tests; never opens a camera or writes user preferences."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import numpy as np

from PySide6.QtCore import Qt, QPoint, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor, QPalette

from local_app.ui import ControlPanel, VideoView, configure_app
from local_app.settings import Settings
from local_app.test_video_output import arguments


class DesktopUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        configure_app(cls.app)

    def panel(self):
        with patch("local_app.ui.camera_choices", return_value=[(0, "USB camera")]):
            return ControlPanel(arguments(), Settings())

    def test_doctor_strange_has_one_mode_and_staged_manual_action(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        values = [panel.mode.itemData(i) for i in range(panel.mode.count())]
        self.assertIn("mystic", values)
        self.assertNotIn("cloak", values)
        self.assertNotIn("void", values)
        panel.mode.setCurrentIndex(panel.mode.findData("mystic"))
        worker = Mock()
        worker.settings = Settings(mode="mystic")
        worker.is_alive.return_value = True
        frame = np.full((180, 320, 3), 80, np.uint8)
        worker.preview.get.return_value = (OutputFrame(1, 0, time.perf_counter(), frame), frame, [], None)
        worker.status.get.return_value = {"can_hide": True, "phase": "vanishing", "magic_stage": "cloaked",
                                         "background_ready": True, "tracking": "LOCKED"}
        panel.worker = worker
        panel.poll()
        self.assertTrue(panel.portal_button.isEnabled())
        self.assertFalse(panel.hide_button.isEnabled())
        worker.status.get.return_value["magic_stage"] = "portal"
        panel.poll()
        self.assertFalse(panel.hide_button.isEnabled())
        self.assertFalse(panel.portal_button.isEnabled())
        self.close_panel(panel)

    def test_doctor_strange_waits_for_measurement_and_offers_remeasurement(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        panel.mode.setCurrentIndex(panel.mode.findData("mystic"))
        worker = Mock()
        worker.settings = Settings(mode="mystic")
        worker.is_alive.return_value = True
        frame = np.full((180, 320, 3), 80, np.uint8)
        worker.preview.get.return_value = (OutputFrame(1, 0, time.perf_counter(), frame), frame, [], object())
        status = {"can_hide": True, "can_summon_cloak": False, "phase": "ready", "body_fit_ready": False,
                  "body_fit_progress": .5, "body_fit_hint": "Giữ yên để đo.",
                  "background_ready": True, "tracking": "LOCKED"}
        worker.status.get.return_value = status
        panel.worker = worker
        panel.poll()
        self.assertIn("50%", panel.journey_title.text())
        self.assertIn("đo áo", panel.hide_button.text())
        self.assertFalse(panel.hide_button.isEnabled())
        self.assertTrue(panel.portal_button.isEnabled())
        panel.portal_button.click()
        worker.command.assert_called_with("portal", None)
        status.update(body_fit_ready=True, body_fit_progress=1., can_hide=True,can_summon_cloak=True)
        panel.poll()
        self.assertEqual(panel.hide_button.text(), "Gọi áo choàng")
        self.assertTrue(panel.hide_button.isEnabled())
        panel.measure_body_button.click()
        worker.command.assert_called_with("measure_body", None)
        self.close_panel(panel)

    def test_dropdown_is_legible_after_windows_dark_palette(self):
        dark = QPalette()
        dark.setColor(QPalette.ColorRole.Base, QColor("#202020"))
        dark.setColor(QPalette.ColorRole.Text, QColor("#EEEEEE"))
        self.app.setPalette(dark)
        configure_app(self.app)
        panel = self.panel()
        panel.show()
        panel.mode.showPopup()
        self.app.processEvents()
        palette = panel.mode.view().palette()
        self.assertGreater(palette.color(QPalette.ColorRole.Base).lightness(), 210)
        self.assertLess(palette.color(QPalette.ColorRole.Text).lightness(), 80)
        self.assertGreater(palette.color(QPalette.ColorRole.HighlightedText).lightness(), 210)
        # Check the actual pixels too: Qt's default combo menu delegate can use
        # ButtonText for a selected row even when HighlightedText is correct.
        row = panel.mode.view().visualRect(panel.mode.model().index(0, 0))
        rendered = panel.mode.view().viewport().grab().toImage()
        text_area = row.adjusted(8, 4, -8, -4)
        light_pixels = sum(
            rendered.pixelColor(x, y).lightness() > 210
            for y in range(text_area.top(), text_area.bottom() + 1)
            for x in range(text_area.left(), min(text_area.right(), text_area.left() + 125) + 1)
        )
        self.assertGreater(light_pixels, 10, "Selected dropdown text must be light on green")
        panel.mode.hidePopup()
        self.close_panel(panel)

    def close_panel(self, panel):
        panel.worker = None
        with patch("local_app.ui.save_settings"):
            panel.close()

    def test_forget_session_owner_also_works_while_camera_is_stopped(self):
        panel = self.panel()
        panel.identity_memory.owner = np.float32([1, 0, 0])
        panel.reset_identity_button.click()
        self.assertIsNone(panel.identity_memory.owner)
        self.close_panel(panel)

    def test_click_mapping_ignores_letterbox_and_scales_correctly(self):
        view = VideoView()
        view.resize(400, 300)
        view.set_frame(np.zeros((100, 200, 3), np.uint8), 7)
        hits = []
        view.clicked.connect(lambda *args: hits.append(args))
        view.show()
        self.app.processEvents()
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
        self.assertEqual(hits, [])
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=view.rect().center())
        self.assertEqual(hits[0][0], 7)
        self.assertLessEqual(abs(hits[0][1] - 100), 1)
        self.assertLessEqual(abs(hits[0][2] - 50), 1)
        view.hide()

    def test_clean_view_never_draws_selector_boxes(self):
        view = VideoView(selector=False)
        view.resize(320, 180)
        frame = np.full((180, 320, 3), (11, 70, 200), np.uint8)
        view.set_frame(frame, 1, [SimpleNamespace(box=(20, 20, 100, 100))])
        view.show()
        self.app.processEvents()
        image = view.grab().toImage()
        color = image.pixelColor(20, 20)
        self.assertEqual((color.red(), color.green(), color.blue()), (200, 70, 11))
        np.testing.assert_array_equal(frame[20, 20], (11, 70, 200))
        view.hide()

    def test_click_in_clean_preview_does_not_request_identity_confirmation(self):
        panel = self.panel()
        worker = Mock()
        worker.is_alive.return_value = True
        panel.worker = worker
        panel.preview.set_frame(np.zeros((180, 320, 3), np.uint8), 42)
        panel.preview.resize(640, 360)
        panel.preview.show()
        self.app.processEvents()
        QTest.mouseClick(panel.preview, Qt.MouseButton.LeftButton, pos=QPoint(320, 180))
        worker.command.assert_not_called()
        self.close_panel(panel)

    def test_single_person_flow_has_no_selection_button_or_selection_command(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        worker = Mock()
        worker.is_alive.return_value = True
        frame = np.zeros((180, 320, 3), np.uint8)
        person = SimpleNamespace(box=(20, 20, 100, 160))
        worker.preview.get.return_value = (OutputFrame(7, time.perf_counter(), time.perf_counter(), frame), frame, [person], None)
        worker.status.get.return_value = {"background_ready": True, "calibrating": False,
            "tracking": "UNSELECTED", "phase": "ready"}
        panel.worker = worker
        panel.poll()
        self.assertFalse(hasattr(panel, "select_person"))
        self.assertIn("AI đang nhận", panel.journey_title.text())
        worker.command.assert_not_called()
        self.close_panel(panel)

    def test_missing_background_offers_automatic_recovery_without_scrolling(self):
        panel = self.panel()
        panel.resize(500, 800)
        panel.source.setCurrentIndex(panel.source.findData("image"))
        panel.show()
        worker = Mock()
        worker.is_alive.return_value = True
        worker.preview.get.return_value = None
        worker.status.get.return_value = {"background_ready": False, "calibrating": False,
            "message": "Chưa chọn ảnh nền", "tracking": "UNSELECTED"}
        panel.worker = worker
        panel.poll()
        self.app.processEvents()
        self.assertTrue(panel.automatic_background.isEnabled())
        viewport = panel.centralWidget().viewport()
        point = panel.automatic_background.mapTo(viewport, panel.automatic_background.rect().center())
        self.assertTrue(viewport.rect().contains(point))
        panel.automatic_background.click()
        worker.command.assert_called_once_with("background", ("automatic", ""))
        self.assertEqual(panel.source.currentData(), "automatic")
        self.close_panel(panel)

    def test_room_scan_shows_measured_progress_and_can_be_cancelled(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        worker = Mock(); worker.settings = Settings(); worker.is_alive.return_value = True
        frame = np.full((180,320,3),80,np.uint8)
        worker.preview.get.return_value = (OutputFrame(1,0,time.perf_counter(),frame),frame,[],object())
        status = dict(background_ready=True,tracking='LOCKED',can_hide=False,phase='ready',
                      room_scanning=True,room_scan_progress=.37,room_scan_hint='Dịch sang trái.')
        worker.status.get.return_value = status; panel.worker = worker
        panel.poll()
        self.assertIn('37%',panel.journey_title.text())
        self.assertEqual(panel.busy.value(),37)
        self.assertFalse(panel.hide_button.isEnabled())
        self.assertEqual(panel.scan_room_button.text(),'Dừng quét nền')
        panel.scan_room_button.click()
        worker.command.assert_called_with('scan_room',None)
        status.update(room_scanning=False,background_scanned=True,background_covers_owner=False)
        panel.poll()
        self.assertIn('vùng nền',panel.journey_title.text())
        self.close_panel(panel)

    def test_actions_and_teleport_shortcuts(self):
        panel = self.panel()
        worker = Mock()
        worker.settings = Settings(mode="teleport")
        worker.is_alive.return_value = True
        panel.worker = worker
        panel.shortcut(Qt.Key.Key_V)
        panel.shortcut(Qt.Key.Key_R)
        worker.command.assert_not_called()
        panel.reveal_button.click()
        worker.command.assert_called_once_with("reveal", None)
        worker.command.reset_mock()
        worker.settings.mode = "normal"
        panel.shortcut(Qt.Key.Key_V)
        worker.command.assert_called_once_with("vanish", None)
        self.close_panel(panel)

    def test_spider_mode_duration_and_shortcuts_are_available_without_new_setup(self):
        panel = self.panel()
        panel.shortcut(Qt.Key.Key_4)
        panel.spider_seconds.setValue(2.6)
        self.assertEqual(panel.collect().mode, "spider")
        self.assertEqual(panel.collect().spider_seconds, 2.6)
        worker = Mock()
        worker.settings = Settings(mode="spider")
        worker.is_alive.return_value = True
        panel.worker = worker
        panel.shortcut(Qt.Key.Key_V)
        panel.shortcut(Qt.Key.Key_R)
        self.assertEqual([call.args[0] for call in worker.command.call_args_list], ["vanish", "reveal"])
        self.close_panel(panel)

    def test_panel_starts_idle_and_does_not_open_hardware(self):
        with patch("local_app.ui.DesktopWorker") as worker:
            panel = self.panel()
            self.assertIsNone(panel.worker)
            self.assertFalse(panel.hide_button.isEnabled())
            worker.assert_not_called()
            self.assertFalse(panel.options.isVisible())
            self.close_panel(panel)

    def test_empty_saved_image_choice_starts_with_automatic_background(self):
        panel = self.panel()
        panel.source.setCurrentIndex(panel.source.findData("image"))
        worker = Mock()
        worker.settings = Settings()
        with patch("local_app.ui.save_settings"), patch("local_app.ui.DesktopWorker", return_value=worker) as factory:
            panel.toggle_camera()
        self.assertEqual(factory.call_args.args[0].background_source, "automatic")
        self.assertEqual(panel.source.currentData(), "automatic")
        self.close_panel(panel)

    def test_effect_change_restarts_once_and_keeps_stop_available(self):
        panel = self.panel()
        old = Mock()
        old.settings = Settings()
        old.is_alive.return_value = True
        old.preview.get.return_value = None
        old.status.get.return_value = {}
        panel.worker = old
        panel.mode.setCurrentIndex(panel.mode.findData("naruto"))
        old.stop.assert_called_once()
        self.assertFalse(panel.start.isEnabled())
        old.is_alive.return_value = False
        new = Mock()
        new.settings = Settings(mode="naruto")
        new.is_alive.return_value = True
        with patch("local_app.ui.save_settings"), patch("local_app.ui.DesktopWorker", return_value=new) as factory:
            panel.poll()
        factory.assert_called_once()
        self.assertEqual(factory.call_args.args[0].mode, "naruto")
        self.assertTrue(panel.start.isEnabled(), "The restarted camera must still be stoppable")
        self.assertIs(panel.worker, new)
        self.close_panel(panel)

    def test_preview_is_placed_beside_controls_when_space_is_available(self):
        panel = self.panel()
        panel.resize(460, 700)
        panel.move(16, 16)
        panel.show()
        self.app.processEvents()
        screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1440, 900))
        with patch.object(panel, "screen", return_value=screen):
            panel.show_clean_preview()
        self.app.processEvents()
        self.assertFalse(panel.frameGeometry().intersects(panel.preview.frameGeometry()))
        self.close_panel(panel)

    def test_main_action_fits_without_opening_settings(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        panel.resize(440, 700)
        panel.show()
        frame = np.zeros((180, 320, 3), np.uint8)
        a = SimpleNamespace(box=(20, 20, 100, 160))
        worker = Mock()
        worker.settings = Settings()
        worker.is_alive.return_value = True
        worker.preview.get.return_value = (OutputFrame(7, time.perf_counter(), time.perf_counter(), frame), frame, [a], a)
        worker.status.get.return_value = {"background_ready": True, "tracking": "LOCKED", "can_hide": True, "phase": "ready"}
        panel.worker = worker
        panel.poll()
        self.app.processEvents()
        viewport = panel.centralWidget().viewport()
        point = panel.hide_button.mapTo(viewport, panel.hide_button.rect().center())
        self.assertTrue(viewport.rect().contains(point), "The main effect action must not require scrolling")
        self.assertTrue(panel.hide_button.isEnabled())
        self.assertFalse(panel.options.isVisible())
        self.close_panel(panel)

    def test_disappearance_shows_the_real_output_inside_the_panel(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        raw = np.full((180, 320, 3), 180, np.uint8)
        clean = np.full_like(raw, 30)
        a = SimpleNamespace(box=(20, 20, 100, 160))
        worker = Mock()
        worker.settings = Settings()
        worker.is_alive.return_value = True
        worker.preview.get.return_value = (OutputFrame(7, time.perf_counter(), time.perf_counter(), clean), raw, [a], a)
        worker.status.get.return_value = {"background_ready": True, "tracking": "LOCKED", "can_hide": True, "phase": "vanished"}
        panel.worker = worker
        panel.poll()
        self.assertIs(panel.selector.frame, clean, "Do not show the raw person under a vanished-state heading")
        self.assertIs(panel.preview.frame, clean)
        self.assertFalse(panel.selector.selector)
        self.assertFalse(panel.selector.selection_allowed)
        self.assertEqual(panel.view_heading.text(), "Video cuộc họp")
        panel.reveal_button.click()
        worker.command.assert_called_once_with("reveal", None)
        self.close_panel(panel)

    def test_settings_and_background_commands(self):
        panel = self.panel()
        panel.mode.setCurrentIndex(panel.mode.findData("naruto"))
        panel.source.setCurrentIndex(panel.source.findData("image"))
        panel.path.setText("C:/ảnh/phòng.png")
        panel.camera_quality.setCurrentIndex(panel.camera_quality.findData("native"))
        panel.framing.setCurrentIndex(panel.framing.findData("contain"))
        settings = panel.collect()
        self.assertEqual((settings.width, settings.height), (960, 540))
        self.assertEqual(settings.naruto_seconds, 1.45)
        self.assertEqual(settings.mode, "naruto")
        self.assertEqual(settings.background_path, "C:/ảnh/phòng.png")
        self.assertEqual((settings.camera_quality, settings.framing), ("native", "contain"))
        worker = Mock()
        worker.is_alive.return_value = True
        panel.worker = worker
        panel.prepare_background()
        worker.command.assert_called_once_with("background", ("image", "C:/ảnh/phòng.png"))
        self.close_panel(panel)

    def test_panel_has_no_horizontal_overflow_at_minimum_width(self):
        panel = self.panel()
        panel.resize(440, 700)
        panel.show()
        panel.options_toggle.setChecked(True)
        panel.options.setCurrentWidget(panel.advanced)
        self.app.processEvents()
        self.assertEqual(panel.centralWidget().horizontalScrollBar().maximum(), 0)
        self.close_panel(panel)

    def test_startup_error_is_visible_without_scrolling(self):
        panel = self.panel()
        panel.resize(500, 800)
        panel.show()
        worker = Mock()
        worker.is_alive.return_value = False
        worker.preview.get.return_value = None
        worker.status.get.return_value = {"message": "Không mở được camera. Kiểm tra quyền Windows.", "error": True}
        panel.worker = worker
        panel.poll()
        self.app.processEvents()
        viewport = panel.centralWidget().viewport()
        point = panel.message.mapTo(viewport, panel.message.rect().center())
        self.assertTrue(viewport.rect().contains(point), "Camera error is hidden below the fold")
        self.close_panel(panel)

    def test_stalled_video_goes_black_without_hiding_the_error_message(self):
        import time
        from local_app.pipeline import OutputFrame
        panel = self.panel()
        worker = Mock()
        worker.is_alive.return_value = True
        frame = np.full((180, 320, 3), 180, np.uint8)
        worker.preview.get.return_value = (OutputFrame(5, 0, time.perf_counter() - 2, frame), frame, [], None)
        worker.status.get.return_value = {"message": "Camera lỗi; kiểm tra cáp", "can_hide": True, "phase": "ready"}
        panel.worker = worker
        panel.poll()
        self.assertTrue((panel.preview.frame == 0).all())
        self.assertFalse(panel.hide_button.isEnabled())
        self.assertIn("Camera lỗi", panel.message.text())
        self.close_panel(panel)


if __name__ == "__main__":
    unittest.main()
