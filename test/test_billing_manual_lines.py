import os
import unittest
from unittest.mock import MagicMock
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from database.external_transfer_manager import ExternalTransferManager
from ui.widgets.billing.invoice_editor import BarcodeLineEdit, InvoiceEditorWidget


class TestBillingManualLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.mock_manager = MagicMock()
        self.mock_manager.external_transfers.save_transfer_header_only.return_value = (True, "OK", 101)
        self.mock_manager.external_transfers.save_and_sync_stock.return_value = (True, "OK")
        self.mock_manager.external_transfers.get_transfer_details.return_value = [
            {
                "Detail_ID": 55,
                "Is_Manual": 1,
                "Batch_ID": None,
                "Product_ID": None,
                "Custom_Description": "Transport échantillons",
                "Qty_Transferred": 2,
                "Unit_Price": 1500.0,
                "Line_Note": "Urgent",
            }
        ]
        self.editor = InvoiceEditorWidget(self.mock_manager)
        self.editor.combo_partner.addItem("Partner A", 1)
        idx = self.editor.combo_partner.findData(1)
        self.editor.combo_partner.setCurrentIndex(idx)

    def tearDown(self):
        self.editor.deleteLater()

    def test_add_manual_line_supports_barcode_and_totals(self):
        added = self.editor.add_manual_line_to_invoice(
            description="Transport échantillons",
            initial_qty=2,
            unit_price=1500.0,
            note="Urgent",
        )
        self.assertTrue(added)
        self.assertEqual(self.editor.table.rowCount(), 1)

        desc_widget = self.editor.table.cellWidget(0, 0)
        self.assertIsInstance(desc_widget, BarcodeLineEdit)
        self.assertEqual(desc_widget.text(), "Transport échantillons")

        # Simulate AZERTY barcode scan key inside manual text field
        ev = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Ampersand, Qt.NoModifier, "&")
        desc_widget.keyPressEvent(ev)
        self.assertTrue(desc_widget.text().endswith("1"))

        items = self.editor.build_items_data()
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["is_manual"])
        self.assertIsNone(items[0]["batch_id"])
        self.assertIsNone(items[0]["product_id"])
        self.assertEqual(items[0]["detail_id"], 55)
        self.assertEqual(items[0]["qty"], 2)
        self.assertEqual(items[0]["price"], 1500.0)
        self.assertIn("3 000", self.editor.lbl_total.text().replace("\u202f", " ").replace("\xa0", " "))

    def test_empty_manual_line_ignored_until_filled(self):
        added = self.editor.add_manual_line_to_invoice()
        self.assertTrue(added)
        self.assertEqual(self.editor.table.rowCount(), 1)
        self.assertEqual(self.editor.build_items_data(), [])

    def test_load_transfer_data_restores_manual_line(self):
        self.mock_manager.external_transfers.get_all_transfers.return_value = [
            {"Transfer_ID": 101, "Partner_ID": 1, "Transaction_Date": "2026-11-30 08:00:00"}
        ]
        self.editor.load_transfer_data(101)
        self.assertEqual(self.editor.table.rowCount(), 1)
        desc_widget = self.editor.table.cellWidget(0, 0)
        self.assertEqual(desc_widget.text(), "Transport échantillons")
        self.assertEqual(self.editor.table.cellWidget(0, 2).value(), 2)
        self.assertEqual(self.editor.table.cellWidget(0, 3).value(), 1500.0)
        self.assertEqual(self.editor.table.cellWidget(0, 4).text(), "Urgent")

    def test_ensure_transfer_schema_adds_manual_columns_and_nullable_fk(self):
        ExternalTransferManager._transfer_schema_checked = False
        mock_cursor = MagicMock()
        # Sequence of fetchone() calls:
        # 1. Transfer_Type -> has Outbound & Return
        # 2. Ref_Transfer_ID -> exists
        # 3. Custom_Description -> missing (None)
        # 4. Is_Manual -> missing (None)
        # 5. Product_ID -> NOT NULL int unsigned
        # 6. Batch_ID -> NOT NULL int unsigned
        mock_cursor.fetchone.side_effect = [
            ("Transfer_Type", "enum('Outbound','Return')"),
            ("Ref_Transfer_ID", "int unsigned"),
            None,
            None,
            ("Product_ID", "int unsigned", "NO"),
            ("Batch_ID", "int unsigned", "NO"),
        ]
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_db = MagicMock()
        mock_db.get_db_connection.return_value.__enter__.return_value = mock_conn

        mgr = ExternalTransferManager(mock_db)
        mgr._ensure_transfer_schema()

        executed_sql = "\n".join(call.args[0] for call in mock_cursor.execute.call_args_list)
        self.assertIn("ADD COLUMN Custom_Description VARCHAR(255) NULL DEFAULT NULL", executed_sql)
        self.assertIn("ADD COLUMN Is_Manual TINYINT(1) NOT NULL DEFAULT 0", executed_sql)
        self.assertIn("MODIFY COLUMN Product_ID int unsigned NULL DEFAULT NULL", executed_sql)
        self.assertIn("MODIFY COLUMN Batch_ID int unsigned NULL DEFAULT NULL", executed_sql)

    def test_delete_transfer_skips_stock_restore_for_manual_lines(self):
        ExternalTransferManager._transfer_schema_checked = True
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = {"Transfer_Type": "Outbound"}
        mock_cursor.fetchall.return_value = [
            {"Product_ID": None, "Batch_ID": None, "Qty_Transferred": 2, "Is_Manual": 1}
        ]
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        mock_db = MagicMock()
        mock_db.get_raw_connection.return_value = mock_conn

        mgr = ExternalTransferManager(mock_db)
        mgr.movement_manager = MagicMock()
        ok, _ = mgr.delete_transfer_and_restore_stock(101)

        self.assertTrue(ok)
        executed_sql = "\n".join(call.args[0] for call in mock_cursor.execute.call_args_list)
        self.assertNotIn("UPDATE Inventory_Batches", executed_sql)
        mgr.movement_manager.create_movement_log.assert_not_called()
        self.assertIn("DELETE FROM External_Transfer_Log", executed_sql)


if __name__ == "__main__":
    unittest.main()
