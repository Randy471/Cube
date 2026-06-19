"""
DiskSpaceManager.py - Utility for managing primary and secondary disk space
Simple solution for switching to SSD when SD card is full
"""

import os
import shutil
from datetime import datetime

class DiskSpaceManager:
    """
    Manages disk space checking and automatic switching to secondary disk (SSD)
    when primary disk (SD card) has less than 1GB free space.
    """
    
    # ============================================================
    # CONFIGURABLE LIMITS - Change these for testing
    # ============================================================
    # Minimum required free space in GB for SD card
    SD_CARD_MIN_FREE_SPACE_GB = 1.0
    
    # Minimum required free space in GB for SSD
    SSD_MIN_FREE_SPACE_GB = 1.0
    # ============================================================
    
    # Mount points for primary and secondary drives
    PRIMARY_MOUNT = "/"           # SD card root partition
    SECONDARY_MOUNT = "/media/SDisk"  # SSD mount point (from your df output)
    SECONDARY_MOUNT_ALT = "/media/ssd"  # Alternative SSD mount point
    
    def __init__(self):
        """Initialize the disk space manager"""
        self._is_using_secondary = False
        self._active_base_path = None
        self._project_root_path = None  # Store the project root path
        self._preserve_full_path = True  # Preserve full path including home
        
    def set_project_root_path(self, project_root):
        """
        Set the project root path to preserve folder structure on secondary disk.
        
        Args:
            project_root (str): The absolute path to the project root directory
        """
        self._project_root_path = project_root
        print(f"[DiskSpaceManager] Project root path set to: {project_root}")
    
    def set_preserve_full_path(self, preserve):
        """
        Set whether to preserve the full absolute path including /home.
        
        Args:
            preserve (bool): True to preserve full path, False to preserve only relative to project root
        """
        self._preserve_full_path = preserve
        
    def _get_free_space_gb(self, path):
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
            _, _, free = shutil.disk_usage(path)
            free_gb = free / (1024 ** 3)
            return free_gb
        except Exception as e:
            print(f"[DiskSpaceManager] Error checking space for {path}: {e}")
            return 0.0
    
    def _find_secondary_mount(self):
        """
        Find the available secondary disk mount point.
        
        Returns:
            str or None: Path to secondary disk mount point if found
        """
        # Check primary secondary mount point
        if os.path.exists(self.SECONDARY_MOUNT) and os.path.ismount(self.SECONDARY_MOUNT):
            # Test write permission
            test_file = os.path.join(self.SECONDARY_MOUNT, ".write_test")
            try:
                with open(test_file, 'w') as f:
                    f.write("test")
                os.remove(test_file)
                return self.SECONDARY_MOUNT
            except (IOError, OSError):
                print(f"[DiskSpaceManager] No write permission on {self.SECONDARY_MOUNT}")
        
        # Check alternative mount point
        if os.path.exists(self.SECONDARY_MOUNT_ALT) and os.path.ismount(self.SECONDARY_MOUNT_ALT):
            test_file = os.path.join(self.SECONDARY_MOUNT_ALT, ".write_test")
            try:
                with open(test_file, 'w') as f:
                    f.write("test")
                os.remove(test_file)
                return self.SECONDARY_MOUNT_ALT
            except (IOError, OSError):
                print(f"[DiskSpaceManager] No write permission on {self.SECONDARY_MOUNT_ALT}")
        
        # Try to find any mounted drive with large capacity
        try:
            with open('/proc/mounts', 'r') as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2:
                        mount_point = parts[1]
                        # Look for common mount points that might be the SSD
                        if ('media' in mount_point or 'mnt' in mount_point) and mount_point != self.PRIMARY_MOUNT:
                            # Check if it has decent free space and write permission
                            free_gb = self._get_free_space_gb(mount_point)
                            if free_gb > self.SSD_MIN_FREE_SPACE_GB:
                                # Test write permission
                                test_file = os.path.join(mount_point, ".write_test")
                                try:
                                    with open(test_file, 'w') as tf:
                                        tf.write("test")
                                    os.remove(test_file)
                                    return mount_point
                                except:
                                    continue
        except Exception:
            pass
        
        return None

    def _get_absolute_path_from_root(self, original_path):
        """
        Get the absolute path from root (starting with /) for the original path.
        This preserves the full directory structure including /home.
        
        Args:
            original_path (str): The original absolute path
            
        Returns:
            str: Absolute path from root (starting with /)
        """
        # Get the absolute path
        abs_path = os.path.abspath(original_path)
        
        # Remove the leading slash to get the relative path from root
        # e.g., "/home/firstview/..." becomes "home/firstview/..."
        if abs_path.startswith('/'):
            rel_from_root = abs_path[1:]  # Remove leading slash
        else:
            rel_from_root = abs_path
        
        return rel_from_root

    def get_active_path(self, original_path):
        """
        Determine which disk to use for file storage.
        Automatically switches to SSD if primary disk has low space.
        
        Args:
            original_path (str): Original full path where we want to save files
            
        Returns:
            tuple: (active_path, is_using_secondary)
                        - active_path: Path to use for saving files
                        - is_using_secondary: True if using SSD, False if using SD card
        """
        # Check primary disk free space
        primary_free_gb = self._get_free_space_gb(self.PRIMARY_MOUNT)
        
        # If primary has enough space, use original path
        if primary_free_gb >= self.SD_CARD_MIN_FREE_SPACE_GB:
            self._is_using_secondary = False
            self._active_base_path = None
            return original_path, False
        
        # Primary is low on space, try to use secondary disk
        secondary_mount = self._find_secondary_mount()
        
        if secondary_mount:
            # Check secondary disk free space
            secondary_free_gb = self._get_free_space_gb(secondary_mount)
            
            if secondary_free_gb >= self.SSD_MIN_FREE_SPACE_GB:
                # Build the full path preserving the entire directory structure
                # Get the absolute path from root (minus the leading slash)
                # Example: original_path = "/home/firstview/Meeran/.../data/12_05_2026/file.txt"
                # rel_from_root = "home/firstview/Meeran/.../data/12_05_2026/file.txt"
                # secondary_path = "/media/SDisk/" + rel_from_root
                # Result: "/media/SDisk/home/firstview/Meeran/.../data/12_05_2026/file.txt"
                
                # Get the absolute path relative to root (remove leading slash)
                abs_path = os.path.abspath(original_path)
                if abs_path.startswith('/'):
                    rel_from_root = abs_path[1:]  # Remove the leading slash
                else:
                    rel_from_root = abs_path
                
                # Build the secondary path
                secondary_path = os.path.join(secondary_mount, rel_from_root)
                
                # Create the directory structure on secondary disk
                os.makedirs(os.path.dirname(secondary_path), exist_ok=True)
                
                self._is_using_secondary = True
                self._active_base_path = secondary_mount
                print(f"[DiskSpaceManager] Switching to secondary disk: {secondary_mount}")
                print(f"[DiskSpaceManager]   -> SD free: {primary_free_gb:.2f} GB (limit: {self.SD_CARD_MIN_FREE_SPACE_GB} GB)")
                print(f"[DiskSpaceManager]   -> SSD free: {secondary_free_gb:.2f} GB (limit: {self.SSD_MIN_FREE_SPACE_GB} GB)")
                print(f"[DiskSpaceManager]   -> Original path: {original_path}")
                print(f"[DiskSpaceManager]   -> Relative from root: {rel_from_root}")
                print(f"[DiskSpaceManager]   -> Secondary path: {secondary_path}")
                return secondary_path, True
            else:
                # Secondary disk also low on space
                print(f"[DiskSpaceManager] Secondary disk also low: {secondary_free_gb:.2f} GB")
                return original_path, False
        else:
            # No secondary disk found, continue with primary (will trigger low space alert)
            print(f"[DiskSpaceManager] No secondary disk found, primary has {primary_free_gb:.2f} GB free")
            return original_path, False

    def get_active_path_without_check(self, original_path):
        """
        Get the secondary disk path without checking primary disk space.
        Useful for log files that should always use secondary disk when available.
        
        Args:
            original_path (str): Original full path where we want to save files
            
        Returns:
            tuple: (active_path, is_using_secondary)
        """
        secondary_mount = self._find_secondary_mount()
        
        if secondary_mount:
            # Get the absolute path relative to root (remove leading slash)
            abs_path = os.path.abspath(original_path)
            if abs_path.startswith('/'):
                rel_from_root = abs_path[1:]  # Remove the leading slash
            else:
                rel_from_root = abs_path
            
            # Build the secondary path
            secondary_path = os.path.join(secondary_mount, rel_from_root)
            os.makedirs(os.path.dirname(secondary_path), exist_ok=True)
            return secondary_path, True
        
        return original_path, False

    def is_using_secondary(self):
        """
        Check if we are currently using the secondary disk.
        
        Returns:
            bool: True if using secondary disk
        """
        return self._is_using_secondary
    
    def get_active_mount(self):
        """
        Get the active mount point being used.
        
        Returns:
            str: Active mount point path
        """
        if self._is_using_secondary:
            secondary_mount = self._find_secondary_mount()
            return secondary_mount if secondary_mount else self.PRIMARY_MOUNT
        return self.PRIMARY_MOUNT
    
    def get_disk_status(self):
        """
        Get status of both primary and secondary disks.
        
        Returns:
            dict: Dictionary with disk status information
        """
        primary_free_gb = self._get_free_space_gb(self.PRIMARY_MOUNT)
        secondary_mount = self._find_secondary_mount()
        secondary_free_gb = self._get_free_space_gb(secondary_mount) if secondary_mount else 0
        
        primary_has_space = primary_free_gb >= self.SD_CARD_MIN_FREE_SPACE_GB
        secondary_has_space = secondary_mount and secondary_free_gb >= self.SSD_MIN_FREE_SPACE_GB
        
        return {
            'primary_mount': self.PRIMARY_MOUNT,
            'primary_free_gb': primary_free_gb,
            'primary_limit_gb': self.SD_CARD_MIN_FREE_SPACE_GB,
            'primary_has_space': primary_has_space,
            'secondary_mount': secondary_mount,
            'secondary_free_gb': secondary_free_gb,
            'secondary_limit_gb': self.SSD_MIN_FREE_SPACE_GB,
            'secondary_has_space': secondary_has_space,
            'using_secondary': self._is_using_secondary,
            'can_proceed': primary_has_space or secondary_has_space
        }
    
    def can_start_measurement(self, show_warning=True):
        """
        Check if there is enough space on any available disk to start a measurement.
        Returns True if space is available, False if both disks are low.
        
        Args:
            show_warning (bool): Whether to show warning message (default True)
                                 Set to False during startup to prevent popups
        
        Returns:
            tuple: (can_proceed, message, status_dict)
        """
        status = self.get_disk_status()
        
        if status['primary_has_space']:
            return True, f"SD Card has {status['primary_free_gb']:.2f} GB free", status
        elif status['secondary_has_space']:
            return True, f"Using SSD with {status['secondary_free_gb']:.2f} GB free", status
        else:
            if status['secondary_mount']:
                if show_warning:
                    return False, f"Low Disk Space! SD Card: {status['primary_free_gb']:.2f} GB, SSD: {status['secondary_free_gb']:.2f} GB. Need {self.SD_CARD_MIN_FREE_SPACE_GB} GB minimum.", status
                else:
                    # During startup, just log and return True to continue
                    print(f"[DiskSpaceManager] Low space during startup: SD: {status['primary_free_gb']:.2f} GB, SSD: {status['secondary_free_gb']:.2f} GB")
                    return True, f"Low space warning suppressed during startup", status
            else:
                if show_warning:
                    return False, f"Low Disk Space! SD Card has only {status['primary_free_gb']:.2f} GB free. Need {self.SD_CARD_MIN_FREE_SPACE_GB} GB minimum.", status
                else:
                    print(f"[DiskSpaceManager] Low space during startup: SD: {status['primary_free_gb']:.2f} GB")
                    return True, f"Low space warning suppressed during startup", status


