import os
import sys
import logging
import requests
from datetime import datetime

from PyQt5.QtCore import (
    Qt, QThreadPool, QMutex, QMutexLocker, QThread, pyqtSignal, QTimer  # ✅ ADD QTimer
)
from PyQt5.QtGui import (
    QPixmap, QIcon, QDrag, QClipboard, QPainter, QColor, QFont
)
from PyQt5.QtWidgets import (
    QMainWindow, QListView, QFileDialog, QTextEdit, QPushButton, QVBoxLayout, QWidget, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QAbstractItemView, QTabWidget, QProgressBar,
    QProgressDialog, QStackedWidget
)
from PyQt5.QtCore import QThread, pyqtSignal, QTimer
from PyQt5.QtWidgets import QProgressDialog

from utils.features import DragDropListWidget
from ui.face_search_dialog import FaceSearchDialog
from ui.navigation_preview import NavigationPreviewDialog
from ui.theme import C, GLOBAL_QSS, btn_primary, btn_success, btn_ghost, similarity_color
from utils.image_processing import get_shared_detector
from core.device_setup import FaceEncoder


logger = logging.getLogger(__name__)


class DownloadWorker(QThread):
    """Worker thread for downloading files"""
    
    # Define required signals
    progress_updated = pyqtSignal(int, int)  # completed, total
    file_completed = pyqtSignal(str, str)   # filename, file_path
    download_completed = pyqtSignal(str, int)  # download_dir, total_files
    error_occurred = pyqtSignal(str)        # error_message
    
    def __init__(self, download_tasks, download_dir):
        super().__init__()
        self.download_tasks = download_tasks
        self.download_dir = download_dir
        self.cancelled = False
        
    def cancel(self):
        """Cancel the download"""
        self.cancelled = True
        
    def run(self):
        """Main download loop"""
        try:
            os.makedirs(self.download_dir, exist_ok=True)
            completed = 0
            
            for i, task in enumerate(self.download_tasks):
                if self.cancelled:
                    break
                    
                try:
                    url = task['url']
                    filename = task['filename']
                    outlet_name = task['outlet_name']
                    
                    # Generate unique filename - NO OUTLET SUBFOLDER
                    file_extension = os.path.splitext(filename)[1] or '.jpg'
                    base_name = os.path.splitext(filename)[0]
                    
                    # Include outlet name in filename for identification
                    safe_outlet_name = "".join(c for c in outlet_name if c.isalnum() or c in (' ', '-', '_')).strip()
                    final_filename = f"{safe_outlet_name}_{base_name}{file_extension}"
                    file_path = os.path.join(self.download_dir, final_filename)
                    
                    # Handle duplicate filenames
                    counter = 1
                    while os.path.exists(file_path):
                        final_filename = f"{safe_outlet_name}_{base_name}_{counter}{file_extension}"
                        file_path = os.path.join(self.download_dir, final_filename)
                        counter += 1
                    
                    # Download file
                    response = requests.get(url, stream=True, timeout=30)
                    response.raise_for_status()
                    
                    with open(file_path, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            if self.cancelled:
                                break
                            if chunk:
                                f.write(chunk)
                    
                    if not self.cancelled:
                        completed += 1
                        self.file_completed.emit(filename, file_path)
                        self.progress_updated.emit(completed, len(self.download_tasks))
                        
                except Exception as e:
                    self.error_occurred.emit(f"Failed to download {task['filename']}: {str(e)}")
                    continue
            
            if not self.cancelled:
                self.download_completed.emit(self.download_dir, completed)
                
        except Exception as e:
            self.error_occurred.emit(f"Download error: {str(e)}")


class OptimizedSearchResultsWidget:
    """Fixed widget for proper thumbnail loading"""
    
    def __init__(self, list_widget, parent_window):
        self.list_widget = list_widget
        self.parent = parent_window
        self.thumbnail_cache = {}
        self.loading_queue = []
        self.currently_loading = set()
        self.max_concurrent = 3
        
        # Start thumbnail loader thread
        self.thumbnail_loader = ThumbnailLoaderThread()
        self.thumbnail_loader.thumbnail_ready.connect(self.on_thumbnail_ready)
        self.thumbnail_loader.start()
    
    def populate_results_optimized(self, results):
        """Populate results with proper thumbnail URLs"""
        print(f"Loading {len(results)} items with thumbnails")
        
        for i, result in enumerate(results):
            # Extract data
            file_path = result.get('file_path', '')
            original_path = result.get('original_path', '')
            thumbnail_path = result.get('thumbnail_path', '')  # This is for display
            similarity = result.get('similarity', 0)
            outlet_name = result.get('outlet_name', 'Unknown')
            filename = result.get('filename', os.path.basename(file_path) if file_path else 'Unknown')
            
            if not (file_path or original_path or thumbnail_path):
                continue
            
            # Create item with placeholder
            item = QListWidgetItem()
            display_name = self.parent.smart_truncate_filename(filename, max_chars=14)
            similarity_percent = similarity * 100
            item.setText(f"{display_name}\n{similarity_percent:.0f}% match")
         
            # Store data properly
            item.setData(Qt.UserRole, filename)
            item.setData(Qt.UserRole + 1, "search_result")
            item.setData(Qt.UserRole + 2, original_path or file_path)  # For preview (full resolution)
            item.setData(Qt.UserRole + 3, similarity)
            item.setData(Qt.UserRole + 4, outlet_name)
            item.setData(Qt.UserRole + 5, thumbnail_path)  # For list display (small)
            
            print(f'Item {i}: filename={filename}, original={original_path}, thumbnail={thumbnail_path}')
            
            # Set placeholder icon
            placeholder_icon = self.parent.style().standardIcon(self.parent.style().SP_FileIcon)
            item.setIcon(placeholder_icon)
            
            item.setToolTip(f"File: {filename}\nOutlet: {outlet_name}\nSimilarity: {similarity_percent:.1f}%")
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            
            self.list_widget.addItem(item)
            
            # FIXED: Queue thumbnail loading using thumbnail_path (not original)
            if thumbnail_path:
                self.queue_thumbnail_load(thumbnail_path, item, similarity_percent)
        
        print(f"Added {self.list_widget.count()} items to list widget")
        self.process_thumbnail_queue()
    
    def queue_thumbnail_load(self, thumbnail_url, item, similarity_percent):
        """Queue thumbnail for loading"""
        if thumbnail_url not in self.thumbnail_cache and thumbnail_url not in self.currently_loading:
            self.loading_queue.append({
                'url': thumbnail_url,  # This should be thumbnail URL
                'item': item,
                'similarity': similarity_percent
            })
    
    def process_thumbnail_queue(self):
        """Process thumbnail loading queue"""
        while len(self.currently_loading) < self.max_concurrent and self.loading_queue:
            task = self.loading_queue.pop(0)
            url = task['url']
            
            if url in self.thumbnail_cache:
                self.apply_cached_thumbnail(task['item'], url, task['similarity'])
            else:
                self.currently_loading.add(url)
                self.thumbnail_loader.add_task(url, task['item'], task['similarity'])
    
    def apply_cached_thumbnail(self, item, url, similarity_percent):
        """Apply cached thumbnail to item"""
        if url in self.thumbnail_cache:
            pixmap = self.thumbnail_cache[url]
            self.apply_thumbnail_with_overlay(item, pixmap, similarity_percent)
    
    def on_thumbnail_ready(self, url, pixmap, item, similarity_percent):
        """Handle thumbnail ready"""
        self.currently_loading.discard(url)
        
        if not pixmap.isNull():
            self.thumbnail_cache[url] = pixmap
            self.apply_thumbnail_with_overlay(item, pixmap, similarity_percent)
            print(f"Thumbnail loaded: {os.path.basename(url)}")
        else:
            print(f"Thumbnail failed: {os.path.basename(url)}")
        
        # Process next in queue
        QTimer.singleShot(100, self.process_thumbnail_queue)
    
    def apply_thumbnail_with_overlay(self, item, pixmap, similarity_percent):
        """Apply thumbnail with similarity overlay"""
        import sip
        try:
            if item is None or sip.isdeleted(item):
                print("Item deleted, skip setIcon()")
                return

            # Scale to standard size
            scaled_pixmap = pixmap.scaled(100, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)

            # Add overlay
            painter = QPainter(scaled_pixmap)
            painter.setRenderHint(QPainter.Antialiasing)

            # Draw similarity badge
            badge_color = QColor(94, 114, 228, 200)
            painter.setBrush(badge_color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(scaled_pixmap.width() - 30, 5, 25, 25)

            # Draw percentage
            painter.setPen(Qt.white)
            font = QFont()
            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(scaled_pixmap.width() - 30, 5, 25, 25,
                           Qt.AlignCenter, f"{similarity_percent:.0f}")
            painter.end()

            item.setIcon(QIcon(scaled_pixmap))

        except RuntimeError as e:
            print(f"RuntimeError: {e}")
        except Exception as e:
            print(f"Error applying overlay: {e}")
            try:
                if item and not sip.isdeleted(item):
                    item.setIcon(QIcon(pixmap))
            except:
                pass

class ThumbnailLoaderThread(QThread):
    """Background thread untuk loading thumbnails with retry"""
    
    thumbnail_ready = pyqtSignal(str, QPixmap, object, float)  # url, pixmap, item, similarity
    
    def __init__(self):
        super().__init__()
        self.task_queue = []
        self.running = True
        self.mutex = QMutex()
    
    def add_task(self, url, item, similarity):
        """Add loading task"""
        with QMutexLocker(self.mutex):
            self.task_queue.append({
                'url': url,
                'item': item,
                'similarity': similarity,
                'attempts': 0  # Track retry attempts
            })
    
    def run(self):
        """Main thread loop"""
        while self.running:
            task = None
            
            # Get next task
            with QMutexLocker(self.mutex):
                if self.task_queue:
                    task = self.task_queue.pop(0)
            
            if task:
                self.load_thumbnail(task['url'], task['item'], task['similarity'], task['attempts'])
            else:
                self.msleep(100)  # Sleep 100ms if no tasks
    
    def load_thumbnail(self, url, item, similarity, attempts):
        """Load single thumbnail with retry"""
        max_attempts = 2

        try:
            timeout = 10 + (attempts * 5)  # 10s, then 15s
            response = requests.get(url, timeout=timeout)

            if response.status_code == 200:
                pixmap = QPixmap()
                if pixmap.loadFromData(response.content):
                    self.thumbnail_ready.emit(url, pixmap, item, similarity)
                    return

        except Exception as e:
            print(f"Thumbnail load error (attempt {attempts + 1}/{max_attempts}): {e}")

        if attempts + 1 < max_attempts:
            self.msleep(500)
            with QMutexLocker(self.mutex):
                self.task_queue.append({
                    'url': url,
                    'item': item,
                    'similarity': similarity,
                    'attempts': attempts + 1
                })
        else:
            print(f"Max attempts reached for: {url}")
            self.thumbnail_ready.emit(url, QPixmap(), item, similarity)
    
    def cancel(self):
        """Cancel all tasks"""
        self.running = False
        with QMutexLocker(self.mutex):
            self.task_queue.clear()

class ModelLoaderThread(QThread):
    """Background thread untuk load face recognition models"""
    models_loaded = pyqtSignal(object, object, object, str)  # face_detector, resnet, device, api_base
    loading_progress = pyqtSignal(str)  # progress message
    loading_error = pyqtSignal(str)  # error message
    
    def run(self):
        try:
            self.loading_progress.emit("Loading face detector...")
            from utils.image_processing import get_shared_detector
            face_detector = get_shared_detector()
            
            self.loading_progress.emit("Loading face encoder (this may take a moment)...")
            from core.device_setup import FaceEncoder
            resnet = FaceEncoder()
            device = FaceEncoder.get_device()
            api_base = FaceEncoder.get_api_base()
            
            self.loading_progress.emit("Face recognition models loaded successfully!")
            
            # Emit loaded models
            self.models_loaded.emit(face_detector, resnet, device, api_base)
            
        except Exception as e:
            self.loading_error.emit(f"Failed to load face recognition models: {str(e)}")


class ExplorerWindow(QMainWindow):
    """Optimized main window dengan performance improvements"""
    
    def __init__(self):
        super().__init__()
        self.threadpool = QThreadPool()
        self.threadpool.setMaxThreadCount(4)
        self.setWindowTitle("Find My Photo - FaceSync Finder")
        self.setGeometry(100, 100, 1200, 700)
        self.watcher_thread = None
        
        # Thumbnail management
        self.thumbnail_cache = {}
        self.search_optimizers = []
        self.outlet_data = {}
        self.tab_loaded = {}
        
        # Initialize UI
        self._init_ui()
        self.init_ui_additions()
        self.apply_modern_theme()
        self._setup_connections()
        
        # Status tracking
        self.embedding_in_progress = 0
        self.processing_files = {}
        
        # Navigation
        self.path_history = []
        self.current_path = ""
        
        # Search mode
        self.is_search_mode = False
        self.search_results = None
        
        # Download worker
        self.download_worker = None

        # Guard against queued double-click events reopening preview after close
        self._preview_opening = False

        # ===== TAMBAHKAN INI: Face Recognition Model Management =====
        self._face_detector = None
        self._face_encoder = None
        self._device = None
        self._api_base = None
        self._models_loaded = False
        self._loading_dialog = None
        self.model_loader_thread = None
        
        # Start background model loading setelah UI siap
        QTimer.singleShot(3000, self.start_background_model_loading)

        self.FaceSearchDialogClass = FaceSearchDialog

        # Wire checkout panel after all other UI is ready
        QTimer.singleShot(0, self._init_checkout)


    def _init_ui(self):
        # ── Root: sidebar + right panel ──────────────────────────────────────
        root_widget = QWidget()
        root_h = QHBoxLayout(root_widget)
        root_h.setContentsMargins(0, 0, 0, 0)
        root_h.setSpacing(0)
        self.setCentralWidget(root_widget)

        # ── Sidebar ──────────────────────────────────────────────────────────
        sidebar = QWidget()
        sidebar.setFixedWidth(220)
        sidebar.setStyleSheet(f"""
            QWidget {{
                background-color: {C.SURFACE};
                border-right: 1px solid {C.BORDER};
            }}
        """)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(0, 0, 0, 0)
        sb_layout.setSpacing(0)

        # Brand
        brand = QWidget()
        brand.setFixedHeight(60)
        brand.setStyleSheet(f"background-color: {C.SURFACE}; border-bottom: 1px solid {C.BORDER};")
        brand_l = QHBoxLayout(brand)
        brand_l.setContentsMargins(16, 0, 16, 0)
        logo_lbl = QLabel("🔍")
        logo_lbl.setStyleSheet("font-size: 22px; background: transparent; border: none;")
        app_name = QLabel("Ownize")
        app_name.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {C.TEXT}; background: transparent; border: none;")
        brand_l.addWidget(logo_lbl)
        brand_l.addWidget(app_name)
        brand_l.addStretch()
        sb_layout.addWidget(brand)

        # Nav items
        nav_area = QWidget()
        nav_area.setStyleSheet("background: transparent; border: none;")
        nav_v = QVBoxLayout(nav_area)
        nav_v.setContentsMargins(8, 12, 8, 12)
        nav_v.setSpacing(2)

        self.face_search_nav_btn = self._nav_item("👤", "Face Search", active=False)
        self.face_search_nav_btn.clicked.connect(self.open_face_search)
        nav_v.addWidget(self.face_search_nav_btn)

        sb_layout.addWidget(nav_area)

        # Divider
        div = QWidget()
        div.setFixedHeight(1)
        div.setStyleSheet(f"background: {C.BORDER}; border: none;")
        sb_layout.addWidget(div)
        sb_layout.addStretch()

        # Version footer
        ver = QLabel("Ownize Face Search")
        ver.setStyleSheet(f"color: {C.TEXT_DISABLED}; font-size: 11px; padding: 12px 16px; background: transparent; border: none;")
        sb_layout.addWidget(ver)

        root_h.addWidget(sidebar)

        # ── Right panel ───────────────────────────────────────────────────────
        right_panel = QWidget()
        right_panel.setStyleSheet(f"background-color: {C.BG};")
        right_v = QVBoxLayout(right_panel)
        right_v.setContentsMargins(0, 0, 0, 0)
        right_v.setSpacing(0)

        # Top bar
        topbar = QWidget()
        topbar.setFixedHeight(56)
        topbar.setStyleSheet(f"""
            QWidget {{
                background-color: {C.SURFACE};
                border-bottom: 1px solid {C.BORDER};
            }}
        """)
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(20, 0, 20, 0)
        tb_layout.setSpacing(12)

        self.path_display = QLabel("Photos")
        self.path_display.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {C.TEXT}; background: transparent; border: none;")
        tb_layout.addWidget(self.path_display)
        tb_layout.addStretch()
        right_v.addWidget(topbar)

        # Content area (self.main_layout — preserved for insertWidget compatibility)
        content_widget = QWidget()
        content_widget.setStyleSheet(f"background-color: {C.BG};")
        self.main_layout = QVBoxLayout(content_widget)
        self.main_layout.setContentsMargins(20, 16, 20, 16)
        self.main_layout.setSpacing(12)

        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_label = QLabel()
        self.progress_label.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 12px;")
        self.main_layout.addWidget(self.progress_bar)
        self.main_layout.addWidget(self.progress_label)

        # Photo grid
        self.file_list = DragDropListWidget(self)
        self.file_list.setViewMode(QListView.IconMode)
        self.file_list.setIconSize(QPixmap(120, 120).size())
        self.file_list.setResizeMode(QListView.Adjust)
        self.file_list.setSpacing(12)
        self.file_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.file_list.setWordWrap(True)
        self.file_list.setGridSize(QPixmap(152, 160).size())
        self.file_list.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                background-color: {C.SURFACE};
                border-radius: 10px;
                padding: 6px;
                margin: 4px;
                color: {C.TEXT};
            }}
            QListWidget::item:hover {{
                background-color: {C.SURFACE_RAISED};
                border: 1.5px solid {C.BORDER};
            }}
            QListWidget::item:selected {{
                background-color: {C.PRIMARY};
                color: white;
                border: 1.5px solid {C.PRIMARY_HOVER};
            }}
        """)
        # Wrap file_list in a content_stack so checkout panel can slide in
        self.content_stack = QStackedWidget()
        self.content_stack.setStyleSheet("background: transparent;")
        self.content_stack.addWidget(self.file_list)  # index 0 — gallery
        # index 1 (checkout panel) is added after __init__ via _init_checkout()
        self.main_layout.addWidget(self.content_stack, stretch=1)

        # Log area
        log_header = QLabel("Activity Log")
        log_header.setStyleSheet(f"color: {C.TEXT_SECONDARY}; font-size: 11px; font-weight: 600; letter-spacing: 0.5px;")
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(130)
        self.main_layout.addWidget(log_header)
        self.main_layout.addWidget(self.log_text)

        right_v.addWidget(content_widget, stretch=1)
        root_h.addWidget(right_panel, stretch=1)

        # Status bar
        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Ready")
        self.embedding_label = QLabel()
        self.status_bar.addPermanentWidget(self.embedding_label)

    def _nav_item(self, icon: str, label: str, active: bool = False) -> QPushButton:
        btn = QPushButton(f"  {icon}  {label}")
        btn.setFixedHeight(40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setCheckable(True)
        btn.setChecked(active)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {C.TEXT_SECONDARY};
                border: none;
                border-radius: 8px;
                text-align: left;
                padding: 0 12px;
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {C.BG};
                color: {C.TEXT};
            }}
            QPushButton:checked {{
                background-color: {C.PRIMARY_TINT};
                color: {C.PRIMARY};
                font-weight: 600;
            }}
        """)
        return btn

    def init_ui_additions(self):
        toolbar_widget = QWidget()
        toolbar_widget.setStyleSheet("background: transparent;")
        toolbar_layout = QHBoxLayout(toolbar_widget)
        toolbar_layout.setContentsMargins(0, 0, 0, 4)
        toolbar_layout.setSpacing(10)

        self.face_search_btn = QPushButton("⏳ Loading models…")
        self.face_search_btn.setFixedHeight(38)
        self.face_search_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C.TEXT_DISABLED};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 0 20px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:enabled {{
                background-color: {C.PRIMARY};
            }}
            QPushButton:enabled:hover {{
                background-color: {C.PRIMARY_HOVER};
            }}
            QPushButton:disabled {{
                background-color: {C.TEXT_DISABLED};
            }}
        """)
        self.face_search_btn.setEnabled(False)
        self.face_search_btn.clicked.connect(self.open_face_search)

        self.download_btn = QPushButton("↓ Download Selected")
        self.download_btn.setFixedHeight(38)
        self.download_btn.setStyleSheet(btn_success(38))
        self.download_btn.clicked.connect(self.download_selected_files)
        self.download_btn.setEnabled(False)
        self.download_btn.setVisible(False)

        self.checkout_btn = QPushButton("🛒 Checkout")
        self.checkout_btn.setFixedHeight(38)
        self.checkout_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {C.WARNING};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 0 20px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover:enabled {{
                background-color: #E09520;
            }}
            QPushButton:disabled {{
                background-color: {C.TEXT_DISABLED};
            }}
        """)
        self.checkout_btn.setEnabled(False)
        self.checkout_btn.setVisible(False)
        self.checkout_btn.clicked.connect(self.open_checkout)

        toolbar_layout.addWidget(self.face_search_btn)
        toolbar_layout.addWidget(self.download_btn)
        toolbar_layout.addWidget(self.checkout_btn)
        toolbar_layout.addStretch()
        self.main_layout.insertWidget(2, toolbar_widget)
    
    def _setup_connections(self):
        """Setup signal connections"""
        # Connect file list selection changes to update download button
        self.file_list.itemSelectionChanged.connect(self.update_download_button_state)

    def smart_truncate_filename(self, filename, max_chars=16):
        """Smart truncate filename preserving extension"""
        if len(filename) <= max_chars:
            return filename
        
        if '.' in filename:
            name_part, ext = os.path.splitext(filename)
            available_chars = max_chars - len(ext) - 3
            if available_chars > 3:
                return name_part[:available_chars] + "..." + ext
            else:
                return filename[:max_chars-3] + "..."
        else:
            return filename[:max_chars-3] + "..."

    def log_with_timestamp(self, message):
        """Add timestamped message to log"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        
        # Auto-scroll to bottom
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def start_background_model_loading(self):
        """Start loading face recognition models in background"""
        if self._models_loaded or (self.model_loader_thread and self.model_loader_thread.isRunning()):
            return
            
        self.log_with_timestamp("🔄 Loading face recognition models in background...")
        
        # Create and start model loader thread
        self.model_loader_thread = ModelLoaderThread()
        self.model_loader_thread.models_loaded.connect(self.on_models_loaded)
        self.model_loader_thread.loading_progress.connect(self.on_model_loading_progress)
        self.model_loader_thread.loading_error.connect(self.on_model_loading_error)
        self.model_loader_thread.start()
    
    def on_model_loading_progress(self, message):
        """Handle model loading progress updates"""
        # Update status bar
        self.status_bar.showMessage(f"Background: {message}")
        
        # Update button text to show progress
        if "detector" in message.lower():
            self.face_search_btn.setText("⏳ Loading detector...")
        elif "encoder" in message.lower():
            self.face_search_btn.setText("⏳ Loading encoder...")
        elif "success" in message.lower():
            self.face_search_btn.setText("✅ Face Search Ready")
    
    def on_models_loaded(self, face_detector, face_encoder, device, api_base):
        """Handle successful model loading"""
        self._face_detector = face_detector
        self._face_encoder = face_encoder
        self._device = device
        self._api_base = api_base
        self._models_loaded = True
        
        # Update UI
        self.face_search_btn.setText("👤 Search by Face")
        self.face_search_btn.setEnabled(True)
        if hasattr(self, 'face_search_nav_btn'):
            self.face_search_nav_btn.setEnabled(True)

        self.status_bar.showMessage("Ready — Face recognition loaded")
        self.log_with_timestamp("✅ Face recognition models loaded successfully!")
        
        print("✅ Face search models loaded and ready")
    
    def on_model_loading_error(self, error_message):
        """Handle model loading errors"""
        self.log_with_timestamp(f"❌ Model loading failed: {error_message}")
        
        # Update button to show error
        self.face_search_btn.setText("❌ Face Search Unavailable")
        self.face_search_btn.setEnabled(False)
        
        # Show tooltip with error
        self.face_search_btn.setToolTip(f"Face search unavailable: {error_message}")
        
        # Update status
        self.status_bar.showMessage("Face recognition models failed to load")

    def open_face_search(self):
        """OPTIMIZED: Open face search dialog dengan pre-loaded models"""
        self.file_list.clear()
        
        # Check if models are loaded
        if not self._models_loaded:
            # Show loading dialog if models not ready
            self.show_model_loading_dialog()
            return
        
        try:            
            # Disable button ketika dialog aktif
            self.face_search_btn.setText("Loading camera...")
            self.face_search_btn.setEnabled(False)
            self.face_search_btn.setText("👤 Face Search is Opened")

            # Create dialog with pre-loaded models - FAST!
            search_dialog = self.FaceSearchDialogClass(
                face_detector=self._face_detector,
                resnet=self._face_encoder,
                device=self._device,
                api_base=self._api_base,
                parent=self
            )

            
            
            # Connect signals
            search_dialog.search_completed.connect(self.handle_face_search_results)
            self.face_search_btn.setText("👤 Face By Search")
             # Enable button lagi kalau dialog sudah ditutup
            search_dialog.finished.connect(lambda: self.face_search_btn.setEnabled(True))


            # Show dialog - should be fast now
            search_dialog.show()
            QTimer.singleShot(0, search_dialog.post_show_init)
            
        except Exception as e:
            self.log_with_timestamp(f"❌ Error opening face search: {str(e)}")
            self.show_error("Face Search Error", str(e))
    
    def show_model_loading_dialog(self):
        """Show dialog when models are still loading"""
        if not self.model_loader_thread or not self.model_loader_thread.isRunning():
            # If no loading in progress, try to start it
            self.start_background_model_loading()
        
        # Show progress dialog
        self._loading_dialog = QProgressDialog("Loading face recognition models...", "Cancel", 0, 0, self)
        self._loading_dialog.setWindowTitle("Loading Models")
        self._loading_dialog.setModal(True)
        self._loading_dialog.show()
        
        # Connect to model loader signals
        if self.model_loader_thread:
            self.model_loader_thread.loading_progress.connect(self._loading_dialog.setLabelText)
            self.model_loader_thread.models_loaded.connect(self._loading_dialog.close)
            self.model_loader_thread.loading_error.connect(self._loading_dialog.close)
        
        # Handle cancel
        self._loading_dialog.canceled.connect(self.cancel_model_loading)
    
    def cancel_model_loading(self):
        """Cancel model loading if user cancels"""
        if self.model_loader_thread and self.model_loader_thread.isRunning():
            self.model_loader_thread.terminate()
            self.model_loader_thread.wait(2000)
        
        self.log_with_timestamp("⚠️ Model loading cancelled by user")
    

    def show_error(self, title, message):
        """Show error dialog dengan fallback"""
        try:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.critical(self, title, f"{message}\n\nCheck the logs for more details.")
        except Exception:
            # Fallback jika QMessageBox gagal
            print(f"ERROR: {title} - {message}")
    
    def handle_face_search_results(self, results):
        """Handle results from face search with optimized loading - FIXED"""
        print(f"🔍 Explorer received {len(results)} results")
        
        if not results:
            self.log_with_timestamp("❌ Face search: No results found")
            QMessageBox.information(self, "Face Search", "No matching faces found.")
            return
        
        self.log_with_timestamp(f"✅ Face search completed: {len(results)} results found")
        
        # ✅ DEBUG - Print first result structure
        if results:
            print("🔍 First result structure:")
            for key, value in results[0].items():
                print(f"  {key}: {value}")
        
        # Cleanup previous optimizers
        self.cleanup_search_optimizers()
        
        # Group by outlet
        outlet_groups = {}
        for result in results:
            outlet_name = result.get('outlet_name', 'Unknown')
            if outlet_name not in outlet_groups:
                outlet_groups[outlet_name] = []
            outlet_groups[outlet_name].append(result)
        
        print(f"🏪 Outlet groups: {list(outlet_groups.keys())}")
        
        # Setup UI
        self.file_list.clear()
        self.is_search_mode = True
        self.search_results = results
        self.download_btn.setVisible(True)
        self.download_btn.setEnabled(False)
        if hasattr(self, 'checkout_btn'):
            self.checkout_btn.setVisible(True)
            self.checkout_btn.setEnabled(False)

        # Update path display
        if len(outlet_groups) == 1:
            outlet_name = list(outlet_groups.keys())[0]
            result_count = len(list(outlet_groups.values())[0])
            self.path_display.setText(f"🔍 Face Search Results - {outlet_name} ({result_count})")
        else:
            total_results = sum(len(group) for group in outlet_groups.values())
            self.path_display.setText(f"🔍 Face Search Results ({total_results} from {len(outlet_groups)} outlets)")
        
        self.path_display.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {C.PRIMARY}; background: transparent; border: none;")
        
        # Handle multiple outlets with optimization
        if len(outlet_groups) > 1:
            print("📋 Setting up multiple outlet tabs...")
            self.setup_multi_outlet_tabs_optimized(outlet_groups)
        else:
            print("📋 Setting up single outlet view...")
            self.setup_single_outlet_optimized(results)
        
        print(f"✅ UI setup completed. File list count: {self.file_list.count()}")

    def cleanup_search_optimizers(self):
        """Cleanup existing search optimizers"""
        for optimizer in self.search_optimizers:
            if hasattr(optimizer, 'thumbnail_loader'):
                optimizer.thumbnail_loader.cancel()
                optimizer.thumbnail_loader.wait(1000)
        self.search_optimizers.clear()

    
    def setup_single_outlet_optimized(self, results):
        """Setup single outlet with WORKING thumbnail loading"""
        print(f"🏪 Setting up single outlet with {len(results)} results - WITH THUMBNAILS")
        
        if hasattr(self, 'search_tab_widget'):
            self.search_tab_widget.setVisible(False)
        
        self.file_list.setVisible(True)
        self.file_list.clear()
        
        # Use OptimizedSearchResultsWidget for thumbnail loading
        optimizer = OptimizedSearchResultsWidget(self.file_list, self)
        optimizer.populate_results_optimized(results)
        self.search_optimizers.append(optimizer)
        
        print(f"✅ Single outlet populated with thumbnail loading")
        
        # Connect events
        self.file_list.itemDoubleClicked.connect(self._open_search_result)
        self.connect_selection_handlers(self.file_list)

    # ✅ FALLBACK METHOD - BASIC POPULATION
    def populate_results_basic(self, list_widget, results):
        """Basic population without optimization - fallback"""
        print(f"🔄 Using basic population for {len(results)} results")
        
        for i, result in enumerate(results):
            file_path = result.get('file_path', '')
            original_path = result.get('original_path', '')
            thumbnail_path = result.get('thumbnail_path', '')
            similarity = result.get('similarity', 0)
            outlet_name = result.get('outlet_name', 'Unknown')
            filename = result.get('filename', os.path.basename(file_path) if file_path else f'Image_{i+1}')
            
            if not (file_path or original_path):
                continue
            
            # Create item
            item = QListWidgetItem()
            display_name = self.smart_truncate_filename(filename, max_chars=14)
            similarity_percent = similarity * 100
            item.setText(f"{display_name}\n{similarity_percent:.0f}% match")
            
            # Store data
            item.setData(Qt.UserRole, filename)
            item.setData(Qt.UserRole + 1, "search_result")
            item.setData(Qt.UserRole + 2, original_path or file_path)
            item.setData(Qt.UserRole + 3, similarity)
            item.setData(Qt.UserRole + 4, outlet_name)
            item.setData(Qt.UserRole + 5, thumbnail_path) 
            # Default icon
            item.setIcon(self.style().standardIcon(self.style().SP_FileIcon))
            item.setToolTip(f"File: {filename}\nOutlet: {outlet_name}\nSimilarity: {similarity_percent:.1f}%")
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            
            list_widget.addItem(item)
        
        print(f"✅ Basic population completed. Items added: {list_widget.count()}")

    def setup_multi_outlet_tabs_optimized(self, outlet_groups):
        """Setup multiple outlet tabs with HIGHEST SIMILARITY FIRST and thumbnail loading"""
        print(f"🏪 Setting up {len(outlet_groups)} outlet tabs - WITH THUMBNAILS")
        
        self.file_list.setVisible(False)
        
        # Create tab widget  
        if not hasattr(self, 'search_tab_widget'):
            self.search_tab_widget = QTabWidget()
            self.search_tab_widget.setStyleSheet("""
                QTabWidget::pane {
                    background-color: white;
                    border: 1px solid #e0e0e0;
                    border-radius: 8px;
                }
                QTabBar::tab {
                    background-color: #f8f9fa;
                    color: #333;
                    padding: 8px 16px;
                    margin-right: 2px;
                    border-top-left-radius: 6px;
                    border-top-right-radius: 6px;
                }
                QTabBar::tab:selected {
                    background-color: #5e72e4;
                    color: white;
                }
            """)
            self.main_layout.insertWidget(3, self.search_tab_widget)
        
        self.search_tab_widget.clear()
        self.search_tab_widget.setVisible(True)
        
        # ✅ NEW: Calculate highest similarity for each outlet and sort
        outlet_with_max_similarity = []
        
        for outlet_name, outlet_results in outlet_groups.items():
            # Find highest similarity in this outlet
            max_similarity = max((result.get('similarity', 0) for result in outlet_results), default=0)
            outlet_with_max_similarity.append({
                'outlet_name': outlet_name,
                'results': outlet_results,
                'max_similarity': max_similarity,
                'count': len(outlet_results)
            })
            print(f"📊 Outlet '{outlet_name}': {len(outlet_results)} results, max similarity: {max_similarity:.3f}")
        
        # ✅ Sort by highest similarity DESCENDING
        outlet_with_max_similarity.sort(key=lambda x: x['max_similarity'], reverse=True)
        
        print("🎯 Tab order by highest similarity:")
        for i, outlet_info in enumerate(outlet_with_max_similarity):
            print(f"  Tab {i+1}: {outlet_info['outlet_name']} (max: {outlet_info['max_similarity']:.1%})")
        
        # CREATE TABS IN SORTED ORDER WITH THUMBNAIL LOADING
        for outlet_info in outlet_with_max_similarity:
            outlet_name = outlet_info['outlet_name']
            outlet_results = outlet_info['results']
            max_similarity = outlet_info['max_similarity']
            
            print(f"📋 Creating tab: {outlet_name} with {len(outlet_results)} items (max: {max_similarity:.1%})")
            
            # Create list widget
            outlet_list = QListWidget()
            outlet_list.setViewMode(QListView.IconMode)
            outlet_list.setIconSize(QPixmap(100, 100).size())
            outlet_list.setResizeMode(QListView.Adjust)
            outlet_list.setSpacing(10)
            outlet_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
            outlet_list.setWordWrap(True)
            outlet_list.setGridSize(QPixmap(140, 140).size())
            outlet_list.setStyleSheet(self.file_list.styleSheet())
            
            # Use OptimizedSearchResultsWidget for thumbnail loading
            tab_optimizer = OptimizedSearchResultsWidget(outlet_list, self)
            tab_optimizer.populate_results_optimized(outlet_results)
            self.search_optimizers.append(tab_optimizer)
            
            print(f"✅ Added thumbnail loading for {outlet_name} tab")
            
            # Connect events
            outlet_list.itemDoubleClicked.connect(self._open_search_result)
            self.connect_selection_handlers(outlet_list)
            
            # Add tab with similarity info
            tab_label = f"{outlet_name} ({len(outlet_results)}) - {max_similarity:.0%}"
            self.search_tab_widget.addTab(outlet_list, tab_label)
        
        print(f"✅ All tabs created with thumbnail loading in similarity order. Tab count: {self.search_tab_widget.count()}")
   
    def on_tab_changed(self, index):
        """Load tab content when tab is selected (lazy loading) - NEW"""
        if index >= 0 and not self.tab_loaded.get(index, True):
            self.load_tab_content(index)
    
    def load_tab_content(self, tab_index):
        """Load content for specific tab - NEW"""
        if tab_index < 0 or self.tab_loaded.get(tab_index, True):
            return
        
        outlet_list = self.search_tab_widget.widget(tab_index)
        if not outlet_list:
            return
        
        # Get outlet data
        outlet_names = list(self.outlet_data.keys())
        if tab_index >= len(outlet_names):
            return
            
        outlet_name = outlet_names[tab_index]
        outlet_results = self.outlet_data[outlet_name]
        
        print(f"📋 Loading tab content: {outlet_name} ({len(outlet_results)} items)")
        
        # Create optimizer dan populate
        tab_optimizer = OptimizedSearchResultsWidget(outlet_list, self)
        tab_optimizer.populate_results_optimized(outlet_results)
        self.search_optimizers.append(tab_optimizer)
        
        # Mark as loaded
        self.tab_loaded[tab_index] = True
        
        print(f"✅ Tab loaded: {outlet_name}")

    def _open_search_result(self, item):
        """Open search result - CHECK GLOBAL STATE FIRST"""
        if self._preview_opening:
            return

        # RESET global state when user clicks to open new preview
        NavigationPreviewDialog.reset_global_state()
        
        current_list = item.listWidget()
        if not current_list:
            return
            
        all_items = []
        current_index = 0
        
        for i in range(current_list.count()):
            list_item = current_list.item(i)
            
            # Get both URLs
            original_url = list_item.data(Qt.UserRole + 2)  # For download
            thumbnail_url = list_item.data(Qt.UserRole + 5)  # For preview
            filename = list_item.data(Qt.UserRole)
            similarity = list_item.data(Qt.UserRole + 3)
            outlet_name = list_item.data(Qt.UserRole + 4)
            
            if thumbnail_url or original_url:
                all_items.append({
                    'thumbnail': thumbnail_url,  # For display
                    'original': original_url,    # For download
                    'filename': filename,
                    'similarity': similarity,
                    'outlet_name': outlet_name,
                    'index': i
                })
                
                if list_item == item:
                    current_index = len(all_items) - 1
        
        if not all_items:
            self.log_with_timestamp("No items available for preview")
            return
            
        current_item = all_items[current_index]
        self.log_with_timestamp(f"Opening preview: {current_item['filename']} ({current_index + 1} of {len(all_items)})")
        
        # Open preview
        self.open_enhanced_preview(all_items, current_index)

    def open_enhanced_preview(self, items_data, start_index=0):
        """Open navigation preview with selection support"""
        self._preview_opening = True
        try:
            dialog = NavigationPreviewDialog(items_data, start_index, self)
            dialog.download_requested.connect(self.handle_preview_download)
            dialog.exec_()
        except Exception as e:
            self.log_with_timestamp(f"❌ Error opening preview: {str(e)}")
        finally:
            # Delay re-enabling so queued double-click events from rapid navigation are ignored
            QTimer.singleShot(400, lambda: setattr(self, '_preview_opening', False))
    
    def handle_preview_download(self, selected_items_data):
        """Handle download request from preview dialog"""
        try:
            if not selected_items_data:
                QMessageBox.information(self, "Download", "No images selected for download.")
                return
            
            # Choose download directory
            download_dir = QFileDialog.getExistingDirectory(
                self,
                "Choose Download Directory",
                os.path.expanduser("~/Downloads")
            )
            
            if not download_dir:
                return
            
            # Prepare download tasks from preview selection
            download_tasks = []
            for item_info in selected_items_data:
                item_data = item_info['data']
                url = item_data.get('original', '')
                filename = item_data.get('filename', f"image_{item_info['index']}")
                outlet_name = item_data.get('outlet_name', 'unknown_outlet')
                
                if url:
                    download_tasks.append({
                        'url': url,
                        'filename': filename,
                        'outlet_name': outlet_name
                    })
            
            if not download_tasks:
                QMessageBox.warning(self, "Download", "No valid files to download.")
                return
            
            self.log_with_timestamp(f"📥 Starting preview download of {len(download_tasks)} files to {download_dir}")
            
            # Start download worker
            self.start_download_worker(download_tasks, download_dir)
            
        except Exception as e:
            self.log_with_timestamp(f"❌ Error handling preview download: {str(e)}")
            QMessageBox.critical(self, "Download Error", f"Failed to start download:\n{str(e)}")
            

    def on_preview_selection_changed(self, index, is_selected):
        """Handle selection change from preview dialog"""
        # Opsional: sync selection dengan main list jika diperlukan
        print(f"Preview selection changed: Item {index} {'selected' if is_selected else 'deselected'}")
        
        # Update download button state di main window jika perlu
        if hasattr(self, 'download_btn') and self.is_search_mode:
            # Bisa update state berdasarkan preview selection
            pass

    # ✅ NEW METHODS FOR DOWNLOAD FUNCTIONALITY
    def connect_selection_handlers(self, list_widget):
        """Connect selection change handlers for download button updates"""
        list_widget.itemSelectionChanged.connect(self.update_download_button_state)
    
    def update_download_button_state(self):
        """Update download/checkout button states based on selection."""
        if not self.is_search_mode or not hasattr(self, 'download_btn'):
            return
        selected_items = self.get_selected_search_items()
        has_selection = len(selected_items) > 0
        self.download_btn.setEnabled(has_selection)
        if hasattr(self, 'checkout_btn'):
            self.checkout_btn.setEnabled(has_selection)
    
    def get_selected_search_items(self):
        """Get all selected search result items across tabs"""
        selected_items = []
        
        if hasattr(self, 'search_tab_widget') and self.search_tab_widget.isVisible():
            # Multi-outlet mode - check all tabs
            for i in range(self.search_tab_widget.count()):
                tab_list = self.search_tab_widget.widget(i)
                if tab_list:
                    selected_items.extend(tab_list.selectedItems())
        else:
            # Single outlet mode
            selected_items = self.file_list.selectedItems()
        
        # Filter only search result items
        search_items = []
        for item in selected_items:
            if item.data(Qt.UserRole + 1) == "search_result":
                search_items.append(item)
        
        return search_items
    
    def download_selected_files(self):
        """Download selected files from search results"""
        try:
            selected_items = self.get_selected_search_items()
            
            if not selected_items:
                QMessageBox.information(self, "Download", "Please select items to download.")
                return
            
            # Choose download directory
            download_dir = QFileDialog.getExistingDirectory(
                self,
                "Choose Download Directory",
                os.path.expanduser("~/Downloads")
            )
            
            if not download_dir:
                return
            
            # Prepare download tasks
            download_tasks = []
            for item in selected_items:
                url_or_path = item.data(Qt.UserRole + 2)
                filename = item.data(Qt.UserRole) or "unknown_file"
                outlet_name = item.data(Qt.UserRole + 4) or "unknown_outlet"
                
                if url_or_path:
                    download_tasks.append({
                        'url': url_or_path,
                        'filename': filename,
                        'outlet_name': outlet_name
                    })
            
            if not download_tasks:
                QMessageBox.warning(self, "Download", "No valid files to download.")
                return
            
            self.log_with_timestamp(f"📥 Starting download of {len(download_tasks)} files to {download_dir}")
            
            # Start download worker
            self.start_download_worker(download_tasks, download_dir)
            
        except Exception as e:
            self.log_with_timestamp(f"❌ Error starting download: {str(e)}")
            QMessageBox.critical(self, "Download Error", f"Failed to start download:\n{str(e)}")
    
    def start_download_worker(self, download_tasks, download_dir):
        """Start the download worker thread"""
        try:
            # Cancel any existing download
            self.current_download_dir = download_dir 
            if self.download_worker and self.download_worker.isRunning():
                self.download_worker.cancel()
                self.download_worker.wait(3000)
            
            # Create new download worker
            self.download_worker = DownloadWorker(download_tasks, download_dir)
            
            # Connect signals
            self.download_worker.progress_updated.connect(self.on_download_progress)
            self.download_worker.file_completed.connect(self.on_file_downloaded)
            self.download_worker.download_completed.connect(self.on_download_completed)
            self.download_worker.error_occurred.connect(self.on_download_error)
            
            # Show progress bar
            self.progress_bar.setVisible(True)
            self.progress_bar.setValue(0)
            self.progress_bar.setMaximum(len(download_tasks))
            self.progress_label.setText(f"Downloading 0/{len(download_tasks)} files...")
            
            # Disable download button during download
            self.download_btn.setEnabled(False)
            self.download_btn.setText("⏳ Downloading...")
            
            # Start download
            self.download_worker.start()
            
        except Exception as e:
            self.log_with_timestamp(f"❌ Error creating download worker: {str(e)}")
            QMessageBox.critical(self, "Download Error", f"Failed to create download worker:\n{str(e)}")
    
    def on_download_progress(self, completed, total):
        """Handle download progress updates"""
        self.progress_bar.setValue(completed)
        self.progress_label.setText(f"Downloading {completed}/{total} files...")
        
    def on_file_downloaded(self, filename, file_path):
        """Handle individual file download completion"""
        self.log_with_timestamp(f"✅ Downloaded: {filename} -> {file_path}")
        
    def on_download_completed(self, download_dir, total_files):
        """Handle download completion"""
        folder_to_open = self.current_download_dir 
        self.progress_bar.setVisible(False)
        self.progress_label.setText("")
        
        # Re-enable download button
        self.download_btn.setEnabled(True)
        self.download_btn.setText("↓ Download Selected")
        
        self.log_with_timestamp(f"🎉 Download completed! {total_files} files saved to {download_dir}")
        
        # Show completion message
        # reply = QMessageBox.question(
        #     self,
        #     "Download Complete",
        #     f"Successfully downloaded {total_files} files to:\n{folder_to_open}\n\nOpen download folder?",
        #     QMessageBox.Yes | QMessageBox.No
        # )
        
        # if reply == QMessageBox.Yes:
        #     try:
        #         import subprocess
        #         import platform
                
        #         if platform.system() == "Windows":
        #             subprocess.run(["explorer", folder_to_open])
        #         elif platform.system() == "Darwin":  # macOS
        #             subprocess.run(["open", folder_to_open])
        #         else:  # Linux
        #             subprocess.run(["xdg-open", folder_to_open])
        #     except Exception as e:
        #         self.log_with_timestamp(f"❌ Could not open folder: {str(e)}")
    
    def on_download_error(self, error_message):
        """Handle download errors"""
        self.progress_bar.setVisible(False)
        self.progress_label.setText("")
        
        # Re-enable download button
        self.download_btn.setEnabled(True)
        self.download_btn.setText("↓ Download Selected")
        
        self.log_with_timestamp(f"❌ Download error: {error_message}")
        QMessageBox.critical(self, "Download Error", f"Download failed:\n{error_message}")
    
    def exit_search_mode(self):
        """Exit search mode and return to normal browsing"""
        self.is_search_mode = False
        self.search_results = None
        
        # Cancel any ongoing download
        if self.download_worker and self.download_worker.isRunning():
            self.download_worker.cancel()
            self.download_worker.wait(3000)
        
        if hasattr(self, 'search_tab_widget'):
            self.search_tab_widget.setVisible(False)
        
        self.download_btn.setVisible(False)
        if hasattr(self, 'checkout_btn'):
            self.checkout_btn.setVisible(False)

        self._show_gallery()
        
        # Restore normal path display style
        self.path_display.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {C.TEXT}; background: transparent; border: none;")
        
        self.log_with_timestamp("🔙 Exited face search mode")

    def apply_modern_theme(self):
        from ui.theme import setup_fonts
        setup_fonts()
        self.setStyleSheet(GLOBAL_QSS)

    # ── Checkout ──────────────────────────────────────────────────────────────

    def _init_checkout(self):
        """Create checkout panel and add it to content_stack (index 1)."""
        from ui.checkout_panel import CheckoutPanel
        self.checkout_panel = CheckoutPanel(self)
        self.checkout_panel.back_to_gallery.connect(self._show_gallery)
        self.checkout_panel.transaction_done.connect(self._on_transaction_done)
        self.content_stack.addWidget(self.checkout_panel)  # index 1

    def open_checkout(self):
        """Collect selected items + their cached thumbnails, open checkout panel."""
        selected = self.get_selected_search_items()
        if not selected:
            return

        # Build item list in NavigationPreviewDialog format
        items = []
        for item in selected:
            items.append({
                "thumbnail":   item.data(Qt.UserRole + 5),
                "original":    item.data(Qt.UserRole + 2),
                "filename":    item.data(Qt.UserRole)     or "Unknown",
                "similarity":  item.data(Qt.UserRole + 3) or 0,
                "outlet_name": item.data(Qt.UserRole + 4) or "",
            })

        # Collect all thumbnail pixmaps from active search optimizers
        cache = {}
        for optimizer in self.search_optimizers:
            cache.update(optimizer.thumbnail_cache)

        self.checkout_panel.open(items, cache)
        self.content_stack.setCurrentIndex(1)   # show checkout panel
        self.path_display.setText("🛒  Checkout")
        self.path_display.setStyleSheet(
            f"font-size: 15px; font-weight: 600; color: {C.WARNING}; background: transparent; border: none;"
        )

    def _show_gallery(self):
        """Return content_stack to the gallery (file_list)."""
        if hasattr(self, 'content_stack'):
            self.content_stack.setCurrentIndex(0)
        self.file_list.setVisible(True)

    def _on_transaction_done(self, tx: dict):
        self.log_with_timestamp(
            f"✅ Transaction {tx.get('kode_transaksi')} completed — {tx.get('total', 0):,} IDR"
        )

    def closeEvent(self, event):
        """Handle application close - UPDATED"""
        # Cleanup search optimizers
        self.cleanup_search_optimizers()
        
        # Cancel any ongoing download
        if self.download_worker:
            self.download_worker.cancel()
            self.download_worker.terminate()
            self.download_worker.wait(3000)
        
        # Wait for running workers to complete
        self.threadpool.waitForDone(3000)  # 3 second timeout
        event.accept()