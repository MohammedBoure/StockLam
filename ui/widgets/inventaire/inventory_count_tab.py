import json
import logging
import random
import string
import datetime
from decimal import Decimal

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QMenu,
)

from ui.formatting import format_money, format_quantity

from .inventory_count_scan_dialog import InventoryCountScanDialog


INVENTORY_STYLE = """
QWidget#inventoryCountPage {
    background: #f5f7fb;
    color: #243447;
}
QFrame#inventorySidebar,
QFrame#inventoryFilters {
    background: #ffffff;
    border: 1px solid #dfe6ee;
    border-radius: 8px;
}
QLabel#inventoryContext {
    color: #607080;
    font-size: 12px;
    font-weight: 700;
}
QLabel#sidebarSectionTitle {
    color: #607080;
    font-size: 12px;
    font-weight: 800;
}
QPushButton {
    background: #eef3f7;
    border: 1px solid #cfd9e2;
    border-radius: 5px;
    color: #243447;
    font-size: 13px;
    font-weight: 800;
    min-height: 32px;
    padding: 5px 9px;
    text-align: left;
}
QPushButton:hover {
    background: #e2ebf2;
}
QPushButton:disabled {
    background: #f4f6f8;
    border-color: #d8e0e8;
    color: #95a5a6;
}
QLineEdit,
QComboBox,
QTextEdit {
    background: #ffffff;
    border: 1px solid #cfd9e2;
    border-radius: 5px;
    color: #243447;
    min-height: 26px;
    padding: 4px 7px;
}
QTableWidget {
    background: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #dfe6ee;
    gridline-color: #edf1f5;
    selection-background-color: #d7f0ee;
    selection-color: #1f2d3d;
    font-size: 12px;
}
QHeaderView::section {
    background: #eef3f7;
    border: 0;
    border-right: 1px solid #dfe6ee;
    border-bottom: 1px solid #dfe6ee;
    color: #52616f;
    font-size: 12px;
    font-weight: 800;
    padding: 6px 8px;
}
QSplitter::handle {
    background: #dfe6ee;
}
QSplitter::handle:horizontal {
    width: 5px;
}
QSplitter::handle:vertical {
    height: 5px;
}
QFrame#summaryRow {
    background: #ffffff;
    border: none;
}
QLabel#summaryTitle {
    color: #52616f;
    font-size: 13px;
    font-weight: 800;
}
QLabel#summaryValue {
    color: #243447;
    font-size: 13px;
    font-weight: 800;
}
"""


