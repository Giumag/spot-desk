import unittest

from tools.build_windows_installer import (
    render_script, safe_path, ps_command, REGISTRY_CHECK, FILES_CHECK,
    FRESH_CHECK, PRESENT_CHECK, UNINSTALL_CHECK,
)


class WindowsInstallerTests(unittest.TestCase):
    def test_safe_paths(self):
        self.assertEqual(safe_path("_internal/Qt6.dll"), r"_internal\Qt6.dll")
        for value in ("../outside", "C:/file", "a/$var", "a//b", "a/CON.txt",
                      "a/ trailing.", "a/b ", "a\\b", 'a/"file'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                safe_path(value)

    def test_fixed_per_user_script(self):
        entries = {"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a"),
                   "_internal": ("_internal", None),
                   "_internal/a.dll": ("_internal/a.dll", "b")}
        text = render_script(entries)
        self.assertIn("RequestExecutionLevel user", text)
        self.assertIn("SetCompressor /SOLID zlib", text)
        self.assertIn("SetOverwrite off", text)
        self.assertIn(r'Delete "$INSTDIR\_internal\a.dll"', text)
        self.assertNotIn("RMDir /r", text)
        self.assertNotIn("ExecutionPolicy", text)
        self.assertIn("Get-AuthenticodeSignature", text)
        self.assertIn("Redirected entry", text)
        self.assertIn("NSIS-COPYING.txt", text)
        self.assertIn("learn.microsoft.com", text)

    def test_reserved_names(self):
        with self.assertRaises(ValueError):
            render_script({})
        for name in ("uninstall.exe", "spotdesk.install-marker", "nsis-copying.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                render_script({"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a"),
                               name: (name, "b")})

    def test_static_command_bounds(self):
        for code in (REGISTRY_CHECK, FILES_CHECK, FRESH_CHECK, PRESENT_CHECK, UNINSTALL_CHECK):
            command = ps_command(code)
            self.assertLess(len(command), 1024)
            self.assertIn("Sysnative", command)
            self.assertIn("$$ErrorActionPreference", command)
        with self.assertRaises(ValueError):
            ps_command('"quoted"')
