import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.related_video_studio import _open_studio_video


class RelatedVideoStudioTests(unittest.TestCase):
    def test_generic_studio_error_captures_diagnostics_outside_workspace(self):
        class Locator:
            def inner_text(self, timeout=None):
                return "Ops! Algo deu errado."

        class Page:
            url = "https://studio.youtube.com/video/short-id/edit"

            def goto(self, *_args, **_kwargs):
                pass

            def reload(self, *_args, **_kwargs):
                pass

            def wait_for_timeout(self, _timeout):
                pass

            def locator(self, _selector):
                return Locator()

            def screenshot(self, path, full_page):
                Path(path).write_bytes(b"diagnostic")

            def content(self):
                return "<html>Studio error</html>"

        with tempfile.TemporaryDirectory() as temp_dir:
            profile_path = os.path.join(temp_dir, "ChromeProfile")
            with patch("core.related_video_studio._profile_path", return_value=profile_path), patch(
                "core.related_video_studio.registrar_log"
            ):
                with self.assertRaisesRegex(RuntimeError, "página genérica de erro"):
                    _open_studio_video(Page(), "short-id")

            diagnostics = os.path.join(temp_dir, "studio-diagnostics")
            files = os.listdir(diagnostics)
            self.assertEqual(len(files), 2)
            self.assertTrue(any(name.endswith(".png") for name in files))
            self.assertTrue(any(name.endswith(".html") for name in files))


if __name__ == "__main__":
    unittest.main()