# Create a singleton instance for easy access
disk_manager = DiskSpaceManager()


def get_active_file_path(original_path, check_space=True):
    """
    Simplified function to get the correct file path based on available disk space.
    
    Args:
        original_path (str): Original path where we want to save the file
        check_space (bool): Whether to check primary disk space before switching
                            Set to False for log files that should always use SSD when available
        
    Returns:
        str: Path to use for saving (may be on SD or SSD)
    """
    if check_space:
        active_path, _ = disk_manager.get_active_path(original_path)
    else:
        active_path, _ = disk_manager.get_active_path_without_check(original_path)
    return active_path


def can_start_measurement(show_warning=True):
    """
    Simplified function to check if measurement can start based on disk space.
    
    Args:
        show_warning (bool): Whether to show warning popup for low space
                            Set to False during startup to prevent popup
    
    Returns:
        tuple: (can_proceed, message)
    """
    can_proceed, message, _ = disk_manager.can_start_measurement(show_warning=show_warning)
    return can_proceed, message


def set_project_root(project_root):
    """
    Set the project root path for preserving directory structure.
    
    Args:
        project_root (str): Project root directory path
    """
    disk_manager.set_project_root_path(project_root)


def get_disk_status():
    """
    Get current disk status for debugging.
    
    Returns:
        dict: Dictionary with disk status information
    """
    return disk_manager.get_disk_status()


