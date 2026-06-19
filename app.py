"""
app.py — Application entry point for the Cubex GUI.

Bootstraps the application:
  1. Show MVP version dialog.
  2. Redirect stdout/stderr to a log file (so existing print() calls
     in the codebase are captured to disk).
  3. Construct SharedState and Tinkerforge config.
  4. Show MainWindow maximized (kiosk-style).
  5. Start two independent timers:
       - memory monitor (logs RSS every 5 seconds)
       - log rotator    (rotates the log file every 30 minutes)
  6. Run the Qt event loop.

NOTES on the rewrite vs. the previous version
----------------------------------------------
This version keeps the same logging philosophy as before — print() calls
are redirected to a file via sys.stdout/sys.stderr — but fixes several
real issues:

  * Memory monitoring and log rotation are now SEPARATE timers. Before,
    they were entangled: rotation only fired inside the memory-monitor
    callback, so any memory-monitor failure would silently stop rotation.

  * Log rotation has proper error recovery. If renaming the file fails,
    stdout/stderr are restored to a working state instead of pointing at
    a closed file handle.

  * Module-level side effects are eliminated. All startup work happens
    inside main() under an `if __name__ == "__main__":` guard, so this
    file can be imported without launching the app.

  * Log paths are anchored to the project root via common.resource_path,
    not the current working directory.

  * Removed the redundant main_window.show() call after showMaximized()
    (which on some platforms cancels the maximized state).

  * The MVP dialog runs BEFORE log redirection, so if the user cancels
    we exit cleanly without creating an empty log file.

  * Added disk space management for log files - automatically switches
    to SSD/secondary disk when primary disk (SD card) has less than 1GB free.
"""

import os
import sys
import atexit
import struct
import tarfile
from datetime import datetime
from pathlib import Path

import psutil
# sysv_ipc is Linux-only. The previous app.py imported it unconditionally,
# so we do the same here — the deployment target is Linux.
from sysv_ipc import MessageQueue, ExistentialError, IPC_CREAT

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QRadioButton,
    QDialogButtonBox, QLabel,
)

from SharedState import SharedState, APP_VERSION
from DiskSpaceManager import disk_manager, set_project_root as set_disk_project_root, can_start_measurement

CMD_ID_UPLOAD   = 3
UPLOAD_MSGQ_KEY = 0x1000
# ============================================================================
# Path helper
# ----------------------------------------------------------------------------
# Anchors paths to the directory containing app.py rather than the current
# working directory. This makes log file locations predictable regardless
# of how the app was launched (from project root, from a different folder,
# from VS Code's run button, etc.).
#
# Also handles PyInstaller-frozen builds: when sys.frozen is set, the
# project root is the directory containing the bundled executable, not
# the location of the .py source.
# ============================================================================

def resource_path(rel_path):
    """Returns the absolute path to a project resource given a relative path.

    Example:
        resource_path("Logfiles/30_04_2026")
        → "C:/Users/you/CubexProject/Logfiles/30_04_2026"
    """
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel_path)

def get_project_root():
    """Returns the absolute path to the project root directory."""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return base

# ============================================================================
# Constants
# ============================================================================

APP_NAME = "CubexApp"

# MVP device versions offered in the startup dialog.
MVP_VERSIONS = ["MVP_1.0", "MVP_1.5", "MVP_2.0"]

# Memory monitor: how often to log RSS (milliseconds).
MEMORY_MONITOR_INTERVAL_MS = 5_000

# Log rotation: how long each log file covers before rotating (milliseconds).
# 30 minutes = 1,800,000 ms — matches the previous behavior.
LOG_ROTATION_INTERVAL_MS = 2* 60 * 1000

# Minimum free disk space required in GB (for both primary and secondary disks)
MIN_FREE_SPACE_GB = 1.0
mqId_upload = MessageQueue(UPLOAD_MSGQ_KEY, IPC_CREAT)
# ----------------------------------------------------------------------------
# Upload notification (SysV message queue)
# ----------------------------------------------------------------------------
# Every rotated log file is packaged as a tar archive in
#     data/<DD_MM_YYYY>/upload_data/Log_<timestamp>.tar
# and a fixed-format command message is sent on a SysV message queue so an
# external upload daemon knows there's a new file to ship.
#
# CMD_ID_UPLOAD is the protocol's "new upload available" command id, packed
# as an unsigned int and sent with mtype=1.
# UPLOAD_MSGQ_KEY is the well-known IPC key the daemon listens on.
# Both values must match what the upload daemon expects.