class NewInventorySessionDialog(QDialog):
    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.scope_options = {
            "ALL": [],
            "LOCATION": [],
            "FAMILY": [],
            "PRODUCT": [],
        }
        self.product_search_limit = 80
        self.product_search_min_chars = 2
        self.setWindowTitle("Nouvelle session inventaire")
        self.setMinimumWidth(480)
        self.resize(620, 420)
        self.setStyleSheet(INVENTORY_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Inventaire mensuel")
        form.addRow("Nom", self.name_input)

        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["ALL", "LOCATION", "FAMILY", "PRODUCT"])
        self.scope_combo.currentTextChanged.connect(self.update_scope_selector)
        form.addRow("Scope", self.scope_combo)

        self.scope_selector = QComboBox()
        self.scope_selector.setEditable(True)
        self.scope_selector.setInsertPolicy(QComboBox.NoInsert)
        self.scope_selector.setMinimumWidth(320)
        self.scope_selector.lineEdit().setPlaceholderText("Rechercher et choisir...")
        completer = self.scope_selector.completer()
        if completer:
            completer.setCompletionMode(QCompleter.PopupCompletion)
            completer.setFilterMode(Qt.MatchContains)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.scope_selector.lineEdit().textEdited.connect(self.schedule_scope_search)
        form.addRow("Choix", self.scope_selector)

        self.scope_search_timer = QTimer(self)
        self.scope_search_timer.setSingleShot(True)
        self.scope_search_timer.timeout.connect(self.load_product_scope_options)

        self.notes_input = QTextEdit()
        self.notes_input.setFixedHeight(80)
        form.addRow("Notes", self.notes_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.load_scope_options()
        self.update_scope_selector(self.scope_combo.currentText())

    def load_scope_options(self):
        if not self.data_manager:
            return

        try:
            locations = self.data_manager.locations.get_all_locations()
            self.scope_options["LOCATION"] = [
                (loc.get("Location_Name") or f"Location #{loc.get('Location_ID')}", loc.get("Location_ID"))
                for loc in locations
                if loc.get("Location_ID") is not None
            ]
        except Exception as exc:
            logging.error(f"Unable to load inventory scope locations: {exc}", exc_info=True)

        try:
            families = self.data_manager.families.get_all_families()
            self.scope_options["FAMILY"] = [
                (family.get("Family_Name") or f"Family #{family.get('Family_ID')}", family.get("Family_ID"))
                for family in families
                if family.get("Family_ID") is not None
            ]
        except Exception as exc:
            logging.error(f"Unable to load inventory scope families: {exc}", exc_info=True)

        self.scope_options["PRODUCT"] = []

    def _product_scope_label(self, product):
        name = product.get("Product_Name") or f"Product #{product.get('Product_ID')}"
        family = product.get("Family_Name") or "-"
        barcode = product.get("Barcode") or product.get("Manuf_Cat_No") or "-"
        return f"{name} | {family} | {barcode}"

    def _populate_scope_selector(self, options, preserve_text=None):
        self.scope_selector.blockSignals(True)
        self.scope_selector.clear()
        for label, value in options:
            self.scope_selector.addItem(label, value)
        self.scope_selector.setCurrentIndex(-1)
        if preserve_text is not None:
            self.scope_selector.lineEdit().setText(preserve_text)
        self.scope_selector.blockSignals(False)

    def schedule_scope_search(self, text):
        if self.scope_combo.currentText() != "PRODUCT":
            return

        search_text = text.strip()
        if len(search_text) < self.product_search_min_chars:
            self.scope_search_timer.stop()
            self.scope_options["PRODUCT"] = []
            return

        self.scope_search_timer.start(280)

    def load_product_scope_options(self):
        if not self.data_manager or self.scope_combo.currentText() != "PRODUCT":
            return

        search_text = self.scope_selector.currentText().strip()
        if len(search_text) < self.product_search_min_chars:
            return

        try:
            products = self.data_manager.products.search_products(search_text, limit=self.product_search_limit)
            self.scope_options["PRODUCT"] = [
                (self._product_scope_label(product), product.get("Product_ID"))
                for product in products
                if product.get("Product_ID") is not None
            ]
            self._populate_scope_selector(self.scope_options["PRODUCT"], preserve_text=search_text)
            if self.scope_options["PRODUCT"]:
                self.scope_selector.showPopup()
        except Exception as exc:
            logging.error(f"Unable to search inventory scope products: {exc}", exc_info=True)

    def update_scope_selector(self, scope_type):
        self.scope_selector.clear()
        if scope_type == "ALL":
            self.scope_selector.addItem("Tout le stock", None)
            self.scope_selector.setEnabled(False)
            return

        self.scope_selector.setEnabled(True)
        if scope_type == "PRODUCT":
            self.scope_options["PRODUCT"] = []
            self.scope_selector.lineEdit().setPlaceholderText("Tapez au moins 2 caracteres...")
            self.scope_selector.setCurrentIndex(-1)
            return

        self.scope_selector.lineEdit().setPlaceholderText("Rechercher et choisir...")
        for label, value in self.scope_options.get(scope_type, []):
            self.scope_selector.addItem(label, value)
        self.scope_selector.setCurrentIndex(-1)

    def selected_scope_id(self):
        scope_type = self.scope_combo.currentText()
        if scope_type == "ALL":
            return None

        text = self.scope_selector.currentText().strip()
        if not text:
            return None

        exact_index = self.scope_selector.findText(text, Qt.MatchFixedString)
        if exact_index < 0:
            return None
        return self.scope_selector.itemData(exact_index)

    def values(self):
        return {
            "name": self.name_input.text().strip(),
            "scope_type": self.scope_combo.currentText(),
            "scope_id": self.selected_scope_id(),
            "notes": self.notes_input.toPlainText().strip() or None,
        }


class SummaryCard(QFrame):
    def __init__(self, title, accent="#007572"):
        super().__init__()
        self.setObjectName("summaryRow")
        self.setMinimumHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(6)

        self.title_label = QLabel(f"{title}:")
        self.title_label.setObjectName("summaryTitle")
        self.value_label = QLabel("0")
        self.value_label.setObjectName("summaryValue")
        self.value_label.setStyleSheet(f"color: {accent};")
        layout.addWidget(self.title_label)
        layout.addStretch()
        layout.addWidget(self.value_label)

    def set_value(self, value):
        self.value_label.setText(str(value))


class InventoryCountTab(QWidget):
    def __init__(self, data_manager, current_user=None):
        super().__init__()
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self.current_session_id = None
        self.current_session = None
        self.sessions = []
        self.init_ui()
        self.apply_permissions()
        self.load_sessions()

    def init_ui(self):
        self.setObjectName("inventoryCountPage")
        self.setStyleSheet(INVENTORY_STYLE)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        main_splitter = QSplitter(Qt.Horizontal)
        main_splitter.setChildrenCollapsible(False)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        tables_splitter = QSplitter(Qt.Vertical)
        tables_splitter.setChildrenCollapsible(False)

        self.sessions_table = QTableWidget(0, 6)
        self.sessions_table.setHorizontalHeaderLabels([
            "ID Session",
            "Nom Session",
            "Cible (Scope)",
            "Statut",
            "Débutée le",
            "Créée par",
        ])
        self.sessions_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sessions_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sessions_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.sessions_table.customContextMenuRequested.connect(self.show_session_context_menu)
        self.sessions_table.itemSelectionChanged.connect(self.load_current_session)
        self.sessions_table.itemDoubleClicked.connect(self.open_scan_dialog)
        self._configure_sessions_table()
        tables_splitter.addWidget(self.sessions_table)

        lines_panel = QWidget()
        lines_layout = QVBoxLayout(lines_panel)
        lines_layout.setContentsMargins(0, 0, 0, 0)
        lines_layout.setSpacing(6)

        quick_bar = QHBoxLayout()
        quick_bar.setContentsMargins(0, 0, 0, 0)
        quick_bar.setSpacing(6)
        quick_label = QLabel("Code-barres rapide:")
        quick_label.setObjectName("summaryTitle")
        self.quick_barcode_input = QLineEdit()
        self.quick_barcode_input.setPlaceholderText(
            "Scanner ou saisir un code-barres + Entrée pour atteindre et corriger le produit..."
        )
        self.quick_barcode_input.returnPressed.connect(self.quick_find_and_edit_by_barcode)
        self.btn_quick_barcode = QPushButton("Corriger")
        self.btn_quick_barcode.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_quick_barcode.setStyleSheet("text-align: center; padding: 5px 14px;")
        self.btn_quick_barcode.clicked.connect(self.quick_find_and_edit_by_barcode)
        quick_bar.addWidget(quick_label)
        quick_bar.addWidget(self.quick_barcode_input, 1)
        quick_bar.addWidget(self.btn_quick_barcode)
        lines_layout.addLayout(quick_bar)

        self.lines_table = QTableWidget(0, 11)
        self.lines_table.setHorizontalHeaderLabels([
            "Produit",
            "Code-barres",
            "Lot",
            "Expiration",
            "Emplacement",
            "Stock\nProgrammé",
            "Stock\nActuel",
            "Stock\nCompté",
            "Écart",
            "Statut",
            "Commentaire",
        ])
        self.lines_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lines_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.lines_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lines_table.customContextMenuRequested.connect(self.show_line_context_menu)
        self._configure_lines_table()
        lines_layout.addWidget(self.lines_table)
        tables_splitter.addWidget(lines_panel)
        tables_splitter.setStretchFactor(0, 2)
        tables_splitter.setStretchFactor(1, 3)
        left_layout.addWidget(tables_splitter)

        sidebar = QFrame()
        sidebar.setObjectName("inventorySidebar")
        sidebar.setMinimumWidth(200)
        sidebar.setMaximumWidth(250)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(10, 10, 10, 10)
        sidebar_layout.setSpacing(10)

        self.btn_new = QPushButton("Nouvelle session")
        self.btn_scan = QPushButton("Scanner")
        self.btn_refresh_snapshot = QPushButton("Actualiser le stock")
        self.btn_refresh_snapshot.setToolTip(
            "Met à jour la colonne Stock Programmé depuis le stock actuel sans effacer les quantités déjà comptées."
        )
        self.btn_refresh = QPushButton("Actualiser")

        self.btn_new.clicked.connect(self.create_session)
        self.btn_scan.clicked.connect(self.open_scan_dialog)
        self.btn_refresh_snapshot.clicked.connect(self.refresh_snapshot)
        self.btn_refresh.clicked.connect(self.load_sessions)

        action_buttons = (
            self.btn_new,
            self.btn_scan,
            self.btn_refresh_snapshot,
            self.btn_refresh,
        )
        for button in action_buttons:
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            sidebar_layout.addWidget(button)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setLineWidth(2)
        separator.setStyleSheet("background: #dfe6ee; min-height: 1px;")
        sidebar_layout.addWidget(separator)

        self.summary_cards = {
            "OK": SummaryCard("OK", "#238b55"),
            "SHORT": SummaryCard("Manquant", "#c0392b"),
            "EXCESS": SummaryCard("Excédent", "#d68910"),
            "NOT_COUNTED": SummaryCard("Non compté", "#607080"),
            "UNKNOWN": SummaryCard("Inconnu", "#8e44ad"),
            "MODIFIED": SummaryCard("Stock modifié", "#b9770e"),
            "Estimated_Variance_Value": SummaryCard("Valeur écart", "#007572"),
        }
        for card in self.summary_cards.values():
            sidebar_layout.addWidget(card)

        filters_frame = QFrame()
        filters_frame.setObjectName("inventoryFilters")
        filters_layout = QVBoxLayout(filters_frame)
        filters_layout.setContentsMargins(8, 8, 8, 8)
        filters_layout.setSpacing(6)
        
        self.year_filter = QComboBox()
        current_year = datetime.datetime.now().year
        self.year_filter.addItems([str(current_year), str(current_year - 1), str(current_year - 2), "Toutes les années"])
        self.year_filter.currentTextChanged.connect(self.load_sessions)
        filters_layout.addWidget(QLabel("Sessions (Année):"))
        filters_layout.addWidget(self.year_filter)

        filters_layout.addSpacing(4)
        filters_layout.addWidget(QLabel("Recherche lignes:"))
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Recherche")
        self.search_input.textChanged.connect(self.load_lines)
        filters_layout.addWidget(self.search_input)

        self.status_filter = QComboBox()
        self.status_filter.addItems([
            "Tous",
            "Stock modifié",
            "OK",
            "Manquant",
            "Excédent",
            "Non compté",
            "Inconnu",
        ])
        self.status_filter.currentTextChanged.connect(self.load_lines)
        filters_layout.addWidget(self.status_filter)
        sidebar_layout.addSpacing(4)
        sidebar_layout.addWidget(filters_frame)

        self.session_context_label = QLabel("Aucune session")
        self.session_context_label.setObjectName("inventoryContext")
        self.session_context_label.setWordWrap(True)
        sidebar_layout.addWidget(self.session_context_label)
        sidebar_layout.addStretch()

        main_splitter.addWidget(left_panel)
        main_splitter.addWidget(sidebar)
        main_splitter.setStretchFactor(0, 1)
        main_splitter.setStretchFactor(1, 0)
        main_splitter.setSizes([1000, 220])
        layout.addWidget(main_splitter)

    def _configure_table(self, table):
        table.setAlternatingRowColors(True)
        table.setShowGrid(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(28)
        table.horizontalHeader().setHighlightSections(False)
        table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table.setWordWrap(False)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)

    def _configure_sessions_table(self):
        self._configure_table(self.sessions_table)
        header = self.sessions_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

    def _configure_lines_table(self):
        self._configure_table(self.lines_table)
        header = self.lines_table.horizontalHeader()
        header.setMinimumHeight(42)
        header.setMinimumSectionSize(84)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, 10):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(10, QHeaderView.Stretch)

    def _manager(self):
        return getattr(self.data_manager, "inventory_counts", None)

    def _user_id(self):
        return self.current_user.get("User_ID") or self.current_user.get("id")

    def has_action(self, permission_key):
        permissions = self.current_user.get("Permissions", {})
        if isinstance(permissions, str):
            try:
                permissions = json.loads(permissions)
            except json.JSONDecodeError:
                permissions = []
        if isinstance(permissions, dict):
            return bool(permissions.get(permission_key))
        if isinstance(permissions, list):
            return permission_key in permissions
        return False

    def apply_permissions(self):
        permission_map = (
            ("btn_new", "act_inventory_create"),
            ("btn_scan", "act_inventory_scan"),
            ("btn_refresh_snapshot", "act_inventory_scan"),
            ("btn_export", "act_inventory_export"),
        )
        for button_name, permission in permission_map:
            button = getattr(self, button_name, None)
            if button is not None:
                button.setVisible(self.has_action(permission))

    def _set_row(self, table, row_index, values):
        table.insertRow(row_index)
        for column_index, value in enumerate(values):
            item = QTableWidgetItem("" if value is None else str(value))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            table.setItem(row_index, column_index, item)

    def _selected_session_id(self):
        row = self.sessions_table.currentRow()
        if row < 0:
            return None
        item = self.sessions_table.item(row, 0)
        try:
            return int(item.text())
        except (AttributeError, TypeError, ValueError):
            return None

    def _set_buttons_for_session(self):
        has_session = self.current_session_id is not None
        status = (self.current_session or {}).get("Status")
        is_open = status in {"Counting", "Review"}
        
        status_tr = {
            "Counting": "En cours",
            "Review": "Terminée",
            "Applied": "Appliquée",
            "Cancelled": "Annulée"
        }
        display_status = status_tr.get(status, status) if status else "-"
        
        if has_session:
            name = (self.current_session or {}).get("Session_Name") or f"Session #{self.current_session_id}"
            
            scope_type = (self.current_session or {}).get("Scope_Type")
            scope_detail = "Global"
            if scope_type == "LOCATION":
                scope_detail = f"Emplacement: {(self.current_session or {}).get('Location_Name') or '-'}"
            elif scope_type == "FAMILY":
                scope_detail = f"Famille: {(self.current_session or {}).get('Family_Name') or '-'}"
            elif scope_type == "PRODUCT":
                scope_detail = f"Produit: {(self.current_session or {}).get('Product_Name') or '-'}"
                
            self.session_context_label.setText(f"#{self.current_session_id} - {name} ({scope_detail}) - {display_status}")
        else:
            self.session_context_label.setText("Aucune session")
        self.btn_scan.setEnabled(has_session and is_open)
        self.btn_refresh_snapshot.setEnabled(has_session and is_open)
        self.quick_barcode_input.setEnabled(has_session)
        self.btn_quick_barcode.setVisible(self.has_action("act_inventory_scan"))
        self.btn_quick_barcode.setEnabled(has_session and is_open)

    def load_sessions(self):
        manager = self._manager()
        self.sessions_table.setRowCount(0)
        self.lines_table.setRowCount(0)
        self.current_session_id = None
        self.current_session = None
        self.refresh_summary()
        if not manager:
            QMessageBox.warning(self, "Inventaire", "Le gestionnaire d'inventaire n'est pas disponible.")
            self._set_buttons_for_session()
            return

        try:
            year = self.year_filter.currentText()
            self.sessions = manager.get_sessions(limit=100, year=year)
        except Exception as exc:
            logging.error(f"Unable to load inventory count sessions: {exc}", exc_info=True)
            QMessageBox.warning(self, "Inventaire", f"Impossible de charger les sessions:\n{exc}")
            self.sessions = []

        for row_index, session in enumerate(self.sessions):
            status_tr = {
                "Counting": "En cours",
                "Review": "Terminée",
                "Applied": "Appliquée",
                "Cancelled": "Annulée"
            }
            display_status = status_tr.get(session.get("Status"), session.get("Status"))
            
            scope_type = session.get("Scope_Type")
            scope_detail = "Global"
            if scope_type == "LOCATION":
                scope_detail = f"Emplacement: {session.get('Location_Name') or '-'}"
            elif scope_type == "FAMILY":
                scope_detail = f"Famille: {session.get('Family_Name') or '-'}"
            elif scope_type == "PRODUCT":
                scope_detail = f"Produit: {session.get('Product_Name') or '-'}"
            
            self._set_row(
                self.sessions_table,
                row_index,
                [
                    session.get("Session_ID"),
                    session.get("Session_Name"),
                    scope_detail,
                    display_status,
                    session.get("Started_At"),
                    session.get("Created_By_Name") or "",
                ],
            )
        self._set_buttons_for_session()

    def load_current_session(self):
        self.current_session_id = self._selected_session_id()
        self.current_session = None
        if self.current_session_id:
            for session in self.sessions:
                if int(session.get("Session_ID")) == self.current_session_id:
                    self.current_session = session
                    break
        self.load_lines()
        self.refresh_summary()
        self._set_buttons_for_session()

    def load_lines(self):
        manager = self._manager()
        self.lines_table.setRowCount(0)
        if not manager or not self.current_session_id:
            return

        status_text = self.status_filter.currentText()
        status_map = {
            "Tous": None,
            "Stock modifié": "MODIFIED",
            "OK": "OK",
            "Manquant": "SHORT",
            "Excédent": "EXCESS",
            "Non compté": "NOT_COUNTED",
            "Inconnu": "UNKNOWN"
        }
        status = status_map.get(status_text)
        search = self.search_input.text().strip() or None

        try:
            lines = manager.get_session_lines(self.current_session_id, status=status, search=search)
        except Exception as exc:
            logging.error(f"Unable to load inventory count lines: {exc}", exc_info=True)
            QMessageBox.warning(self, "Inventaire", f"Impossible de charger les lignes:\n{exc}")
            return

        status_colors = {
            "OK": "#238b55",
            "SHORT": "#c0392b",
            "EXCESS": "#d68910",
            "NOT_COUNTED": "#607080",
            "UNKNOWN": "#8e44ad",
        }
        for row_index, line in enumerate(lines):
            raw_status = line.get("Line_Status")
            status_line_tr = {
                "OK": "OK",
                "SHORT": "Manquant",
                "EXCESS": "Excédent",
                "NOT_COUNTED": "Non compté",
                "UNKNOWN": "Inconnu"
            }
            display_line_status = status_line_tr.get(raw_status, raw_status)
            
            live_qty_raw = line.get("Quantity_Current")
            snapshot_qty_raw = line.get("Program_Qty_Snapshot")
            is_unknown = raw_status == "UNKNOWN"
            live_qty_display = "-" if is_unknown or live_qty_raw is None else format_quantity(live_qty_raw)
            is_modified = bool(line.get("Stock_Modified"))
            if not is_modified and not is_unknown and live_qty_raw is not None:
                try:
                    is_modified = Decimal(str(live_qty_raw)) != Decimal(str(snapshot_qty_raw or 0))
                except Exception:
                    is_modified = False

            self._set_row(
                self.lines_table,
                row_index,
                [
                    line.get("Product_Name"),
                    line.get("Internal_Barcode"),
                    line.get("Lot_Number"),
                    line.get("Expiry_Date"),
                    line.get("Location_Name"),
                    format_quantity(snapshot_qty_raw),
                    live_qty_display,
                    format_quantity(line.get("Counted_Qty")),
                    format_quantity(line.get("Difference_Qty")),
                    display_line_status,
                    line.get("Comment"),
                ],
            )
            if is_modified:
                for col_idx in range(self.lines_table.columnCount()):
                    cell_item = self.lines_table.item(row_index, col_idx)
                    if cell_item:
                        cell_item.setBackground(QColor("#fff8e6"))
                live_item = self.lines_table.item(row_index, 6)
                if live_item:
                    live_item.setForeground(QColor("#b9770e"))
                    font = live_item.font()
                    font.setBold(True)
                    live_item.setFont(font)
                    live_item.setToolTip(
                        "Le stock actuel a changé depuis le début de la session — veuillez recompter ce produit."
                    )
            status_item = self.lines_table.item(row_index, 9)
            if status_item and raw_status in status_colors:
                status_item.setForeground(QColor(status_colors[raw_status]))
                font = status_item.font()
                font.setBold(True)
                status_item.setFont(font)
            # Attach Line_ID and raw line dict to the first item for easy retrieval
            first_item = self.lines_table.item(row_index, 0)
            if first_item:
                first_item.setData(Qt.UserRole, line.get("Line_ID"))
                first_item.setData(Qt.UserRole + 1, line)

    def refresh_summary(self):
        for card in self.summary_cards.values():
            card.set_value("0")
        manager = self._manager()
        if not manager or not self.current_session_id:
            return

        try:
            summary = manager.get_session_summary(self.current_session_id)
        except Exception as exc:
            logging.error(f"Unable to refresh inventory count summary: {exc}", exc_info=True)
            return

        for key, card in self.summary_cards.items():
            value = summary.get(key, 0)
            if key == "Estimated_Variance_Value":
                value = format_money(value)
            elif isinstance(value, Decimal):
                value = format_quantity(value)
            card.set_value(value)

    def create_session(self):
        manager = self._manager()
        if not manager:
            QMessageBox.warning(self, "Inventaire", "Le gestionnaire d'inventaire n'est pas disponible.")
            return

        dialog = NewInventorySessionDialog(self.data_manager, self)
        if dialog.exec() != QDialog.Accepted:
            return

        values = dialog.values()
        if not values["name"]:
            QMessageBox.warning(self, "Inventaire", "Le nom de la session est obligatoire.")
            return
        if values["scope_type"] != "ALL" and values["scope_id"] is None:
            QMessageBox.warning(self, "Inventaire", "Veuillez choisir un element valide pour le scope.")
            return

        session_id = manager.create_session(
            values["name"],
            scope_type=values["scope_type"],
            scope_id=values["scope_id"],
            created_by=self._user_id(),
            notes=values["notes"],
        )
        if not session_id:
            QMessageBox.warning(self, "Inventaire", "Impossible de creer la session.")
            return

        QMessageBox.information(self, "Inventaire", f"Session creee: #{session_id}")
        self.load_sessions()
        self._select_session(session_id)

    def _select_session(self, session_id):
        for row in range(self.sessions_table.rowCount()):
            item = self.sessions_table.item(row, 0)
            if item and item.text() == str(session_id):
                self.sessions_table.selectRow(row)
                break

    def open_scan_dialog(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            QMessageBox.warning(self, "Inventaire", "Selectionnez une session.")
            return
        status = (self.current_session or {}).get("Status")
        if status not in {"Counting", "Review"}:
            QMessageBox.warning(self, "Inventaire", "Cette session n'est pas ouverte au comptage.")
            return
        session_id = self.current_session_id
        dialog = InventoryCountScanDialog(
            self.data_manager,
            session_id,
            self.current_user,
            self,
            session_info=self.current_session,
        )
        dialog.scan_recorded.connect(self.on_scan_recorded)
        dialog.exec()
        self.current_session_id = session_id
        self.load_sessions()
        self._select_session(session_id)
        self.load_lines()
        self.refresh_summary()

    def on_scan_recorded(self):
        self.load_lines()
        self.refresh_summary()

    def refresh_snapshot(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            return
        if (self.current_session or {}).get("Status") not in {"Counting", "Review"}:
            QMessageBox.warning(
                self,
                "Inventaire",
                "Seules les sessions ouvertes peuvent être actualisées depuis le stock actuel.",
            )
            return

        msg = QMessageBox(self)
        msg.setWindowTitle("Actualiser le stock programmé")
        msg.setIcon(QMessageBox.Question)
        msg.setText(
            "Mettre à jour la colonne « Stock Programmé » à partir du stock actuel ?\n"
            "Les quantités déjà comptées et l'historique des scans seront conservés."
        )
        btn_uncounted = msg.addButton("Non comptés uniquement", QMessageBox.AcceptRole)
        btn_all = msg.addButton("Toutes les lignes", QMessageBox.ActionRole)
        msg.addButton("Annuler", QMessageBox.RejectRole)
        msg.setDefaultButton(btn_uncounted)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_uncounted:
            only_uncounted = True
        elif clicked == btn_all:
            only_uncounted = False
        else:
            return

        session_id = self.current_session_id
        try:
            result = manager.refresh_snapshot_quantities(session_id, only_uncounted=only_uncounted)
        except Exception as exc:
            logging.error(f"Unable to refresh inventory snapshot: {exc}", exc_info=True)
            QMessageBox.critical(self, "Inventaire", f"Erreur lors de l'actualisation : {exc}")
            return

        if not result.get("success"):
            QMessageBox.warning(self, "Inventaire", result.get("message") or "Échec de l'actualisation.")
            return

        QMessageBox.information(self, "Inventaire", result.get("message") or "Stock programmé actualisé.")
        self.load_sessions()
        self._select_session(session_id)
        self.load_lines()
        self.refresh_summary()

    def _confirm_sensitive_action(self, title, action_text):
        alphabet = "".join(ch for ch in string.ascii_uppercase if ch not in "IO")
        code = "".join(random.choice(alphabet) for _ in range(3))
        prompt = (
            f"{action_text}\n\n"
            f"Pour confirmer, tapez exactement ce code de 3 lettres : {code}"
        )
        typed, accepted = QInputDialog.getText(self, title, prompt, QLineEdit.Normal, "")
        if not accepted:
            return False
        if typed.strip().upper() != code:
            QMessageBox.warning(
                self,
                title,
                "Code de confirmation incorrect. Operation annulee.",
            )
            return False
        return True

    def show_session_context_menu(self, position):
        row = self.sessions_table.rowAt(position.y())
        if row < 0:
            return
        
        self.sessions_table.selectRow(row)
        session_id = self._selected_session_id()
        if not session_id:
            return

        status = (self.current_session or {}).get("Status")
        
        menu = QMenu(self)
        
        if status == "Counting":
            action_review = menu.addAction("✅ Marquer comme terminée")
            action_review.triggered.connect(self.mark_review)
            
        if status in {"Counting", "Review"}:
            if self.has_action("act_inventory_apply"):
                action_apply = menu.addAction("📦 Appliquer l'inventaire")
                action_apply.triggered.connect(self.apply_session)
            
        menu.addSeparator()
        
        action_delete = menu.addAction("🗑️ Supprimer la session")
        action_delete.triggered.connect(lambda: self.delete_session(session_id))
        
        menu.exec(self.sessions_table.viewport().mapToGlobal(position))

    def show_line_context_menu(self, position):
        row = self.lines_table.rowAt(position.y())
        if row < 0:
            return
            
        self.lines_table.selectRow(row)
        
        status = (self.current_session or {}).get("Status")
        if status not in {"Counting", "Review"} or not self.has_action("act_inventory_scan"):
            return
            
        first_item = self.lines_table.item(row, 0)
        if not first_item:
            return
            
        line_id = first_item.data(Qt.UserRole)
        if not line_id:
            return
            
        menu = QMenu(self)
        action_edit = menu.addAction("✏️ Corriger la quantité comptée")
        action_edit.triggered.connect(lambda: self.edit_line_quantity(line_id, row))
        
        menu.exec(self.lines_table.viewport().mapToGlobal(position))

    def _select_line_in_table(self, line_id):
        for row in range(self.lines_table.rowCount()):
            item = self.lines_table.item(row, 0)
            if item and item.data(Qt.UserRole) == line_id:
                self.lines_table.selectRow(row)
                self.lines_table.scrollToItem(item, QAbstractItemView.PositionAtCenter)
                return row
        return -1

    def _choose_line_for_quick_barcode(self, lines, barcode):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Choisir l'emplacement / le lot — {barcode}")
        dialog.setMinimumSize(820, 320)
        dialog.setStyleSheet(INVENTORY_STYLE)

        layout = QVBoxLayout(dialog)
        info = QLabel(
            f"Le code-barres <b>{barcode}</b> correspond à <b>{len(lines)}</b> lignes. "
            "Sélectionnez l'emplacement exact à corriger :"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        table = QTableWidget(len(lines), 8)
        table.setHorizontalHeaderLabels([
            "Produit", "Emplacement", "Lot", "Expiration",
            "Programmé", "Actuel", "Compté", "Écart",
        ])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)

        for row, line in enumerate(lines):
            values = [
                line.get("Product_Name") or "-",
                line.get("Location_Name") or "-",
                line.get("Lot_Number") or "-",
                line.get("Expiry_Date") or "-",
                format_quantity(line.get("Program_Qty_Snapshot")),
                format_quantity(line.get("Quantity_Current")),
                format_quantity(line.get("Counted_Qty")),
                format_quantity(line.get("Difference_Qty")),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                table.setItem(row, col, item)

        table.resizeColumnsToContents()
        table.selectRow(0)
        table.doubleClicked.connect(dialog.accept)
        layout.addWidget(table)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        if dialog.exec() != QDialog.Accepted:
            return None
        idx = table.currentRow()
        return lines[idx] if idx >= 0 else None

    def _edit_line_quantity_dialog(self, line_id, current_qty, line_data=None):
        manager = self._manager()
        if not manager:
            return False

        if line_data:
            name = line_data.get("Product_Name") or "-"
            loc = line_data.get("Location_Name") or "-"
            lot = line_data.get("Lot_Number") or "-"
            snapshot_str = format_quantity(line_data.get("Program_Qty_Snapshot"))
            live_str = (
                "-"
                if line_data.get("Line_Status") == "UNKNOWN" or line_data.get("Quantity_Current") is None
                else format_quantity(line_data.get("Quantity_Current"))
            )
            prompt = (
                f"Produit : {name}\n"
                f"Emplacement : {loc}   |   Lot : {lot}\n"
                f"Stock programmé : {snapshot_str}   |   Stock actuel : {live_str}\n\n"
                "Entrez la nouvelle quantité comptée :"
            )
        else:
            prompt = "Entrez la nouvelle quantité comptée :"

        new_qty, ok = QInputDialog.getDouble(
            self,
            "Corriger la quantité",
            prompt,
            float(current_qty),
            0,
            999999,
            2,
        )
        if not ok:
            return False

        result = manager.set_counted_quantity(line_id, new_qty)
        if result and isinstance(result, dict) and result.get("success"):
            self.load_lines()
            self.refresh_summary()
            self._select_line_in_table(line_id)
            return True
        QMessageBox.warning(self, "Erreur", "Impossible de mettre à jour la quantité.")
        return False

    def quick_find_and_edit_by_barcode(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            QMessageBox.warning(self, "Inventaire", "Sélectionnez une session.")
            return

        barcode = self.quick_barcode_input.text().strip()
        if not barcode:
            self.quick_barcode_input.setFocus()
            return

        matches = []
        multi_lookup = getattr(manager, "get_session_lines_by_barcode", None)
        if callable(multi_lookup):
            matches = list(multi_lookup(self.current_session_id, barcode) or [])
        if not matches:
            matches = list(manager.get_session_lines(self.current_session_id, search=barcode) or [])

        if not matches:
            QMessageBox.information(
                self,
                "Code-barres introuvable",
                f"Aucun produit trouvé pour « {barcode} » dans cette session.",
            )
            self.quick_barcode_input.selectAll()
            self.quick_barcode_input.setFocus()
            return

        if len(matches) == 1:
            target = matches[0]
        else:
            target = self._choose_line_for_quick_barcode(matches, barcode)
            if not target:
                self.quick_barcode_input.selectAll()
                self.quick_barcode_input.setFocus()
                return

        line_id = target.get("Line_ID")
        row = self._select_line_in_table(line_id)
        if row < 0:
            # Show the line even if an active filter/search was hiding it.
            self.status_filter.blockSignals(True)
            self.status_filter.setCurrentText("Tous")
            self.status_filter.blockSignals(False)
            self.search_input.blockSignals(True)
            self.search_input.setText(barcode)
            self.search_input.blockSignals(False)
            self.load_lines()
            self._select_line_in_table(line_id)

        session_status = (self.current_session or {}).get("Status")
        if session_status in {"Counting", "Review"} and self.has_action("act_inventory_scan"):
            if target.get("Line_Status") == "NOT_COUNTED" and target.get("Quantity_Current") is not None:
                default_qty = float(Decimal(str(target.get("Quantity_Current"))))
            else:
                default_qty = float(Decimal(str(target.get("Counted_Qty") or 0)))
            self._edit_line_quantity_dialog(line_id, default_qty, line_data=target)
            self.quick_barcode_input.clear()
        self.quick_barcode_input.setFocus()

    def edit_line_quantity(self, line_id, row):
        first_item = self.lines_table.item(row, 0)
        line_data = first_item.data(Qt.UserRole + 1) if first_item else None
        current_qty_str = self.lines_table.item(row, 7).text()
        try:
            current_qty = float(current_qty_str.replace(" ", "").replace(",", "."))
        except ValueError:
            current_qty = 0.0
        self._edit_line_quantity_dialog(line_id, current_qty, line_data=line_data)

    def delete_session(self, session_id):
        manager = self._manager()
        if not manager:
            return
            
        reply = QMessageBox.question(
            self, 
            "Confirmer la suppression", 
            f"Voulez-vous vraiment supprimer la session d'inventaire #{session_id} ?\n\nCette action nettoiera les données de la session de l'interface, mais n'affectera pas les mouvements de stock validés.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            if manager.delete_session(session_id):
                QMessageBox.information(self, "Succès", "La session a été supprimée avec succès.")
                self.load_sessions()
            else:
                QMessageBox.warning(self, "Erreur", "Impossible de supprimer la session.")

    def mark_review(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            QMessageBox.warning(self, "Inventaire", "Selectionnez une session.")
            return
        if manager.mark_review(self.current_session_id):
            QMessageBox.information(self, "Inventaire", "Session envoyee en revue.")
        else:
            QMessageBox.warning(self, "Inventaire", "Impossible de passer la session en revue.")
        session_id = self.current_session_id
        self.load_sessions()
        self._select_session(session_id)

    def apply_session(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            QMessageBox.warning(self, "Inventaire", "Selectionnez une session.")
            return
        status = (self.current_session or {}).get("Status")
        if status not in {"Counting", "Review"}:
            QMessageBox.warning(self, "Inventaire", "Cette session ne peut pas etre appliquee.")
            return

        allow_unknown = False
        summary = manager.get_session_summary(self.current_session_id)
        if summary.get("UNKNOWN", 0):
            confirm_unknown = QMessageBox.question(
                self,
                "Inventaire",
                "Des codes inconnus existent. Voulez-vous les ignorer et appliquer quand meme ?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            allow_unknown = confirm_unknown == QMessageBox.Yes
            if not allow_unknown:
                return

        uncounted_qty = summary.get("NOT_COUNTED", 0)
        uncounted_action = "ignore"
        if uncounted_qty > 0:
            uncounted_action = self._prompt_uncounted_action(uncounted_qty)
            if uncounted_action == "cancel":
                return

        if not self._confirm_sensitive_action(
            "Inventaire",
            "Appliquer les ecarts sur le stock programme ? Cette operation modifie le stock reel.",
        ):
            return

        result = manager.apply_session(
            self.current_session_id, 
            self._user_id(), 
            allow_unknown=allow_unknown,
            uncounted_action=uncounted_action
        )
        if not result.get("success") and result.get("conflicts"):
            conflicts = result.get("conflicts") or []
            resolutions = self._resolve_conflicts(conflicts)
            if resolutions:
                result = manager.apply_session(
                    self.current_session_id,
                    self._user_id(),
                    allow_unknown=allow_unknown,
                    uncounted_action=uncounted_action,
                    conflict_resolutions=resolutions
                )
            else:
                details = f"\nConflits: {len(conflicts)}" if conflicts else ""
                QMessageBox.warning(self, "Inventaire", f"{result.get('message', 'Echec application.')}{details}")
                self.load_sessions()
                self._select_session(self.current_session_id)
                return

        if result.get("success"):
            QMessageBox.information(self, "Inventaire", result.get("message", "Inventaire applique."))
        else:
            conflicts = result.get("conflicts") or []
            details = f"\nConflits: {len(conflicts)}" if conflicts else ""
            QMessageBox.warning(self, "Inventaire", f"{result.get('message', 'Echec application.')}{details}")

        session_id = self.current_session_id
        self.load_sessions()
        self._select_session(session_id)

    def _resolve_conflicts(self, conflicts: list):
        """Open the conflict resolution dialog to let the user choose how to resolve each conflict."""
        from .inventory_count_conflict_dialog import InventoryConflictDialog
        dialog = InventoryConflictDialog(conflicts, parent=self)
        if dialog.exec() == QDialog.Accepted:
            return dialog.get_resolutions()
        return None

    def _prompt_uncounted_action(self, uncounted_qty: int) -> str:
        """Prompt user for action on uncounted items."""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Inventaire")
        msg_box.setText(f"Il y a {uncounted_qty} produits non comptés. Que voulez-vous faire ?")
        btn_ignore = msg_box.addButton("Ignorer (Garder le stock)", QMessageBox.ActionRole)
        btn_zero = msg_box.addButton("Mettre à zéro", QMessageBox.DestructiveRole)
        btn_cancel = msg_box.addButton("Annuler", QMessageBox.RejectRole)
        msg_box.exec()
        if msg_box.clickedButton() == btn_cancel:
            return "cancel"
        elif msg_box.clickedButton() == btn_zero:
            return "zero"
        return "ignore"

    def cancel_session(self):
        manager = self._manager()
        if not manager or not self.current_session_id:
            QMessageBox.warning(self, "Inventaire", "Selectionnez une session.")
            return
        status = (self.current_session or {}).get("Status")
        if status in {"Applied", "Cancelled"}:
            QMessageBox.warning(self, "Inventaire", "Cette session ne peut pas etre annulee.")
            return
        if not self._confirm_sensitive_action(
            "Inventaire",
            "Annuler cette session d'inventaire ? Cette operation ferme la session sans appliquer les ecarts.",
        ):
            return
        result = manager.cancel_session(self.current_session_id, self._user_id())
        if result.get("success"):
            QMessageBox.information(self, "Inventaire", result.get("message", "Session annulee."))
        else:
            QMessageBox.warning(self, "Inventaire", result.get("message", "Impossible d'annuler."))
        self.load_sessions()