def is_using_secondary():
    """
    Check if currently using secondary disk.
    
    Returns:
        bool: True if using secondary disk
    """
    return disk_manager.is_using_secondary()


def get_active_mount():
    """
    Get the active mount point being used.
    
    Returns:
        str: Active mount point path
    """
    return disk_manager.get_active_mount()

"""
DiskSpaceManager.py - Utility for managing primary and secondary disk space
Simple solution for switching to SSD when SD card is full
"""

import os
import shutil
from datetime import datetime

class DiskSpaceManager:
    """
    Manages disk space checking and automatic switching to secondary disk (SSD)
    when primary disk (SD card) has less than 1GB free space.
    """
    
    # ============================================================
    # CONFIGURABLE LIMITS - Change these for testing
    # ============================================================
    # Minimum required free space in GB for SD card
    SD_CARD_MIN_FREE_SPACE_GB = 1.0
    
    # Minimum required free space in GB for SSD
    SSD_MIN_FREE_SPACE_GB = 1.0
    # ============================================================
    
    # Mount points for primary and secondary drives
    PRIMARY_MOUNT = "/"           # SD card root partition
    SECONDARY_MOUNT = "/media/SDisk"  # SSD mount point (from your df output)
    SECONDARY_MOUNT_ALT = "/media/ssd"  # Alternative SSD mount point
    
    def __init__(self):
        """Initialize the disk space manager"""
        self._is_using_secondary = False
        self._active_base_path = None
        self._project_root_path = None  # Store the project root path
        self._preserve_full_path = True  # Preserve full path including home
        
    def set_project_root_path(self, project_root):
        """
        Set the project root path to preserve folder structure on secondary disk.
        
        Args:
            project_root (str): The absolute path to the project root directory
        """
        self._project_root_path = project_root
        print(f"[DiskSpaceManager] Project root path set to: {project_root}")
    
    def set_preserve_full_path(self, preserve):
        """
        Set whether to preserve the full absolute path including /home.
        
        Args:
            preserve (bool): True to preserve full path, False to preserve only relative to project root
        """
        self._preserve_full_path = preserve
        
    def _get_free_space_gb(self, path):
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
            _, _, free = shutil.disk_usage(path)
            free_gb = free / (1024 ** 3)
            return free_gb
        except Exception as e:
            print(f"[DiskSpaceManager] Error checking space for {path}: {e}")
            return 0.0
    
    def _find_secondary_mount(self):
        """
        Find the available secondary disk mount point.
        
        Returns:
            str or None: Path to secondary disk mount point if found
        """
        # Check primary secondary mount point
        if os.path.exists(self.SECONDARY_MOUNT) and os.path.ismount(self.SECONDARY_MOUNT):
            # Test write permission
            test_file = os.path.join(self.SECONDARY_MOUNT, ".write_test")
            try:
                with open(test_file, 'w') as f:
                    f.write("test")
                os.remove(test_file)
                return self.SECONDARY_MOUNT
            except (IOError, OSError):
                print(f"[DiskSpaceManager] No write permission on {self.SECONDARY_MOUNT}")
        
        # Check alternative mount point
        if os.path.exists(self.SECONDARY_MOUNT_ALT) and os.path.ismount(self.SECONDARY_MOUNT_ALT):
            test_file = os.path.join(self.SECONDARY_MOUNT_ALT, ".write_test")
            try:
                with open(test_file, 'w') as f:
                    f.write("test")
                os.remove(test_file)
                return self.SECONDARY_MOUNT_ALT
            except (IOError, OSError):
                print(f"[DiskSpaceManager] No write permission on {self.SECONDARY_MOUNT_ALT}")
        
        # Try to find any mounted drive with large capacity
        try:
            with open('/proc/mounts', 'r') as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2:
                        mount_point = parts[1]
                        # Look for common mount points that might be the SSD
                        if ('media' in mount_point or 'mnt' in mount_point) and mount_point != self.PRIMARY_MOUNT:
                            # Check if it has decent free space and write permission
                            free_gb = self._get_free_space_gb(mount_point)
                            if free_gb > self.SSD_MIN_FREE_SPACE_GB:
                                # Test write permission
                                test_file = os.path.join(mount_point, ".write_test")
                                try:
                                    with open(test_file, 'w') as tf:
                                        tf.write("test")
                                    os.remove(test_file)
                                    return mount_point
                                except:
                                    continue
        except Exception:
            pass
        
        return None

    def _get_absolute_path_from_root(self, original_path):
        """
        Get the absolute path from root (starting with /) for the original path.
        This preserves the full directory structure including /home.
        
        Args:
            original_path (str): The original absolute path
            
        Returns:
            str: Absolute path from root (starting with /)
        """
        # Get the absolute path
        abs_path = os.path.abspath(original_path)
        
        # Remove the leading slash to get the relative path from root
        # e.g., "/home/firstview/..." becomes "home/firstview/..."
        if abs_path.startswith('/'):
            rel_from_root = abs_path[1:]  # Remove leading slash
        else:
            rel_from_root = abs_path
        
        return rel_from_root

    def get_active_path(self, original_path):
        """
        Determine which disk to use for file storage.
        Automatically switches to SSD if primary disk has low space.
        
        Args:
            original_path (str): Original full path where we want to save files
            
        Returns:
            tuple: (active_path, is_using_secondary)
                        - active_path: Path to use for saving files
                        - is_using_secondary: True if using SSD, False if using SD card
        """
        # Check primary disk free space
        primary_free_gb = self._get_free_space_gb(self.PRIMARY_MOUNT)
        
        # If primary has enough space, use original path
        if primary_free_gb >= self.SD_CARD_MIN_FREE_SPACE_GB:
            self._is_using_secondary = False
            self._active_base_path = None
            return original_path, False
        
        # Primary is low on space, try to use secondary disk
        secondary_mount = self._find_secondary_mount()
        
        if secondary_mount:
            # Check secondary disk free space
            secondary_free_gb = self._get_free_space_gb(secondary_mount)
            
            if secondary_free_gb >= self.SSD_MIN_FREE_SPACE_GB:
                # Build the full path preserving the entire directory structure
                # Get the absolute path from root (minus the leading slash)
                # Example: original_path = "/home/firstview/Meeran/.../data/12_05_2026/file.txt"
                # rel_from_root = "home/firstview/Meeran/.../data/12_05_2026/file.txt"
                # secondary_path = "/media/SDisk/" + rel_from_root
                # Result: "/media/SDisk/home/firstview/Meeran/.../data/12_05_2026/file.txt"
                
                # Get the absolute path relative to root (remove leading slash)
                abs_path = os.path.abspath(original_path)
                if abs_path.startswith('/'):
                    rel_from_root = abs_path[1:]  # Remove the leading slash
                else:
                    rel_from_root = abs_path
                
                # Build the secondary path
                secondary_path = os.path.join(secondary_mount, rel_from_root)
                
                # Create the directory structure on secondary disk
                os.makedirs(os.path.dirname(secondary_path), exist_ok=True)
                
                self._is_using_secondary = True
                self._active_base_path = secondary_mount
                print(f"[DiskSpaceManager] Switching to secondary disk: {secondary_mount}")
                print(f"[DiskSpaceManager]   -> SD free: {primary_free_gb:.2f} GB (limit: {self.SD_CARD_MIN_FREE_SPACE_GB} GB)")
                print(f"[DiskSpaceManager]   -> SSD free: {secondary_free_gb:.2f} GB (limit: {self.SSD_MIN_FREE_SPACE_GB} GB)")
                print(f"[DiskSpaceManager]   -> Original path: {original_path}")
                print(f"[DiskSpaceManager]   -> Relative from root: {rel_from_root}")
                print(f"[DiskSpaceManager]   -> Secondary path: {secondary_path}")
                return secondary_path, True
            else:
                # Secondary disk also low on space
                print(f"[DiskSpaceManager] Secondary disk also low: {secondary_free_gb:.2f} GB")
                return original_path, False
        else:
            # No secondary disk found, continue with primary (will trigger low space alert)
            print(f"[DiskSpaceManager] No secondary disk found, primary has {primary_free_gb:.2f} GB free")
            return original_path, False

    def get_active_path_without_check(self, original_path):
        """
        Get the secondary disk path without checking primary disk space.
        Useful for log files that should always use secondary disk when available.
        
        Args:
            original_path (str): Original full path where we want to save files
            
        Returns:
            tuple: (active_path, is_using_secondary)
        """
        secondary_mount = self._find_secondary_mount()
        
        if secondary_mount:
            # Get the absolute path relative to root (remove leading slash)
            abs_path = os.path.abspath(original_path)
            if abs_path.startswith('/'):
                rel_from_root = abs_path[1:]  # Remove the leading slash
            else:
                rel_from_root = abs_path
            
            # Build the secondary path
            secondary_path = os.path.join(secondary_mount, rel_from_root)
            os.makedirs(os.path.dirname(secondary_path), exist_ok=True)
            return secondary_path, True
        
        return original_path, False

    def is_using_secondary(self):
        """
        Check if we are currently using the secondary disk.
        
        Returns:
            bool: True if using secondary disk
        """
        return self._is_using_secondary
    
    def get_active_mount(self):
        """
        Get the active mount point being used.
        
        Returns:
            str: Active mount point path
        """
        if self._is_using_secondary:
            secondary_mount = self._find_secondary_mount()
            return secondary_mount if secondary_mount else self.PRIMARY_MOUNT
        return self.PRIMARY_MOUNT
    
    def get_disk_status(self):
        """
        Get status of both primary and secondary disks.
        
        Returns:
            dict: Dictionary with disk status information
        """
        primary_free_gb = self._get_free_space_gb(self.PRIMARY_MOUNT)
        secondary_mount = self._find_secondary_mount()
        secondary_free_gb = self._get_free_space_gb(secondary_mount) if secondary_mount else 0
        
        primary_has_space = primary_free_gb >= self.SD_CARD_MIN_FREE_SPACE_GB
        secondary_has_space = secondary_mount and secondary_free_gb >= self.SSD_MIN_FREE_SPACE_GB
        
        return {
            'primary_mount': self.PRIMARY_MOUNT,
            'primary_free_gb': primary_free_gb,
            'primary_limit_gb': self.SD_CARD_MIN_FREE_SPACE_GB,
            'primary_has_space': primary_has_space,
            'secondary_mount': secondary_mount,
            'secondary_free_gb': secondary_free_gb,
            'secondary_limit_gb': self.SSD_MIN_FREE_SPACE_GB,
            'secondary_has_space': secondary_has_space,
            'using_secondary': self._is_using_secondary,
            'can_proceed': primary_has_space or secondary_has_space
        }
    
    def can_start_measurement(self, show_warning=True):
        """
        Check if there is enough space on any available disk to start a measurement.
        Returns True if space is available, False if both disks are low.
        
        Args:
            show_warning (bool): Whether to show warning message (default True)
                                 Set to False during startup to prevent popups
        
        Returns:
            tuple: (can_proceed, message, status_dict)
        """
        status = self.get_disk_status()
        
        if status['primary_has_space']:
            return True, f"SD Card has {status['primary_free_gb']:.2f} GB free", status
        elif status['secondary_has_space']:
            return True, f"Using SSD with {status['secondary_free_gb']:.2f} GB free", status
        else:
            if status['secondary_mount']:
                if show_warning:
                    return False, f"Low Disk Space! SD Card: {status['primary_free_gb']:.2f} GB, SSD: {status['secondary_free_gb']:.2f} GB. Need {self.SD_CARD_MIN_FREE_SPACE_GB} GB minimum.", status
                else:
                    # During startup, just log and return True to continue
                    print(f"[DiskSpaceManager] Low space during startup: SD: {status['primary_free_gb']:.2f} GB, SSD: {status['secondary_free_gb']:.2f} GB")
                    return True, f"Low space warning suppressed during startup", status
            else:
                if show_warning:
                    return False, f"Low Disk Space! SD Card has only {status['primary_free_gb']:.2f} GB free. Need {self.SD_CARD_MIN_FREE_SPACE_GB} GB minimum.", status
                else:
                    print(f"[DiskSpaceManager] Low space during startup: SD: {status['primary_free_gb']:.2f} GB")
                    return True, f"Low space warning suppressed during startup", status