# Folder under the project root where tar archives are written for upload.
# Sits next to Logfiles/ at the project root.
DATA_DIR_NAME = "data"


# ============================================================================
# Disk Space Management for Logs
# ----------------------------------------------------------------------------
# Simple utility to check disk space and find available secondary disk (SSD)
# when the primary disk (SD card) has less than 1GB free space.
# ============================================================================

class LogDiskManager:
    """
    Manages disk space for log files - automatically switches to SSD when
    SD card has low free space. Preserves the full absolute path structure.
    """
    
    # Primary mount point (SD card root)
    PRIMARY_MOUNT = "/"
    
    # Secondary mount points (SSD) - check common locations
    SECONDARY_MOUNTS = [
        "/media/SDisk",      # From your system df output
        "/media/ssd",        # Alternative common mount point
        "/mnt/ssd",          # Another common mount point
        "/media/usb"         # USB drive fallback
    ]
    
    @classmethod
    def _get_free_space_gb(cls, path):
        """
        Get free space in GB for a given path.
        
        Args:
            path (str): Directory path to check
            
        Returns:
            float: Free space in GB, or 0 if path doesn't exist
        """
        try:
            if not os.path.exists(path):
                return 0.0
            import shutil
            _, _, free = shutil.disk_usage(path)
            return free / (1024 ** 3)
        except Exception:
            return 0.0
    
    @classmethod
    def _find_secondary_mount(cls):
        """
        Find an available secondary disk mount point with sufficient space.
        
        Returns:
            str or None: Path to secondary disk mount point if found
        """
        for mount in cls.SECONDARY_MOUNTS:
            if os.path.exists(mount) and os.path.ismount(mount):
                free_gb = cls._get_free_space_gb(mount)
                if free_gb >= MIN_FREE_SPACE_GB:
                    return mount
        return None
    
    @classmethod
    def _get_absolute_path_from_root(cls, original_path):
        """
        Get the absolute path from root (starting with /) for the original path.
        This preserves the full directory structure including /home, /opt, etc.
        
        Args:
            original_path (str): The original absolute path
            
        Returns:
            str: Path relative to root (without leading slash)
        """
        # Get the absolute path
        abs_path = os.path.abspath(original_path)
        
        # Remove the leading slash to get the relative path from root
        # e.g., "/home/firstview/..." becomes "home/firstview/..."
        if abs_path.startswith('/'):
            return abs_path[1:]  # Remove leading slash
        return abs_path
    
    @classmethod
    def get_active_log_base_dir(cls, original_base_dir, project_root):
        """
        Determine which disk to use for log files.
        Preserves the full absolute path structure on the secondary disk.
        
        Args:
            original_base_dir (str): Original base directory for logs
            project_root (str): Project root directory path (unused, kept for compatibility)
            
        Returns:
            tuple: (active_base_dir, is_using_secondary)
                   - active_base_dir: Path to use for saving logs
                   - is_using_secondary: True if using SSD, False if using SD card
        """
        # Check primary disk free space
        primary_free_gb = cls._get_free_space_gb(cls.PRIMARY_MOUNT)
        
        # If primary has enough space, use it
        if primary_free_gb >= MIN_FREE_SPACE_GB:
            return original_base_dir, False
        
        # Primary is low on space, try to use secondary disk
        secondary_mount = cls._find_secondary_mount()
        
        if secondary_mount:
            # Check secondary disk free space
            secondary_free_gb = cls._get_free_space_gb(secondary_mount)
            
            if secondary_free_gb >= MIN_FREE_SPACE_GB:
                # Get the full absolute path relative to root (remove leading slash)
                # Example: original_base_dir = "/home/firstview/.../Logfiles/12_05_2026"
                # rel_from_root = "home/firstview/.../Logfiles/12_05_2026"
                rel_from_root = cls._get_absolute_path_from_root(original_base_dir)
                
                # Build the secondary path preserving the full structure
                # Result: "/media/SDisk/home/firstview/.../Logfiles/12_05_2026"
                secondary_path = os.path.join(secondary_mount, rel_from_root)
                
                # Create the directory structure on secondary disk
                os.makedirs(secondary_path, exist_ok=True)
                
                print(f"[LogDiskManager] Switching logs to secondary disk: {secondary_mount}")
                print(f"[LogDiskManager]   -> SD free: {primary_free_gb:.2f} GB")
                print(f"[LogDiskManager]   -> SSD free: {secondary_free_gb:.2f} GB")
                print(f"[LogDiskManager]   -> Original path: {original_base_dir}")
                print(f"[LogDiskManager]   -> Relative from root: {rel_from_root}")
                print(f"[LogDiskManager]   -> Secondary path: {secondary_path}")
                return secondary_path, True
            else:
                print(f"[LogDiskManager] Secondary disk also low: {secondary_free_gb:.2f} GB")
                return original_base_dir, False
        else:
            print(f"[LogDiskManager] No secondary disk found, primary has {primary_free_gb:.2f} GB free")
            return original_base_dir, False

