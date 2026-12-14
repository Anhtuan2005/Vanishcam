"""User-facing journey derived from runtime facts, independent of Qt and hardware."""
from dataclasses import dataclass


GESTURE_HELP = {
    "normal": "Giơ ngón cái hoặc mở lòng bàn tay. Bạn cũng có thể bấm Biến mất.",
    "naruto": "Chắp hai bàn tay trước camera, để thấy cả hai tay. Hoặc bấm Biến mất.",
    "teleport": "Giữ hai ngón tay sát trán để biến mất. Hạ tay và lặp lại để hiện lại.",
    "spider": "Mở ngón trỏ và ngón út, co hai ngón giữa như bắn tơ; giữ một chút. Hoặc bấm Biến mất.",
    "mystic": "Vẽ vòng tròn để mở portal, kể cả khi chưa có áo. Đập hai tay để gọi áo; khi mặc áo có thể hất tay trái/phải để kéo đi.",
}


@dataclass(frozen=True)
class Journey:
    step: int
    title: str
    detail: str
    tone: str = "neutral"
    busy: bool = False


def journey(status, running, has_frame, people_count, selected, mode="normal"):
    if status.get("error"):
        return Journey(0, "Cần kết nối lại", status.get("message", "Kiểm tra camera rồi thử lại."), "error")
    if not running:
        return Journey(0, "Mở camera để bắt đầu", "AI tạo nền và tự theo dõi người rõ mặt gần camera. Sau đó dùng cử chỉ để biến mất.")
    if not has_frame:
        return Journey(0, "Đang chuẩn bị camera", status.get("message", "Đang tải model trên máy…"), busy=True)
    if status.get("calibrating"):
        return Journey(0, "Đang tạo nền cho căn phòng", "Bạn cứ ngồi trong hình. Lần chuẩn bị này có thể mất vài giây.", busy=True)
    if status.get("room_scanning"):
        progress = round((status.get("room_scan_progress") or 0)*100)
        return Journey(0, f"Quét nền thật · {progress}%", status.get("room_scan_hint") or
                       "Dịch sang trái, giữ một giây; rồi sang phải. Không cần ra khỏi hình.", busy=True)
    if not status.get("background_ready"):
        return Journey(0, "Cần chuẩn bị nền", status.get("message", "Dùng nền tự tạo hoặc chọn một nguồn nền khác trong Thiết lập."), "warning")
    phase = status.get("phase", "ready")
    if (status.get("background_scanned") and status.get("tracking") == "LOCKED"
            and status.get("background_covers_owner") is False):
        return Journey(0, "Trở về vùng nền đã quét", "Vị trí này còn thiếu nền thật. Trở về chỗ ban đầu hoặc bấm Quét lại nền sạch.", "warning")
    if (mode == "teleport" and status.get("can_hide") and phase in ("ready", "vanished")
            and status.get("teleport_hold_progress") is not None):
        progress = round(status["teleport_hold_progress"]*100)
        action = "hiện lại" if phase == "vanished" else "biến mất"
        return Journey(2, f"Giữ cử chỉ để {action} · {progress}%",
                       status.get("gesture_hint") or "Giữ hai ngón sát trán thêm một chút.", "success", True)
    if (mode == "mystic" and phase == "ready" and status.get("tracking") == "LOCKED"
            and status.get("body_fit_ready") is False):
        progress = round(status.get("body_fit_progress", 0)*100)
        return Journey(1, f"Portal sẵn sàng · Đang đo áo {progress}%",
                       "Vẽ vòng tròn để mở portal ngay. Để gọi áo, hạ tay và giữ rõ cổ, vai khoảng 1–2 giây.")
    if mode == "mystic" and phase == "vanishing":
        stage = status.get("magic_stage")
        title, detail, busy = {
            "summoning": ("Áo choàng đang bay đến", "Áo choàng sẽ gắn lên vai bạn.", True),
            "cloaked": ("Áo choàng đã sẵn sàng", "Xoay tay vẽ một vòng tròn để portal hút vào. Hoặc hất tay trái/phải để áo choàng kéo đi.", False),
            "drawing": ("Đang vẽ portal", "Tiếp tục xoay tay đủ một vòng. Portal được ưu tiên khi bạn đang vẽ.", False),
            "portal": ("Portal đang hút bạn vào", "Phía bên kia là hố đen. Bấm Hiện lại để bắt đầu lại.", True),
            "escaping": ("Áo choàng đang kéo bạn đi", "Hướng kéo theo cú hất tay của bạn.", True),
        }.get(stage, ("Đang gọi áo choàng", "Để rõ hai tay trong hình.", True))
        if stage in ("cloaked", "drawing") and status.get("gesture_hint"):
            hint = status["gesture_hint"]
            if stage == "drawing" or status.get("hands_seen") == 0:
                detail = hint
        return Journey(2, title, detail, "success", busy)
    if phase in ("vanishing", "appearing"):
        if mode == "spider":
            return Journey(2, "Đang bắn tơ…", "Tơ đang lan kín khung hình, vẫn có những lỗ nhỏ nhìn xuyên ra căn phòng.", "success", True)
        return Journey(2, "Đang biến mất…" if phase == "vanishing" else "Đang hiện lại…",
                       "Chỉ người đã chọn được áp dụng hiệu ứng.", "success", True)
    if phase == "vanished":
        if mode == "teleport":
            return Journey(2, "Bạn đã biến mất", status.get("gesture_hint") or
                           "Hạ tay khỏi trán rồi lặp lại cử chỉ để hiện lại.", "success")
        if mode == "spider":
            return Journey(2, "Bạn đã biến mất sau lớp tơ", "Các lỗ nhỏ vẫn nhìn thấy video căn phòng. Bấm Hiện lại để gỡ tơ và trở về.", "success")
        return Journey(2, "Bạn đã biến mất", "Chuyển động xung quanh vẫn được giữ. Bấm Hiện lại khi muốn trở về.", "success")
    if selected and status.get("can_hide"):
        if mode == "teleport" and status.get("gesture_hint"):
            return Journey(2, "Đang theo dõi · sẵn sàng Teleport", status["gesture_hint"], "success")
        if mode == "mystic" and status.get("gesture_hint"):
            return Journey(2, "Sẵn sàng · Portal và áo choàng", status["gesture_hint"], "success")
        return Journey(2, "Đang theo dõi · sẵn sàng biến mất", GESTURE_HELP.get(mode, GESTURE_HELP["normal"]), "success")
    if status.get("tracking") in ("LOST", "UNCERTAIN"):
        return Journey(1, "AI đang tự xác minh lại", status.get("identity_hint") or "Để rõ mặt trước camera. AI sẽ tự nhận lại người cũ; người khác vẫn hiển thị.", busy=True)
    if people_count == 0:
        return Journey(1, "AI đang chờ bạn trở lại", "Để thấy rõ mặt và thân người, với ánh sáng từ phía trước. Không cần nhấp xác nhận.")
    if people_count == 1:
        return Journey(1, "AI đang nhận người trong hình", status.get("identity_hint") or "Giữ rõ mặt một chút để AI tự xác minh. Khi khung xanh, dùng cử chỉ hoặc nút Biến mất.", busy=True)
    return Journey(1, "AI đang xác minh đúng người", status.get("identity_hint") or "Đưa mặt gần camera hơn người phía sau và giữ rõ mặt khoảng nửa giây để AI ghi nhớ bạn.", busy=True)