# Create a singleton instance for easy access
disk_manager = DiskSpaceManager()


def get_active_file_path(original_path, check_space=True):
    """
    Simplified function to get the correct file path based on available disk space.
    
    Args:
        original_path (str): Original path where we want to save the file
        check_space (bool): Whether to check primary disk space before switching
                            Set to False for log files that should always use SSD when available
        
    Returns:
        str: Path to use for saving (may be on SD or SSD)
    """
    if check_space:
        active_path, _ = disk_manager.get_active_path(original_path)
    else:
        active_path, _ = disk_manager.get_active_path_without_check(original_path)
    return active_path


def can_start_measurement(show_warning=True):
    """
    Simplified function to check if measurement can start based on disk space.
    
    Args:
        show_warning (bool): Whether to show warning popup for low space
                            Set to False during startup to prevent popup
    
    Returns:
        tuple: (can_proceed, message)
    """
    can_proceed, message, _ = disk_manager.can_start_measurement(show_warning=show_warning)
    return can_proceed, message


def set_project_root(project_root):
    """
    Set the project root path for preserving directory structure.
    
    Args:
        project_root (str): Project root directory path
    """
    disk_manager.set_project_root_path(project_root)


def get_disk_status():
    """
    Get current disk status for debugging.
    
    Returns:
        dict: Dictionary with disk status information
    """
    return disk_manager.get_disk_status()