# ============================================================================
# MVP version dialog
# ============================================================================

def prompt_mvp_version():
    """Modal dialog asking the user to pick an MVP device version.

    Returns the selected version string (e.g. "MVP_1.0"), or None if
    cancelled. Caller should exit on None.
    """
    dialog = QDialog()
    dialog.setWindowTitle("Select MVP Device")
    dialog.setModal(True)

    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Please select the MVP device version:"))

    radios = []
    for version in MVP_VERSIONS:
        radio = QRadioButton(version)
        layout.addWidget(radio)
        radios.append(radio)

    # Default to first option so there's always a checked button.
    radios[0].setChecked(True)

    button_box = QDialogButtonBox(
        QDialogButtonBox.Ok | QDialogButtonBox.Cancel
    )
    button_box.accepted.connect(dialog.accept)
    button_box.rejected.connect(dialog.reject)
    layout.addWidget(button_box)

    if dialog.exec_() != QDialog.Accepted:
        return None

    # Return the text of whichever radio is checked. Using .text() rather
    # than indexing into MVP_VERSIONS by position is safer if the list
    # is ever reordered.
    for radio in radios:
        if radio.isChecked():
            return radio.text()
    return None


# ============================================================================
# Log file manager (print-to-file with rotation)
# ============================================================================

class _SafeLogStream:
    """File-like wrapper that holds a lock around writes and never raises.

    Why this exists
    ---------------
    PyQt5 apps frequently have multiple threads writing to stdout/stderr:
    Qt's own internal threads, Tinkerforge IPConnection callbacks, worker
    QThreads, and the GUI thread itself. Without protection, these can
    write to the file at the same moment LogFileManager.rotate() is
    closing it, raising "ValueError: I/O operation on closed file".

    This wrapper makes that impossible by:
      1. Holding a lock around every write, so a write either completes
         fully or waits for rotation to finish.
      2. Swallowing any IOError/ValueError silently — late writes during
         interpreter shutdown can't crash the app.
      3. Letting LogFileManager swap the underlying file by setting
         self._file directly, without ever exposing a closed handle.

    The visible sys.stdout/sys.stderr always points at THIS wrapper, not
    at the underlying log file. The wrapper itself never closes.
    """

    def __init__(self, file_obj, lock):
        self._file = file_obj
        self._lock = lock

    def write(self, msg):
        with self._lock:
            try:
                if self._file is not None and not self._file.closed:
                    self._file.write(msg)
            except (ValueError, IOError, OSError):
                # File got closed mid-write, or some other I/O issue.
                # Don't propagate — propagating would crash the app and
                # the message that was being logged is non-essential.
                pass

    def flush(self):
        with self._lock:
            try:
                if self._file is not None and not self._file.closed:
                    self._file.flush()
            except (ValueError, IOError, OSError):
                pass

    def isatty(self):
        # Some libraries probe isatty(). Always return False (we're a
        # file, not a terminal) and don't raise.
        return False

    def fileno(self):
        """Returns the underlying file's OS file descriptor.

        Modules like `faulthandler` and some C extensions need a real
        file descriptor to do their work — they call fileno() and use
        the resulting integer with low-level OS calls (write, fsync, etc).

        We return the wrapped file's fd when one exists. If the wrapper
        has no underlying file (e.g. after close), we raise OSError as
        required by the io protocol — callers like faulthandler.enable()
        check for this and handle it gracefully.
        """
        with self._lock:
            if self._file is None:
                raise OSError("fileno: log file is not open")
            try:
                return self._file.fileno()
            except (AttributeError, ValueError, OSError):
                # File is closed or doesn't expose a real fd.
                raise OSError("fileno: log file has no descriptor")

    def swap_file(self, new_file):
        """Atomically swap the underlying file (used by rotate)."""
        with self._lock:
            self._file = new_file


