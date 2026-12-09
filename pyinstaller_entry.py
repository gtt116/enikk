"""Bootstrap script for PyInstaller — imports enikk package and runs main."""
import sys
import faulthandler
import threading

# Desktop startup redirects this to a crash log after elevation.
if sys.stderr is not None:
    faulthandler.enable()

# ── Thread-safe PyInstaller importer ────────────────────────────────────
# PyInstaller's frozen importer (pyimod02_importers) is NOT thread-safe:
# concurrent first-time imports from multiple threads cause access violations
# in the PYZ archive extractor (pyimod01_archive.extract).  This is a known
# issue — the zlib decompression and mmap access are not serialised.
# Fix: wrap exec_module with a lock so only one thread loads a module at a time.
if getattr(sys, "frozen", False):
    _import_lock = threading.Lock()
    for _finder in sys.meta_path:
        if type(_finder).__name__ == "PyiFrozenImporter":
            _orig_exec = _finder.exec_module

            def _safe_exec(module, _orig=_orig_exec, _lock=_import_lock):
                with _lock:
                    _orig(module)

            _finder.exec_module = _safe_exec
            break


from enikk.__main__ import main  # noqa: E402

sys.exit(main())
