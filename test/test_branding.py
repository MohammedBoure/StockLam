import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import branding
import pyinstaller as pyinstaller_build


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class BrandingTests(unittest.TestCase):
    def setUp(self):
        self.original_override = branding._BRAND_OVERRIDE
        self.original_env = os.environ.get(branding.BRAND_ENV_VAR)
        branding._BRAND_OVERRIDE = None
        branding.get_brand_key.cache_clear()

    def tearDown(self):
        branding._BRAND_OVERRIDE = self.original_override
        if self.original_env is None:
            os.environ.pop(branding.BRAND_ENV_VAR, None)
        else:
            os.environ[branding.BRAND_ENV_VAR] = self.original_env
        branding.get_brand_key.cache_clear()

    def test_all_registered_brands_have_valid_assets_and_descriptors(self):
        for brand_key, config in branding.BRANDS.items():
            brand_dir = PROJECT_ROOT / "brand_assets" / brand_key
            self.assertTrue(brand_dir.is_dir(), f"Missing brand directory: {brand_dir}")

            brand_json_path = brand_dir / "brand.json"
            self.assertTrue(brand_json_path.is_file(), f"Missing brand.json: {brand_json_path}")
            payload = json.loads(brand_json_path.read_text(encoding="utf-8"))
            self.assertEqual(branding.normalize_brand_key(payload.get("brand")), brand_key)

            logo_path = PROJECT_ROOT / config["logo"]
            self.assertTrue(logo_path.is_file(), f"Missing logo PNG: {logo_path}")
            self.assertEqual(logo_path.suffix.lower(), ".png")
            with Image.open(logo_path) as img:
                self.assertEqual(img.format, "PNG")
                self.assertGreater(img.width, 0)
                self.assertGreater(img.height, 0)

            banner = config.get("banner")
            if banner:
                banner_path = PROJECT_ROOT / banner
                self.assertTrue(banner_path.is_file(), f"Missing banner image: {banner_path}")

    def test_tashkhiss_brand_configuration_and_aliases(self):
        for alias in ("tashkhiss", "TASHKHISS", "tashkhis", "tashkiss", "tashkhiss-diagnostic"):
            self.assertEqual(branding.normalize_brand_key(alias), "tashkhiss")

        branding.configure_brand("tashkhiss")
        self.assertEqual(branding.get_brand_key(), "tashkhiss")
        self.assertEqual(branding.get_app_name(), "TASHKHISS")
        self.assertEqual(branding.get_exe_name(), "TASHKHISS")
        self.assertEqual(branding.get_organization_name(), "Tashkhiss")
        self.assertEqual(branding.get_settings_app_name(), "StockManager")
        self.assertEqual(branding.get_lock_file_name(), "tashkhiss_stockmanager.lock")
        self.assertEqual(branding.get_login_window_title(), f"TASHKHISS-{branding.APP_VERSION}")

        logo_path = Path(branding.get_logo_path())
        self.assertTrue(logo_path.is_file())
        self.assertEqual(logo_path.name, "logo.png")
        self.assertEqual(Path(branding.get_banner_path()), logo_path)

    def test_configure_brand_from_argv_supports_tashkhiss(self):
        argv = ["main.py", "--brand", "tashkhiss", "--extra"]
        branding.configure_brand_from_argv(argv)
        self.assertEqual(argv, ["main.py", "--extra"])
        self.assertEqual(branding.get_brand_key(), "tashkhiss")

        branding._BRAND_OVERRIDE = None
        branding.get_brand_key.cache_clear()

        positional_argv = ["main.py", "tashkhiss", "--flag"]
        branding.configure_brand_from_argv(positional_argv)
        self.assertEqual(positional_argv, ["main.py", "--flag"])
        self.assertEqual(branding.get_brand_key(), "tashkhiss")

    def test_frozen_app_reads_packaged_tashkhiss_brand_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "brand.json").write_text(json.dumps({"brand": "tashkhiss"}), encoding="utf-8")

            branding._BRAND_OVERRIDE = "stocklam"
            branding.get_brand_key.cache_clear()

            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "_MEIPASS", str(temp_path), create=True):
                self.assertEqual(branding.get_brand_key(), "tashkhiss")
                self.assertEqual(branding.get_app_name(), "TASHKHISS")

    def test_pyinstaller_resolves_tashkhiss_and_modernlam_aliases(self):
        self.assertEqual(pyinstaller_build._resolve_brand_key("tashkhiss"), "tashkhiss")
        self.assertEqual(pyinstaller_build._resolve_brand_key("modernlam"), "modernstock")

    def test_login_dialog_uses_tashkhiss_title_and_logo(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from ui.login_dialog import LoginDialog

        app = QApplication.instance() or QApplication([])
        branding.configure_brand("tashkhiss")
        dialog = LoginDialog(data_manager=None)
        try:
            self.assertEqual(dialog.windowTitle(), f"TASHKHISS-{branding.APP_VERSION}")
            self.assertFalse(dialog.windowIcon().isNull())
        finally:
            dialog.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