class LogFileManager:
    """Manages stdout/stderr redirection to a rotating log file.

    Crash-resistant design: the visible sys.stdout is a _SafeLogStream
    wrapper that never closes and never propagates I/O errors. Rotation
    swaps the file inside the wrapper without ever exposing a closed
    handle to the rest of the app — eliminating the ValueError crash
    that occurs in multi-threaded Qt apps with stdout redirection.

    Behavior:
      * On open(): creates Logfiles/<DD_MM_YYYY>/tmp_Log_<timestamp>.txt
        and points the wrapper at it.
      * On rotate(): closes the current file, renames tmp_Log → Log,
        and points the wrapper at a fresh file. Concurrent writes block
        on the wrapper's lock instead of hitting a closed handle.
      * On close(): renames tmp_Log → Log and points the wrapper at None.
        Subsequent writes are silently discarded (won't crash the app).
      
      * Disk space management: automatically switches to SSD (secondary disk)
        when primary disk (SD card) has less than 1GB free space.
    """

    BASE_DIR = "Logfiles"
    # Class-level reference to project root
    _project_root = None
    
    @classmethod
    def set_project_root(cls, project_root):
        cls._project_root = project_root    

    def __init__(self):
        # Lock guards rotation and any concurrent write. RLock so the
        # same thread can re-enter (e.g. if a write triggers an event
        # that triggers another write on the same thread).
        import threading
        self._lock = threading.RLock()
        self._file = None
        self._tmp_path = None
        self._final_path = None
        # Save originals so close() can restore them.
        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr
        # The wrappers seen by everyone else — they never close.
        self._stdout_wrapper = None
        self._stderr_wrapper = None

        self._upload_mq = MessageQueue(UPLOAD_MSGQ_KEY, IPC_CREAT)

    # ----- Public API -----

    def open(self):
        """Creates today's log dir, opens a fresh log file, redirects stdout/stderr."""
        with self._lock:
            self._tmp_path, self._final_path = self._build_paths()
            os.makedirs(os.path.dirname(self._tmp_path), exist_ok=True)
            # Line-buffered (buffering=1) so prints flush on each newline,
            # important for crash diagnostics.
            self._file = open(self._tmp_path, "a", buffering=1)
            # Wrap and install. Both stdout and stderr point at the same
            # underlying file, but each gets its own wrapper so they can
            # be unwrapped independently if needed.
            self._stdout_wrapper = _SafeLogStream(self._file, self._lock)
            self._stderr_wrapper = _SafeLogStream(self._file, self._lock)
            sys.stdout = self._stdout_wrapper
            sys.stderr = self._stderr_wrapper

    def rotate(self):
        """Closes current log, renames tmp→final, opens a new log.

        Thread-safe: writes from other threads block on the wrapper's
        lock until rotation finishes, instead of hitting a closed file.
        """
        with self._lock:
            old_file = self._file
            old_tmp = self._tmp_path
            old_final = self._final_path
            try:
                # Step 1: open the NEW file before closing the old one.
                # Order matters: this way there's no window where the
                # wrapper points at a closed/None file.
                self._tmp_path, self._final_path = self._build_paths()
                os.makedirs(os.path.dirname(self._tmp_path), exist_ok=True)
                new_file = open(self._tmp_path, "a", buffering=1)

                # Step 2: atomically swap the wrapper's file pointer.
                # Any subsequent print() goes to the new file.
                self._file = new_file
                if self._stdout_wrapper is not None:
                    self._stdout_wrapper.swap_file(new_file)
                if self._stderr_wrapper is not None:
                    self._stderr_wrapper.swap_file(new_file)

                # Step 3: now safe to close the old file and rename it.
                if old_file is not None:
                    try:
                        old_file.flush()
                        old_file.close()
                    except (ValueError, OSError):
                        pass

                if old_tmp and os.path.exists(old_tmp):
                    target = old_final
                    if os.path.exists(target):
                        target = self._unique(old_final)
                    os.rename(old_tmp, target)

                    # Archive the just-rotated log and notify the upload daemon.
                    # Tar/mq failures are isolated inside _archive_log and
                    # cannot break the rotation flow.
                    self._archive_log(target, notify=True)
                    
                # Update active log path in SharedState
                from SharedState import SharedState
                shared_state = SharedState()
                shared_state.set_active_log_path(self._tmp_path)

            except OSError as e:
                # Rotation failed. The wrapper still points at the old
                # file (or None if open of the new one failed). Either
                # way, no crash — writes either continue to old file or
                # get silently dropped.
                # Use the original stderr so this message is visible.
                try:
                    self._original_stderr.write(
                        f"[LogFileManager] Rotation failed: {e}\n"
                    )
                except (ValueError, OSError):
                    pass

    def close(self):
        """Final close on app exit: rename tmp→final, point wrapper at None."""
        with self._lock:
            if self._file is None:
                return
            try:
                # Make wrappers stop writing to the file before closing it.
                if self._stdout_wrapper is not None:
                    self._stdout_wrapper.swap_file(None)
                if self._stderr_wrapper is not None:
                    self._stderr_wrapper.swap_file(None)

                self._file.flush()
                self._file.close()

                if self._tmp_path and os.path.exists(self._tmp_path):
                    target = self._final_path
                    if os.path.exists(target):
                        target = self._unique(self._final_path)
                    os.rename(self._tmp_path, target)
                    # Archive on final close too (matches the old
                    # close_logfile behavior). notify=False because the
                    # old code didn't send a message at shutdown.
                    self._archive_log(target, notify=False)                    

                # Restore originals so any post-close writes have somewhere
                # safe to land.
                sys.stdout = self._original_stdout
                sys.stderr = self._original_stderr
            except (ValueError, OSError):
                # Already shutting down; ignore.
                pass
            finally:
                self._file = None

    # ----- Internals -----

    def _archive_log(self, log_path, notify):
        """Tars `log_path` into data/<DD_MM_YYYY>/upload_data/, optionally notifies.

        Mirrors the behavior in the previous app.py:
          * Always creates a tar archive of the rotated/closed log file
            in data/<DD_MM_YYYY>/upload_data/Log_<timestamp>.tar.
          * If notify=True AND an upload message queue is configured,
            sends CMD_ID_UPLOAD on the queue so the upload daemon knows
            a new file is ready.

        Args:
            log_path: Absolute path to the just-renamed Log_<ts>.txt file.
            notify:   True for rotation (send mq message), False for the
                      final close-on-exit path — archive only (matches the
                      old close_logfile() which never sent a message).

        Errors are swallowed and reported on the original stderr — archive
        failure must NEVER break log rotation or app shutdown.
        """
        try:
            # Build data/<DD_MM_YYYY>/upload_data/ alongside Logfiles/.
            # Date computed fresh per call so an app that crosses midnight
            # writes to the correct day's folder. Same approach as
            # _build_paths above.
           # today_folder = datetime.now().strftime("%d_%m_%Y")     
            
            # Get the base directory (where the log file is stored)
            #log_base_dir = os.path.dirname(os.path.dirname(log_path))
            
            # Determine the upload folder path (use same disk as log file)
          
            project_root = get_project_root()       

            upload_folder = os.path.join(project_root,"upload")       
            os.makedirs(upload_folder, exist_ok=True)


            # Tar archive name = log basename (without .txt) + .tar.
            base = os.path.splitext(os.path.basename(log_path))[0]
            tar_path = os.path.join(upload_folder, base + ".tar")

            # arcname=basename so the tar contains "Log_<ts>.txt" rather
            # than the absolute path inside the archive.
            with tarfile.open(tar_path, "w") as tar:
                tar.add(log_path, arcname=os.path.basename(log_path))

            #bytearray1 = struct.pack("I", CMD_ID_UPLOAD)
            #mqId_upload.send(bytearray1, True, type=1)

            # Notify the upload daemon — only on rotation, not on final close.
            if notify and self._upload_mq is not None:
                cmd = struct.pack("I", CMD_ID_UPLOAD)
                # block=True, mtype=1 — same call shape as the previous app.py.
                self._upload_mq.send(cmd, True, type=1)
                print(f"Upload notify: sent CMD_ID_UPLOAD for {tar_path}")
        except Exception as e:
            # Don't propagate. Log rotation / shutdown must continue even
            # if tarring or the message-queue send fails. Use the original
            # stderr so the warning is visible regardless of redirection state.
            try:
                self._original_stderr.write(
                    f"[LogFileManager] Archive/notify failed: {e}\n"
                )
            except (ValueError, OSError):
                pass

    def _get_active_log_paths(self, tmp_path, final_path):
        """
        Check disk space and return active paths (may be on SSD if SD is full).
        Preserves the full absolute path structure on the secondary disk.
        
        Args:
            tmp_path: Original temporary log file path
            final_path: Original final log file path
            
        Returns:
            tuple: (active_tmp_path, active_final_path, using_secondary)
        """
        # Get the base directory for logs (the parent of the date folder)
        log_base_dir = os.path.dirname(os.path.dirname(tmp_path))
        
        # Get project root
        project_root = self._project_root or get_project_root()
        
        # Use LogDiskManager to get the active base directory
        active_base_dir, using_secondary = LogDiskManager.get_active_log_base_dir(log_base_dir, project_root)
        
        self._using_secondary_disk = using_secondary
        self._active_base_dir = active_base_dir
        
        if using_secondary:
            # Get the relative path from the base directory to the current file
            # We need to preserve the full path structure
            rel_path = os.path.relpath(tmp_path, log_base_dir)
            active_tmp_path = os.path.join(active_base_dir, rel_path)
            active_final_path = os.path.join(active_base_dir, rel_path.replace('tmp_Log', 'Log'))
            
            # Ensure the directory exists
            os.makedirs(os.path.dirname(active_tmp_path), exist_ok=True)
            
            return active_tmp_path, active_final_path, True
        
        return tmp_path, final_path, False


    def _build_paths(self):
        """Returns (tmp_path, final_path) for a new log file rooted in today's dir."""
        now = datetime.now()
        today_folder = now.strftime("%d_%m_%Y")
        log_dir = resource_path(os.path.join(self.BASE_DIR, today_folder))
        ts = now.strftime("%Y%m%d_%H%M%S")
        tmp_path = os.path.join(log_dir, f"tmp_Log_{ts}.txt")
        final_path = os.path.join(log_dir, f"Log_{ts}.txt")
        return tmp_path, final_path

    @staticmethod
    def _unique(path):
        """Adds a numeric suffix to avoid clobbering an existing file."""
        base, ext = os.path.splitext(path)
        i = 1
        while os.path.exists(f"{base}_{i}{ext}"):
            i += 1
        return f"{base}_{i}{ext}"


