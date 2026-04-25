# ui/checkout_panel.py
#
# 3-page embedded checkout flow:
#   Page 0 — CheckoutPage   : thumbnail strip, price summary, payment method
#   Page 1 — ProcessingPage : spinner while transaction is being created
#   Page 2 — SuccessPage    : QR code, transaction details, action buttons
#
# Placeholder API methods are clearly marked with  # ── API ──
# They return mock data and are ready for real integration.

import random
from datetime import datetime
from typing import Optional

from PyQt5.QtCore import (
    Qt, pyqtSignal, QTimer, QThread, QRectF, QSize,
    QPropertyAnimation, QEasingCurve
)
from PyQt5.QtGui import (
    QPixmap, QPainter, QColor, QBrush, QPen, QFont,
    QLinearGradient, QPainterPath
)
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QStackedWidget, QFrame, QSizePolicy,
    QGraphicsOpacityEffect
)

from ui.theme import C, btn_primary, btn_ghost, btn_success, btn_danger


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fmt_idr(amount: int) -> str:
    """Format integer as Indonesian Rupiah: Rp 25.000"""
    return "Rp " + f"{amount:,}".replace(",", ".")


def _section_label(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(f"""
        color: {C.TEXT_DISABLED};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1px;
        background: transparent;
    """)
    return lbl


def _divider() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet(f"color: {C.BORDER}; background: {C.BORDER}; max-height: 1px;")
    return line


# ── QR Code painter ───────────────────────────────────────────────────────────

class QRPlaceholder(QWidget):
    """
    Draws a placeholder QR-code pattern while waiting for the real qr_url image.
    Replace `load_from_url(url)` with actual network fetch when integrating.
    """

    SIZE = 200

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._pixmap: Optional[QPixmap] = None
        self._seed = 42

    def set_seed(self, seed: int):
        self._seed = seed
        self._pixmap = None
        self.update()

    # ── API ──────────────────────────────────────────────────────────────────
    def load_from_url(self, qr_url: str):
        """
        TODO: fetch QR image from qr_url and call self.set_pixmap(pixmap).
        For now, we just keep the drawn placeholder.
        Example:
            thread = ImageLoaderThread(qr_url)
            thread.image_loaded.connect(self.set_pixmap)
            thread.start()
        """
        pass  # placeholder — real implementation loads from qr_url

    def set_pixmap(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        if self._pixmap and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                self.SIZE, self.SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            x = (self.SIZE - scaled.width()) // 2
            y = (self.SIZE - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            painter.end()
            return

        # ── Drawn placeholder ────────────────────────────────────────────────
        rng   = random.Random(self._seed)
        cells = 21
        pad   = 8
        cell  = (self.SIZE - pad * 2) / cells

        # White background with rounded border
        painter.setBrush(QBrush(Qt.white))
        painter.setPen(QPen(QColor(C.BORDER), 1.5))
        painter.drawRoundedRect(0, 0, self.SIZE, self.SIZE, 10, 10)

        painter.setPen(Qt.NoPen)

        def draw_cell(row, col, color=None):
            x = pad + col * cell
            y = pad + row * cell
            r = max(0.5, cell * 0.08)
            painter.setBrush(QBrush(color or QColor(C.TEXT)))
            painter.drawRoundedRect(QRectF(x + 0.5, y + 0.5, cell - 1, cell - 1), r, r)

        # Position detection squares (3 corners)
        for (r0, c0) in [(0, 0), (0, 14), (14, 0)]:
            # Outer 7×7
            for r in range(7):
                for c in range(7):
                    if r in (0, 6) or c in (0, 6):
                        draw_cell(r0 + r, c0 + c)
            # Inner 3×3
            for r in range(3):
                for c in range(3):
                    draw_cell(r0 + 2 + r, c0 + 2 + c)

        # Random data cells in the middle region
        for r in range(cells):
            for c in range(cells):
                # Skip corner areas
                if (r < 8 and c < 8) or (r < 8 and c > 12) or (r > 12 and c < 8):
                    continue
                if rng.random() > 0.55:
                    alpha = rng.randint(160, 255)
                    draw_cell(r, c, QColor(C.TEXT)
                               if alpha > 200 else QColor(C.TEXT_SECONDARY))

        painter.end()


# ── Thumbnail strip ───────────────────────────────────────────────────────────

class ThumbnailStrip(QScrollArea):
    """Horizontal row of selected-photo thumbnails."""

    THUMB = 72

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.THUMB + 16)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self._content = QWidget()
        self._content.setStyleSheet("background: transparent;")
        self._row = QHBoxLayout(self._content)
        self._row.setContentsMargins(0, 8, 0, 8)
        self._row.setSpacing(8)
        self._row.addStretch()
        self.setWidget(self._content)

    def set_items(self, items: list, cache: dict):
        """
        items  — list of dicts with at least 'thumbnail' and 'filename' keys
        cache  — {url: QPixmap} thumbnail cache from OptimizedSearchResultsWidget
        """
        # Clear existing
        while self._row.count() > 1:
            item = self._row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for data in items:
            url  = data.get('thumbnail', '') or data.get('original', '')
            pix  = cache.get(url)
            cell = self._make_thumb(pix, data.get('filename', ''))
            self._row.insertWidget(self._row.count() - 1, cell)

    def _make_thumb(self, pixmap: Optional[QPixmap], filename: str) -> QWidget:
        w = QLabel()
        w.setFixedSize(self.THUMB, self.THUMB)
        w.setAlignment(Qt.AlignCenter)
        w.setToolTip(filename)
        w.setStyleSheet(f"""
            QLabel {{
                background-color: {C.BG};
                border-radius: 8px;
                border: 1.5px solid {C.BORDER};
            }}
        """)
        if pixmap and not pixmap.isNull():
            scaled = pixmap.scaled(
                self.THUMB, self.THUMB, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            # crop to square
            x = (scaled.width()  - self.THUMB) // 2
            y = (scaled.height() - self.THUMB) // 2
            w.setPixmap(scaled.copy(x, y, self.THUMB, self.THUMB))
        else:
            w.setText("🖼")
            w.setStyleSheet(w.styleSheet() + f"font-size: 24px;")
        return w


# ── Payment method card ───────────────────────────────────────────────────────

class PaymentCard(QWidget):
    """Selectable card for a single payment method."""

    clicked = pyqtSignal(str)  # emits method key

    def __init__(self, key: str, icon: str, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self.key      = key
        self._selected = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        layout.setSpacing(14)

        icon_lbl = QLabel(icon)
        icon_lbl.setFixedSize(36, 36)
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setStyleSheet(f"""
            QLabel {{
                background-color: {C.BG};
                border-radius: 10px;
                font-size: 20px;
            }}
        """)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_lbl    = QLabel(title)
        self.subtitle_lbl = QLabel(subtitle)
        self.title_lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {C.TEXT}; background: transparent;")
        self.subtitle_lbl.setStyleSheet(f"font-size: 11px; color: {C.TEXT_SECONDARY}; background: transparent;")
        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.subtitle_lbl)

        self.check = QLabel("✓")
        self.check.setFixedSize(22, 22)
        self.check.setAlignment(Qt.AlignCenter)
        self.check.setStyleSheet(f"""
            QLabel {{
                background-color: {C.PRIMARY};
                color: white;
                border-radius: 11px;
                font-size: 11px;
                font-weight: 700;
            }}
        """)
        self.check.setVisible(False)

        layout.addWidget(icon_lbl)
        layout.addLayout(text_col)
        layout.addStretch()
        layout.addWidget(self.check)

        self._refresh_style()

    def set_selected(self, selected: bool):
        self._selected = selected
        self.check.setVisible(selected)
        self._refresh_style()

    def _refresh_style(self):
        if self._selected:
            border_color = C.PRIMARY
            bg_color     = C.PRIMARY_TINT
        else:
            border_color = C.BORDER
            bg_color     = C.SURFACE
        self.setStyleSheet(f"""
            PaymentCard {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 12px;
            }}
            PaymentCard:hover {{
                border-color: {C.PRIMARY};
                background-color: {C.PRIMARY_TINT};
            }}
        """)

    def mousePressEvent(self, _event):
        self.clicked.emit(self.key)


# ── Page 0: Checkout ──────────────────────────────────────────────────────────

class _CheckoutPage(QWidget):
    pay_requested = pyqtSignal(str)   # emits payment_method key
    back_clicked  = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._price_per_file = 0
        self._item_count     = 0
        self._payment_method = "qris"
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(20)

        # ── Breadcrumb header ─────────────────────────────────────────────────
        header_row = QHBoxLayout()
        back_btn = QPushButton("← Back to Gallery")
        back_btn.setStyleSheet(btn_ghost(32))
        back_btn.setFixedHeight(32)
        back_btn.clicked.connect(self.back_clicked)
        page_title = QLabel("Checkout")
        page_title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {C.TEXT}; background: transparent;")
        header_row.addWidget(back_btn)
        header_row.addStretch()
        header_row.addWidget(page_title)
        root.addLayout(header_row)

        root.addWidget(_divider())

        # ── Thumbnail strip ───────────────────────────────────────────────────
        strip_header = QHBoxLayout()
        strip_header.addWidget(_section_label("Selected Photos"))
        self.count_badge = QLabel("0")
        self.count_badge.setStyleSheet(f"""
            QLabel {{
                background-color: {C.PRIMARY};
                color: white;
                border-radius: 10px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
            }}
        """)
        strip_header.addWidget(self.count_badge)
        strip_header.addStretch()
        root.addLayout(strip_header)

        self.thumb_strip = ThumbnailStrip()
        root.addWidget(self.thumb_strip)

        # ── Price summary card ────────────────────────────────────────────────
        root.addWidget(_section_label("Price Summary"))

        price_card = QFrame()
        price_card.setStyleSheet(f"""
            QFrame {{
                background-color: {C.SURFACE};
                border: 1px solid {C.BORDER};
                border-radius: 12px;
            }}
        """)
        price_v = QVBoxLayout(price_card)
        price_v.setContentsMargins(20, 16, 20, 16)
        price_v.setSpacing(10)

        self.price_per_file_row = self._price_row("Price per file", "—")
        self.file_count_row     = self._price_row("Selected",       "—")
        price_v.addLayout(self.price_per_file_row["layout"])
        price_v.addLayout(self.file_count_row["layout"])
        price_v.addWidget(_divider())

        total_row = QHBoxLayout()
        total_lbl = QLabel("Total")
        total_lbl.setStyleSheet(f"font-size: 15px; font-weight: 700; color: {C.TEXT}; background: transparent;")
        self.total_value = QLabel("—")
        self.total_value.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {C.PRIMARY}; background: transparent;")
        total_row.addWidget(total_lbl)
        total_row.addStretch()
        total_row.addWidget(self.total_value)
        price_v.addLayout(total_row)

        root.addWidget(price_card)

        # ── Payment method ────────────────────────────────────────────────────
        root.addWidget(_section_label("Payment Method"))

        method_row = QHBoxLayout()
        method_row.setSpacing(12)
        self._payment_cards = {}

        for key, icon, title, sub in [
            ("qris", "▣", "QRIS",  "Scan QR to pay"),
            ("cash", "💵", "Cash", "Pay at counter"),
        ]:
            card = PaymentCard(key, icon, title, sub)
            card.clicked.connect(self._on_method_selected)
            self._payment_cards[key] = card
            method_row.addWidget(card)

        self._payment_cards["qris"].set_selected(True)
        root.addLayout(method_row)

        root.addStretch()

        # ── Pay Now button ────────────────────────────────────────────────────
        self.pay_btn = QPushButton("Pay Now")
        self.pay_btn.setFixedHeight(50)
        self.pay_btn.setStyleSheet(btn_primary(50))
        self.pay_btn.clicked.connect(self._on_pay)
        root.addWidget(self.pay_btn)

    def _price_row(self, label: str, value: str) -> dict:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
        val = QLabel(value)
        val.setStyleSheet(f"color: {C.TEXT}; font-size: 13px; font-weight: 500; background: transparent;")
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(val)
        return {"layout": row, "value_label": val}

    def _on_method_selected(self, key: str):
        self._payment_method = key
        for k, card in self._payment_cards.items():
            card.set_selected(k == key)

    def _on_pay(self):
        self.pay_requested.emit(self._payment_method)

    def load(self, items: list, cache: dict, price_per_file: int):
        """Populate the page with selected items and fetched price."""
        self._price_per_file = price_per_file
        self._item_count     = len(items)

        self.thumb_strip.set_items(items, cache)
        self.count_badge.setText(str(self._item_count))
        self.price_per_file_row["value_label"].setText(_fmt_idr(price_per_file))
        self.file_count_row["value_label"].setText(f"{self._item_count} photo{'s' if self._item_count != 1 else ''}")
        total = price_per_file * self._item_count
        self.total_value.setText(_fmt_idr(total))
        self.pay_btn.setText(f"Pay Now  —  {_fmt_idr(total)}")


# ── Page 1: Processing ────────────────────────────────────────────────────────

class _ProcessingPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(16)

        spinner = QLabel("⏳")
        spinner.setStyleSheet("font-size: 48px; background: transparent;")
        spinner.setAlignment(Qt.AlignCenter)

        msg = QLabel("Creating transaction…")
        msg.setStyleSheet(f"font-size: 15px; color: {C.TEXT_SECONDARY}; background: transparent;")
        msg.setAlignment(Qt.AlignCenter)

        layout.addStretch()
        layout.addWidget(spinner)
        layout.addWidget(msg)
        layout.addStretch()


# ── Page 2: Success / QR ──────────────────────────────────────────────────────

class _SuccessPage(QWidget):
    print_receipt    = pyqtSignal()
    new_transaction  = pyqtSignal()
    back_to_gallery  = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(20)

        # ── Success header ────────────────────────────────────────────────────
        header = QHBoxLayout()
        badge = QLabel("✓  Transaction Complete")
        badge.setStyleSheet(f"""
            QLabel {{
                background-color: {C.SUCCESS};
                color: white;
                border-radius: 10px;
                padding: 6px 16px;
                font-size: 14px;
                font-weight: 700;
            }}
        """)
        header.addStretch()
        header.addWidget(badge)
        header.addStretch()
        root.addLayout(header)

        root.addWidget(_divider())

        # ── QR code + caption ─────────────────────────────────────────────────
        qr_col = QVBoxLayout()
        qr_col.setAlignment(Qt.AlignHCenter)
        qr_col.setSpacing(10)

        self.qr_widget = QRPlaceholder()
        qr_col.addWidget(self.qr_widget, alignment=Qt.AlignHCenter)

        self.qr_caption = QLabel("Scan to download your photos")
        self.qr_caption.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px; background: transparent;")
        self.qr_caption.setAlignment(Qt.AlignCenter)
        qr_col.addWidget(self.qr_caption)

        root.addLayout(qr_col)

        # ── Transaction info card ─────────────────────────────────────────────
        info_card = QFrame()
        info_card.setStyleSheet(f"""
            QFrame {{
                background-color: {C.SURFACE};
                border: 1px solid {C.BORDER};
                border-radius: 12px;
            }}
        """)
        info_v = QVBoxLayout(info_card)
        info_v.setContentsMargins(20, 16, 20, 16)
        info_v.setSpacing(10)

        self._info_rows: dict[str, QLabel] = {}
        for key, label in [
            ("kode_transaksi", "Transaction Code"),
            ("payment_method", "Payment Method"),
            ("total",          "Total Payment"),
        ]:
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 13px; background: transparent;")
            val = QLabel("—")
            val.setStyleSheet(f"color: {C.TEXT}; font-size: 13px; font-weight: 600; background: transparent;")
            row.addWidget(lbl)
            row.addStretch()
            row.addWidget(val)
            info_v.addLayout(row)
            self._info_rows[key] = val

        root.addWidget(info_card)
        root.addStretch()

        # ── Action buttons ────────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        print_btn = QPushButton("🖨  Print Receipt")
        print_btn.setFixedHeight(42)
        print_btn.setStyleSheet(btn_ghost(42))
        print_btn.clicked.connect(self.print_receipt)

        new_btn = QPushButton("＋  New Transaction")
        new_btn.setFixedHeight(42)
        new_btn.setStyleSheet(btn_primary(42))
        new_btn.clicked.connect(self.new_transaction)

        back_btn = QPushButton("← Back to Gallery")
        back_btn.setFixedHeight(42)
        back_btn.setStyleSheet(btn_ghost(42))
        back_btn.clicked.connect(self.back_to_gallery)

        btn_row.addWidget(back_btn)
        btn_row.addStretch()
        btn_row.addWidget(print_btn)
        btn_row.addWidget(new_btn)
        root.addLayout(btn_row)

    def load(self, tx: dict):
        """Populate with transaction response dict."""
        method_display = {"qris": "QRIS", "cash": "Cash"}.get(
            tx.get("payment_method", ""), tx.get("payment_method", "—")
        )
        self._info_rows["kode_transaksi"].setText(tx.get("kode_transaksi", "—"))
        self._info_rows["payment_method"].setText(method_display)
        self._info_rows["total"].setText(_fmt_idr(tx.get("total", 0)))

        # QR
        self.qr_widget.set_seed(hash(tx.get("kode_transaksi", "")) & 0xFFFF)
        qr_url = tx.get("qr_url", "")
        if qr_url:
            self.qr_widget.load_from_url(qr_url)

        # Caption differs per method
        if tx.get("payment_method") == "cash":
            self.qr_caption.setText("Show this code at the counter")
        else:
            self.qr_caption.setText("Scan to download your photos")


# ── Checkout service (placeholder API layer) ──────────────────────────────────

class CheckoutService:
    """
    All methods here are PLACEHOLDERS.
    Replace the bodies with real HTTP calls when integrating.
    The method signatures and return shapes are the contract.
    """

    # ── API ──────────────────────────────────────────────────────────────────
    @staticmethod
    def fetch_price() -> dict:
        """
        TODO: GET /api/get-harga
        Expected response: {"price_per_file": <int>, "currency": "IDR"}
        """
        return {"price_per_file": 5_000, "currency": "IDR"}

    # ── API ──────────────────────────────────────────────────────────────────
    @staticmethod
    def create_transaction(selected_photos: list, payment_method: str) -> dict:
        """
        TODO: POST /api/create-transaction
        Body:    {"photo_ids": [...], "payment_method": "qris"|"cash"}
        Returns: {
            "kode_transaksi": str,
            "total":          int,
            "payment_method": str,
            "qr_url":         str   # URL to QR image / download link
        }
        """
        price    = CheckoutService.fetch_price()["price_per_file"]
        total    = len(selected_photos) * price
        date_str = datetime.now().strftime("%Y%m%d")
        rand_id  = random.randint(1000, 9999)
        return {
            "kode_transaksi": f"TRX-{date_str}-{rand_id}",
            "total":          total,
            "payment_method": payment_method,
            "qr_url":         "",   # TODO: fill from real API response
        }

    # ── API ──────────────────────────────────────────────────────────────────
    @staticmethod
    def print_receipt(transaction: dict) -> bool:
        """
        TODO: send transaction to printer or open PDF.
        Return True on success.
        """
        print(f"[RECEIPT] {transaction}")   # placeholder
        return True


# ── Transaction worker (keeps UI unblocked during API call) ──────────────────

class _TransactionWorker(QThread):
    finished = pyqtSignal(dict)
    failed   = pyqtSignal(str)

    def __init__(self, photos: list, method: str):
        super().__init__()
        self.photos = photos
        self.method = method

    def run(self):
        try:
            result = CheckoutService.create_transaction(self.photos, self.method)
            self.finished.emit(result)
        except Exception as e:
            self.failed.emit(str(e))


# ── Main CheckoutPanel ────────────────────────────────────────────────────────

class CheckoutPanel(QWidget):
    """
    Drop-in panel for ExplorerWindow's content_stack (index 1).

    Signals:
        back_to_gallery  — user wants to return to photo grid
        transaction_done — transaction completed; emits full tx dict
    """

    back_to_gallery  = pyqtSignal()
    transaction_done = pyqtSignal(dict)

    # Page indices
    PAGE_CHECKOUT   = 0
    PAGE_PROCESSING = 1
    PAGE_SUCCESS    = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {C.BG};")

        self._items:     list  = []
        self._cache:     dict  = {}
        self._tx_worker: Optional[_TransactionWorker] = None
        self._last_tx:   dict  = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")

        self._checkout_page   = _CheckoutPage()
        self._processing_page = _ProcessingPage()
        self._success_page    = _SuccessPage()

        self.stack.addWidget(self._checkout_page)    # 0
        self.stack.addWidget(self._processing_page)  # 1
        self.stack.addWidget(self._success_page)     # 2

        root.addWidget(self.stack)

        # ── Signal wiring ─────────────────────────────────────────────────────
        self._checkout_page.back_clicked.connect(self.back_to_gallery)
        self._checkout_page.pay_requested.connect(self._start_transaction)

        self._success_page.back_to_gallery.connect(self.back_to_gallery)
        self._success_page.new_transaction.connect(self._on_new_transaction)
        self._success_page.print_receipt.connect(self._on_print_receipt)

    # ── Public API ────────────────────────────────────────────────────────────

    def open(self, items: list, thumbnail_cache: dict):
        """
        Call from ExplorerWindow when user clicks Checkout.
        items            — list of item dicts (same shape as NavigationPreviewDialog)
        thumbnail_cache  — {url: QPixmap} from the active search optimizer
        """
        self._items = items
        self._cache = thumbnail_cache

        price_info = CheckoutService.fetch_price()
        self._checkout_page.load(items, thumbnail_cache, price_info["price_per_file"])
        self._go_to(self.PAGE_CHECKOUT)

    # ── Internal navigation ───────────────────────────────────────────────────

    def _go_to(self, page: int):
        self.stack.setCurrentIndex(page)

    def _start_transaction(self, payment_method: str):
        self._go_to(self.PAGE_PROCESSING)

        self._tx_worker = _TransactionWorker(self._items, payment_method)
        self._tx_worker.finished.connect(self._on_transaction_done)
        self._tx_worker.failed.connect(self._on_transaction_failed)
        self._tx_worker.start()

    def _on_transaction_done(self, tx: dict):
        self._last_tx = tx
        self._success_page.load(tx)
        self._go_to(self.PAGE_SUCCESS)
        self.transaction_done.emit(tx)

    def _on_transaction_failed(self, error: str):
        # Go back to checkout so user can retry
        self._go_to(self.PAGE_CHECKOUT)
        from PyQt5.QtWidgets import QMessageBox
        QMessageBox.critical(
            self, "Transaction Failed",
            f"Could not create transaction:\n{error}\n\nPlease try again."
        )

    def _on_new_transaction(self):
        """Reset to checkout page with the same items."""
        price_info = CheckoutService.fetch_price()
        self._checkout_page.load(
            self._items, self._cache, price_info["price_per_file"]
        )
        self._go_to(self.PAGE_CHECKOUT)

    def _on_print_receipt(self):
        if self._last_tx:
            ok = CheckoutService.print_receipt(self._last_tx)
            if not ok:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.warning(self, "Print", "Could not send to printer.")
