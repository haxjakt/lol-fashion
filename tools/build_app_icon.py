"""Build the circular application icons from assets/icon-source.png using Qt."""

from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def circular_image(source: QImage, size: int) -> QImage:
    # Render a larger mask for a smooth transparent edge.
    resolution = size * 4
    image = QImage(resolution, resolution, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(Qt.GlobalColor.white)
    painter.drawEllipse(QRectF(0, 0, resolution, resolution))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    side = min(source.width(), source.height())
    crop = source.copy((source.width() - side) // 2, (source.height() - side) // 2, side, side)
    painter.drawImage(QRectF(0, 0, resolution, resolution), crop)
    painter.end()
    return image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("Could not encode icon.")
    return bytes(buffer.data())


def main():
    source = QImage(str(ASSETS / "icon-source.png"))
    if source.isNull():
        raise ValueError("Could not read the source image.")
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = [png_bytes(circular_image(source, size)) for size in sizes]
    (ASSETS / "app-icon.png").write_bytes(images[-1])
    offset = 6 + 16 * len(sizes)
    entries = []
    for size, data in zip(sizes, images):
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    icon = struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(entries) + b"".join(images)
    (ASSETS / "app-icon.ico").write_bytes(icon)


if __name__ == "__main__":
    main()