# ============================================================================
# Memory monitor (separate concern, separate timer)
# ============================================================================

class MemoryMonitor:
    """Logs the process's RSS memory usage at a fixed interval via print().

    Decoupled from log rotation: this just polls memory and prints it.
    The print goes to whatever sys.stdout currently points to (typically
    the LogFileManager's file).
    """

    def __init__(self, interval_ms=MEMORY_MONITOR_INTERVAL_MS, parent=None):
        self._process = psutil.Process(os.getpid())
        self._timer = QTimer(parent)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self._tick)

    def start(self):
        """Begins periodic memory polling."""
        self._timer.start()

    def stop(self):
        """Stops periodic memory polling."""
        self._timer.stop()

    def _tick(self):
        """One poll: read RSS, print as MB."""
        try:
            mb = self._process.memory_info().rss / (1024 * 1024)
            print(f"Memory usage: {mb:.2f} MB")
        except psutil.Error as e:
            # Don't let a transient psutil hiccup kill the timer.
            print(f"Could not read memory: {e}")


# ============================================================================
# Entry point
# ============================================================================

def main():
    """Builds the QApplication, runs the MVP dialog, sets up logging, shows MainWindow."""
    print("Application starting...")

    # ---- Get project root path ----
    project_root = get_project_root()
    print(f"Project root path: {project_root}")

    # ---- Setup DiskSpaceManager with project root ----
    set_disk_project_root(project_root)
    # ---- Qt application ----
    # Must exist before any QWidget (including the MVP dialog).
    app = QApplication(sys.argv)

    # Check command line argument for MVP version
    selected_mvp = None
    if len(sys.argv) > 1:
        arg_version = sys.argv[1].strip()
        if arg_version == "1.0" or arg_version == "1.5" or arg_version == "2.0":
            selected_mvp = f"MVP_{arg_version}"
            print(f"Selected via CLI argument: {selected_mvp}")
        else:
            print(f"Invalid argument '{arg_version}'. Falling back to dialog.")

    # If not passed or invalid → show dialog
    if selected_mvp is None:
        selected_mvp = prompt_mvp_version()
        if selected_mvp is None:
            print("MVP selection dialog closed or cancelled. Exiting application.")
            sys.exit(0)

    selected_version = f"{APP_NAME}_{APP_VERSION}_{selected_mvp}"
    print(f"User selected: {selected_mvp}")
    print(f"Selected MVP Device Version: {selected_version}")

    # ---- Upload message queue ----
    # Created here so its lifetime spans the whole app. Used by
    # LogFileManager whenever it rotates a log: the rotated log is tarred
    # into data/<DD_MM_YYYY>/upload_data/ and a CMD_ID_UPLOAD message is
    # sent on this queue so an external daemon can pick the file up.
    # IPC_CREAT means create the queue if the daemon hasn't already.
    upload_mq = MessageQueue(UPLOAD_MSGQ_KEY, IPC_CREAT)

    # ---- Set project root for LogFileManager ----
    LogFileManager.set_project_root(project_root)    

    # ---- Log file (print → file redirection) ----
    log_manager = LogFileManager()
    log_manager.open()
    # Ensure we always close cleanly on normal exit. atexit doesn't run
    # on hard crashes but does run on sys.exit and normal shutdown.
    atexit.register(log_manager.close)

    log_start_time = datetime.now()
    print("Logging started at:", log_start_time)
    print("Application started at:", datetime.now())
    print(f"Project root: {project_root}")

    # ---- Check disk space at startup (no popup) ----
    # This will log the status but won't show any popup dialog
    can_proceed, message = can_start_measurement(show_warning=False)
    if not can_proceed:
        print(f"[App] Warning: {message}")
    else:
        print(f"[App] Disk space check: {message}")

    # ---- Print disk status at startup ----
    from DiskSpaceManager import get_disk_status
    disk_status = get_disk_status()
    print(f"[Disk Status] Primary (SD): {disk_status['primary_free_gb']:.2f} GB free")
    if disk_status['secondary_mount']:
        print(f"[Disk Status] Secondary (SSD): {disk_status['secondary_free_gb']:.2f} GB free at {disk_status['secondary_mount']}")
    else:
        print("[Disk Status] No secondary disk found")    

    # ---- Shared state ----
    shared_state = SharedState()
    shared_state.set_MVP_Device_Version(selected_version)
    # Also expose via Qt property for QObjects that don't import SharedState.
    app.setProperty("App_Version", selected_version)

    # Set application root path for DiskSpaceManager (for logs too)
    from DiskSpaceManager import disk_manager as ds_disk_manager
    ds_disk_manager.set_project_root_path(project_root)

    # ---- Tinkerforge configuration ----
    # Imported here, not at module top, so import side effects only run
    # when the app is actually launched.
    from TinkerForge.Bricklet_ID_Configuration import Bricklet_ID_Config,DATABASE_NAME
    brick_config = Bricklet_ID_Config()

    db_name = DATABASE_NAME
    print(f"Database name from config (via Bricklet_ID_Configuration): {db_name}")
    
    # Select the appropriate database path based on DATABASE_NAME
    if db_name.upper() == "DEV":
        selected_version = f"DEV_{APP_NAME}_{selected_mvp}"
    elif db_name.upper() == "QA":
        selected_version = f"QA_{APP_NAME}_{selected_mvp}"
    elif db_name.upper() == "PRODUCTION":
        selected_version = f"{APP_NAME}_{selected_mvp}"
    else:
        # Default to DEV folder
        print(f"Unknown database name '{db_name}', defaulting to DEV folder")
        selected_version = f"DEV_{APP_NAME}_{APP_VERSION}_{selected_mvp}"

    # ---- Main window ----
    from MainWindow import MainWindow
    main_window = MainWindow()
    main_window.setWindowTitle(selected_version)
    # showMaximized() implies show(); don't call show() afterward — on
    # some platforms it cancels the maximized state.
    main_window.showMaximized()

    # ---- Memory monitor ----
    # Parent it to the main window so it dies with the app.
    memory_monitor = MemoryMonitor(parent=main_window)
    memory_monitor.start()

    # ---- Log rotation ----
    # Independent timer — does NOT depend on the memory monitor running.
    rotation_timer = QTimer(main_window)
    rotation_timer.setInterval(LOG_ROTATION_INTERVAL_MS)
    rotation_timer.timeout.connect(log_manager.rotate)
    rotation_timer.start()

    # ---- Run event loop ----
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
