"""System tray icon integration via pystray."""

from .config import BG_COLOR, GREEN, save_position


def setup_tray(overlay):
    """Create and run the system tray icon. Blocks the calling thread."""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        return

    img = Image.new("RGB", (64, 64), GREEN)
    draw = ImageDraw.Draw(img)
    draw.rectangle([8, 8, 56, 56], fill=BG_COLOR)
    draw.text((18, 18), "H", fill=GREEN)

    menu = pystray.Menu(
        pystray.MenuItem("Show", lambda icon, item: overlay.root.after(0, overlay.show_window), default=True),
        pystray.MenuItem("Hide", lambda icon, item: overlay.root.after(0, overlay.root.withdraw)),
        pystray.MenuItem("Exit", lambda icon, item: _exit(overlay)),
    )
    overlay.tray_icon = pystray.Icon("habits", img, "Habits Overlay", menu)
    overlay.tray_icon.run()


def _exit(overlay):
    save_position(overlay.root.winfo_x(), overlay.root.winfo_y())
    if hasattr(overlay, "sync_manager"):
        overlay.sync_manager.stop()
    if overlay.tray_icon:
        overlay.tray_icon.stop()
    overlay.root.after(0, overlay.root.destroy)