def is_using_secondary():
    """
    Check if currently using secondary disk.
    
    Returns:
        bool: True if using secondary disk
    """
    return disk_manager.is_using_secondary()


def get_active_mount():
    """
    Get the active mount point being used.
    
    Returns:
        str: Active mount point path
    """
    return disk_manager.get_active_mount()




    

def get_disk_status_data():
    """
    Get structured disk status data.
    
    Returns:
        dict: Dictionary containing disk status information
    """
    status = disk_manager.get_disk_status()
    
    if status['using_secondary'] and status['secondary_mount']:
        return {
            'using_secondary': True,
            'storage_type': 'SSD',
            'mount_path': status['secondary_mount'],
            'free_space': status['secondary_free_gb'],
        }
    else:
        return {
            'using_secondary': False,
            'storage_type': 'SD Card',
            'mount_path': None,
            'free_space': status['primary_free_gb'],
        }


def get_disk_status_rich_text():
    """
    Get rich text HTML string for disk status with different colors.
    Labels in #72B6DC, values in white.
    
    Returns:
        str: HTML formatted text with colors
    """
    data = get_disk_status_data()
    
    if data['using_secondary']:
        # SSD mode
        return (f'<span style="color: #72B6DC;">STORAGE:</span> '
                f'<span style="color: #FFFFFF;"> SSD ({data["mount_path"]}) | </span>'
                f'<span style="color: #72B6DC;">Free:</span> '
                f'<span style="color: #FFFFFF;"> {data["free_space"]:.1f} GB</span>')
    else:
        # SD Card mode
        return (f'<span style="color: #72B6DC;">STORAGE:</span> '
                f'<span style="color: #FFFFFF;"> SD Card | </span>'
                f'<span style="color: #72B6DC;">Free:</span> '
                f'<span style="color: #FFFFFF;"> {data["free_space"]:.1f} GB</span>')    