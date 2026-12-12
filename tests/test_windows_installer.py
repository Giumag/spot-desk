import hashlib
import unittest

from tools.build_windows_installer import (
    render_script, safe_path, ps_command, REGISTRY_CHECK, FILES_CHECK,
    FRESH_CHECK, PRESENT_CHECK, UNINSTALL_CHECK, marker_bytes, ownership_check,
    SHELL_PATH_CHECK, SHELL_FRESH_CHECK, SHELL_RECORD_LINK, SHELL_LINK_CHECK,
    SHELL_REMOVE_REGISTRY, shell_register, shell_registry_check,
)


class WindowsInstallerTests(unittest.TestCase):
    def test_safe_paths(self):
        self.assertEqual(safe_path("_internal/Qt6.dll"), r"_internal\Qt6.dll")
        for value in ("../outside", "C:/file", "a/$var", "a//b", "a/CON.txt",
                      "a/ trailing.", "a/b ", "a\\b", 'a/"file'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                safe_path(value)

    def test_fixed_per_user_script(self):
        entries = {"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a" * 64),
                   "_internal": ("_internal", None),
                   "_internal/a.dll": ("_internal/a.dll", "b" * 64)}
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

    def test_exact_ownership_inventory(self):
        entries = {"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a" * 64),
                   "_internal": ("_internal", None),
                   "_internal/a.dll": ("_internal/a.dll", "b" * 64)}
        marker = marker_bytes(entries)
        self.assertIn(b"a" * 64 + b" SpotDeskProbe.exe\n", marker)
        self.assertIn(b"b" * 64 + b" _internal\\a.dll\n", marker)
        self.assertEqual(len(marker.splitlines()), 3)
        check = ownership_check(entries)
        self.assertIn(hashlib.sha256(marker).hexdigest(), check)
        self.assertIn("'Open','Read','None'", check)
        self.assertLess(len(ps_command(check)), 1024)
        script = render_script(entries)
        self.assertLess(script.index(ps_command(check)), script.index('Delete "$INSTDIR\\'))
        self.assertLess(script.index(r'Delete "$INSTDIR\Uninstall.exe"'),
                        script.index(r'Delete "$INSTDIR\SpotDesk.install-marker"'))
        with self.assertRaises(ValueError):
            marker_bytes({"spotdeskprobe.exe": ("SpotDeskProbe.exe", "invalid")})

    def test_per_user_shell_integration(self):
        entries = {"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a" * 64)}
        script = render_script(entries)
        for code in (SHELL_PATH_CHECK, SHELL_FRESH_CHECK, SHELL_RECORD_LINK,
                     SHELL_LINK_CHECK, SHELL_REMOVE_REGISTRY,
                     shell_register(entries), shell_registry_check(entries)):
            self.assertLess(len(ps_command(code)), 1024)
        create = r'CreateShortCut "$SMPROGRAMS\SpotDesk.lnk" "$INSTDIR\SpotDeskProbe.exe"'
        delete = r'Delete "$SMPROGRAMS\SpotDesk.lnk"'
        self.assertIn(create, script)
        self.assertIn(delete, script)
        self.assertIn("CurrentUser", script)
        self.assertIn("SpotDeskLinkSHA256", script)
        self.assertLess(script.index(r'WriteUninstaller "$INSTDIR\Uninstall.exe"'),
                        script.index(r'File /r "payload\*"'))
        self.assertLess(script.index('File "SpotDesk.install-marker"'),
                        script.index(r'File /r "payload\*"'))
        self.assertNotIn("DeleteSubKeyTree", script)
        self.assertLess(script.index(ps_command(SHELL_FRESH_CHECK)), script.index(create))
        self.assertLess(script.index(ps_command(shell_registry_check(entries))),
                        script.index(r'Delete "$INSTDIR\SpotDeskProbe.exe"'))
        self.assertLess(script.index(ps_command(SHELL_LINK_CHECK)), script.index(delete))

    def test_reserved_names(self):
        with self.assertRaises(ValueError):
            render_script({})
        for name in ("uninstall.exe", "spotdesk.install-marker", "nsis-copying.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                render_script({"spotdeskprobe.exe": ("SpotDeskProbe.exe", "a" * 64),
                               name: (name, "b" * 64)})

    def test_static_command_bounds(self):
        for code in (REGISTRY_CHECK, FILES_CHECK, FRESH_CHECK, PRESENT_CHECK, UNINSTALL_CHECK):
            command = ps_command(code)
            self.assertLess(len(command), 1024)
            self.assertIn("Sysnative", command)
            self.assertIn("$$ErrorActionPreference", command)
        with self.assertRaises(ValueError):
            ps_command('"quoted"')
