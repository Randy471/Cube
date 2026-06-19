import sys
import os
import shutil
import time
import threading
import csv
import paramiko
import faulthandler
import numpy as np
import pyqtgraph as pg
import integrate
import tarfile
import struct
from TitleBar import TitleBar
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTextEdit, QLabel,
    QSizePolicy, QScrollArea, QLineEdit,QMessageBox
)
from PyQt5.QtCore import Qt, pyqtSignal, pyqtSlot, QThread, QObject
from datetime import datetime
from scp import SCPClient
from PyQt5.QtGui import QColor
from sysv_ipc import MessageQueue, IPC_CREAT
from integrate import VOC_Solenoid_Valve_on, VOC_Solenoid_Valve_off, Exhaust_Solenoid_Valve_on,Exhaust_Solenoid_Valve_off, get_enable_bricklet, get_sv1_relay, MFC_open_nitrogen_flow, set_mfc_zero, get_Argon_flow_rate
faulthandler.enable()
# Constants for SSH
REMOTE_PORT = 22
USERNAME = "root"
PASSWORD = "voc@123"
REMOTE_SCRIPT = "/opt/chip_calibration_controller.py"
REMOTE_CALIB_FOLDER = "/opt" # SM_ and CM_ binary files are generated here
REMOTE_TMP_FOLDER = "/media/media/measurement/tmp"
SCP_GET_HARD_TIMEOUT_SEC = 7  # Hard timeout for each scp.get() in seconds

CMD_ID_UPLOAD   = 2
UPLOAD_MSGQ_KEY = 0x1000

def get_current_timestamp():
    """Returns current date and time in YYYYMMDD_HHMMSS format"""
    now = datetime.now()
    return now.strftime("%Y%m%d_%H%M%S")

def get_current_date():
    """Returns current date in YYYYMMDD format"""
    now = datetime.now()
    return now.strftime("%Y%m%d")

def get_current_date_folder():
    """Returns current date in DD_MM_YYYY format for folder naming"""
    now = datetime.now()
    return now.strftime("%d_%m_%Y")

def create_ssh_clients(ip_address):
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        ssh.connect(ip_address,port=REMOTE_PORT,username=USERNAME,password=PASSWORD,timeout=10,look_for_keys=False,allow_agent=False)
    except paramiko.AuthenticationException:
        raise Exception("Authentication failed. Please check your SSH username/password.")
    except Exception as e:
        raise Exception(f"SSH connection failed: {str(e)}")

    # Get transport and enable keepalive
    transport = ssh.get_transport()
    transport.set_keepalive(5)  
    transport.sock.settimeout(15)  
    scp = SCPClient(transport)
    return ssh, scp
    
def run_remote_command(self,ssh_client, command): 
    print(f"Executing remote command: {command}")
    stdin, stdout, stderr = ssh_client.exec_command(command)
    """
    check whether chip_calibration_controller.py is still running.
    """
    while not stdout.channel.exit_status_ready():     
        if self.should_stop:
            print("stopping remote command due to network down")
            try:
                ssh_client.close()
            except:
                pass
            return "","stopped by cleanup"
        time.sleep(0.5)

    output = stdout.read().decode()
    error = stderr.read().decode()
    if output:
        print("Output:\n", output)
    if error:
        print("Error:\n", error)
    return output, error

class Worker(QObject):
    terminal_message = pyqtSignal(str)
    update_status = pyqtSignal(str, str)
    update_plots = pyqtSignal(str, float, float, bool, bool)
    measurement_completed = pyqtSignal(list, str)
    measurement_failed = pyqtSignal(str)
    finished = pyqtSignal()
    def __init__(self, shared_state, device_ip, device_id, initial_vsd, target_current,volt_start, volt_stop, date_str):
        super().__init__()
        self.shared_state = shared_state
        self.device_ip = device_ip
        self.device_id = device_id
        self.initial_vsd = initial_vsd
        self.target_current = target_current
        self.volt_start = volt_start 
        self.date_str = date_str
        self.volt_stop = volt_stop
        self.should_stop = False
        self.ssh = None
        self.scp = None
        self.mqId_upload = MessageQueue(UPLOAD_MSGQ_KEY, IPC_CREAT)
 
    def format_message(self, message):
        if message:
            timestamp = datetime.now().strftime("%H:%M:%S")
            return f"[{timestamp}] {self.device_id} ({self.device_ip}): {message}"
        return ""
    
    def rename_file_with_current_timestamp(self, original_filename, current_timestamp):
        """
        Rename all files with current system date and time.
        Handles different file patterns:
        - SM_-2.0_0.5_rawtext1_OLD_TIMESTAMP -> SM_-2.0_0.5_rawtext1_NEW_TIMESTAMP
        - CM_rawtext_OLD_TIMESTAMP -> CM_rawtext_NEW_TIMESTAMP
        - Avg_curr_OLD_TIMESTAMP.txt -> Avg_curr_NEW_TIMESTAMP.txt
        - dev_status_OLD_TIMESTAMP.json -> dev_status_NEW_TIMESTAMP.json
        - dev_status_OLD_TIMESTAMP.npy -> dev_status_NEW_TIMESTAMP.npy
        - Vg_Vsd_2set_OLD_TIMESTAMP.txt -> Vg_Vsd_2set_NEW_TIMESTAMP.txt
        """
        #current_timestamp = get_current_timestamp()
        
        # Handle SM files: SM_-2.0_0.5_rawtext1_20260523_114331
        if original_filename.startswith('SM_') and 'rawtext' in original_filename:
            parts = original_filename.split('_')
            if len(parts) >= 5:
                # Keep everything except last 2 parts (old date and time)
                new_parts = parts[:-2] + [current_timestamp]
                new_filename = '_'.join(new_parts)
            else:
                new_filename = f"{original_filename}_{current_timestamp}"
        
        # Handle CM files: CM_rawtext_20260523_114331
        elif original_filename.startswith('CM_rawtext_'):
            parts = original_filename.split('_')
            if len(parts) >= 3:
                # Keep CM_rawtext and replace timestamp
                new_parts = parts[:2] + [current_timestamp]
                new_filename = '_'.join(new_parts)
            else:
                new_filename = f"{original_filename}_{current_timestamp}"
        
        # Handle Avg_curr files: Avg_curr_20260523_114331.txt
        elif original_filename.startswith('Avg_curr_') and original_filename.endswith('.txt'):
            parts = original_filename.replace('.txt', '').split('_')
            if len(parts) >= 3:
                new_parts = parts[:2] + [current_timestamp]
                new_filename = '_'.join(new_parts) + '.txt'
            else:
                base_name = original_filename.replace('.txt', '')
                new_filename = f"{base_name}_{current_timestamp}.txt"
        
        # Handle dev_status files: dev_status_20260523_114331.json or .npy
        elif original_filename.startswith('dev_status_'):
            parts = original_filename.replace('.json', '').replace('.npy', '').split('_')
            extension = '.json' if original_filename.endswith('.json') else '.npy' if original_filename.endswith('.npy') else ''
            if len(parts) >= 3 and extension:
                new_parts = parts[:2] + [current_timestamp]
                new_filename = '_'.join(new_parts) + extension
            else:
                base_name = original_filename.replace(extension, '')
                new_filename = f"{base_name}_{current_timestamp}{extension}"
        
        # Handle Vg_Vsd_2set files: Vg_Vsd_2set_20260523_114331.txt
        elif original_filename.startswith('Vg_Vsd_2set_') and original_filename.endswith('.txt'):
            parts = original_filename.replace('.txt', '').split('_')
            if len(parts) >= 5:
                # Vg_Vsd_2set_OLD_DATE_OLD_TIME.txt
                new_parts = parts[:3] + [current_timestamp]
                new_filename = '_'.join(new_parts) + '.txt'
            else:
                base_name = original_filename.replace('.txt', '')
                new_filename = f"{base_name}_{current_timestamp}.txt"
        
        else:
            new_filename = original_filename
            
        return new_filename

    def update_rawtext_header(self, filename: str, shared_state):
        """
        Update the rawtext header for SM and CM files after file transfer is completed.
        - parse_type = 1 for calibration sweep (SM) files
        - parse_type = 2 for calibration measurement (CM) files
        """
        header_format = (
            "<" +
            "I" +            # 0: m_FileFormat (parse_type)
            "I" +            # 1: m_StartTimestamp
            "Q" +            # 2: m_Sensor1SerialNo
            "I" +            # 3: m_MeasurementCnt1
            "Q" +            # 4: m_Sensor2SerialNo
            "I" +            # 5: m_MeasurementCnt2
            "I" +            # 6: m_MeasurementRate
            "I" +            # 7: m_AlgorithmMode
            "f" * 8 +        # 8-15: m_SensorXTempY and HumiY (8 floats)
            "d" * 8 +        # 16-23: m_ProxiData[0-7] (8 doubles)
            "32s" +          # 24: App Version
            "32s" +          # 25: Pi Serial
            "d" * 2 +        # 26-27: Padding (2 doubles)
            "I" * 16 +       # 28-43: ADC Channel Sel (16 unsigned ints)
            "16s" +          # 44: SensorID 1
            "16s" +          # 45: SensorID 2
            "16s" +          # 46: SampleID 1
            "16s" +          # 47: SampleID 2
            "I" +            # 48: m_MeasAbortCnt1
            "I" +            # 49: m_MeasAbortCnt2
            "I" +            # 50: m_TestResult
            "d" * 32 +       # 51-82: Vsd list of 32 values (32 doubles)
            "d" * 32 +       # 83-114: Vg list of 32 values (32 doubles)
            # New implementation fields
            "f" +            # 115: Sample heat
            "f" +            # 116: Coil heat
            "f" +            # 117: Mixing constant
            "f" +            # 118: N2 % of full scale
            "d" +            # 119: T1 time
            "d" +            # 120: T2 time
            "d" +            # 121: T3 time
            "d" +            # 122: Backflush time
            "B" +            # 123: Backflush auto (uint8_t)
            "I" +            # 124: Calibration filename length
            "255s"           # 125: Calibration filename (max 255 chars)
        )

        header_size = struct.calcsize(header_format)

        # Get values from integrate module and shared_state
        Mixing_constant = integrate.get_mixingconstant() if hasattr(integrate, 'get_mixingconstant') else 0.0
        N2_Full_Scale = integrate.get_N2_Full_Scale() if hasattr(integrate, 'get_N2_Full_Scale') else 0.0
        Sample_Heat = integrate.get_heater_temperature() if hasattr(integrate, 'get_heater_temperature') else 0.0
        Coil_Heat = integrate.get_tubing_coil_temp() if hasattr(integrate, 'get_tubing_coil_temp') else 0.0
        Backflush_time = integrate.get_N2_Period() if hasattr(integrate, 'get_N2_Period') else 0.0
        Time_t1 = integrate.get_t1() if hasattr(integrate, 'get_t1') else 0.0
        Time_t2 = integrate.get_t2() if hasattr(integrate, 'get_t2') else 0.0
        Time_t3 = integrate.get_t3() if hasattr(integrate, 'get_t3') else 0.0
        Backflush_auto = 1 if shared_state.get_BackFlush_Auto() else 0

        # Calibration sweep parameters (from the Worker class inputs)
        initial_vsd = self.initial_vsd if hasattr(self, 'initial_vsd') else 0.0
        target_current = self.target_current if hasattr(self, 'target_current') else 0.0
        volt_start = self.volt_start if hasattr(self, 'volt_start') else 0.0
        volt_stop = self.volt_stop if hasattr(self, 'volt_stop') else 0.0

        # For calibration sweep, Vg_min = volt_stop, Vg_max = volt_start
        vg_min = volt_stop  # Negative value (e.g., -2.0)
        vg_max = volt_start  # Positive value (e.g., 0.5)

        # Check if file exists
        if not os.path.exists(filename):
            print(f"[DEBUG] File not found for header update: {filename}")
            return

        # Determine parse_type based on filename
        base_filename = os.path.basename(filename)
        if base_filename.startswith('SM_'):
            parse_type = 1  # Calibration Sweep
        elif base_filename.startswith('CM_'):
            parse_type = 2  # Calibration Measurement
        else:
            print(f"[DEBUG] Skipping header update for non-SM/CM file: {base_filename}")
            return

        try:
            # Read existing header
            with open(filename, "rb") as f:
                header_bytes = f.read(header_size)

            if len(header_bytes) < header_size:
                print(f"File too small for full header: {filename}")
                return

            header_list = list(struct.unpack(header_format, header_bytes))

            # ======================================================
            # SET PARSE_TYPE (m_FileFormat at index 0)
            # ======================================================
            header_list[0] = parse_type
            print(f"[DEBUG] Setting parse_type = {parse_type} for {base_filename}")

            # Modify sensor serial numbers (indices 2 and 4)
            header_list[2] = 0  # m_Sensor1SerialNo
            header_list[4] = 0  # m_Sensor2SerialNo

            # ======================================================
            # STORE CALIBRATION PARAMETERS IN ProxiData[0-7]
            # ======================================================
            # ProxiData[0] = Initial Vsd
            # ProxiData[1] = Vg_min (minimum voltage - negative value)
            # ProxiData[2] = Vg_max (maximum voltage - positive value)
            # ProxiData[3] = Target current (in nA)
            # ProxiData[4] = Mixing constant (for CM files)
            # ProxiData[5] = N2 Full Scale (for CM files)
            # ProxiData[6] = Reserved
            # ProxiData[7] = Reserved
            header_list[16] = float(initial_vsd)      # Initial Vsd
            header_list[17] = float(vg_min)           # Vg_min (negative)
            header_list[18] = float(vg_max)           # Vg_max (positive)
            header_list[19] = float(target_current)   # Target current in nA
            header_list[20] = float(Mixing_constant)  # Mixing constant
            header_list[21] = float(N2_Full_Scale)    # N2 % of full scale
            header_list[22] = 0.0                    # Reserved
            header_list[23] = 0.0                    # Reserved

            print(f"[DEBUG] Calibration Parameters stored:")
            print(f"  parse_type: {parse_type}")
            print(f"  ProxiData[0] - Initial Vsd: {initial_vsd}")
            print(f"  ProxiData[1] - Vg_min: {vg_min}")
            print(f"  ProxiData[2] - Vg_max: {vg_max}")
            print(f"  ProxiData[3] - Target current: {target_current} nA")
            print(f"  ProxiData[4] - Mixing constant: {Mixing_constant}")
            print(f"  ProxiData[5] - N2 Full Scale: {N2_Full_Scale}")

            # Store App Version & Pi Serial (indices 24 and 25)
            app_version = shared_state.get_MVP_Device_Version()
            pi_serial = shared_state.get_Raspberrypi_Serial_Number()

            app_version_bytes = app_version.encode("utf-8")[:32].ljust(32, b'\x00')
            pi_serial_bytes = pi_serial.encode("utf-8")[:32].ljust(32, b'\x00')

            header_list[24] = app_version_bytes
            header_list[25] = pi_serial_bytes

            # Store Sample_Heat and Coil_Heat in Padding doubles (indices 26 and 27)
            header_list[26] = float(Sample_Heat)
            header_list[27] = float(Coil_Heat)

            # Store SensorID / SampleID (indices 44-47)
            sn1_number = str(shared_state.get_var_Sensor_SN1()).encode("utf-8")[:16].ljust(16, b'\x00')
            sn2_number = str(shared_state.get_var_Sensor_SN2()).encode("utf-8")[:16].ljust(16, b'\x00')
            sample1_id = str(shared_state.get_var_Sample_ID1()).encode("utf-8")[:16].ljust(16, b'\x00')
            sample2_id = str(shared_state.get_var_Sample_ID2()).encode("utf-8")[:16].ljust(16, b'\x00')

            header_list[44] = sn1_number
            header_list[45] = sn2_number
            header_list[46] = sample1_id
            header_list[47] = sample2_id

            # ======================================================
            # STORE PER-CHANNEL CALIBRATION DATA (indices 51-114)
            # For calibration sweep/measurement, use the same values for all channels
            # ======================================================
            for i in range(32):
                header_list[51 + i] = float(initial_vsd)  # Vsd list
                header_list[83 + i] = float(vg_min)       # Vg list

            # Set m_TestResult to 0 for calibration files (no associated calibration file)
            header_list[50] = 0

            # ======================================================
            # STORE NEW IMPLEMENTATION FIELDS (indices 115-125)
            # ======================================================
            header_list[115] = float(Sample_Heat)
            header_list[116] = float(Coil_Heat)
            header_list[117] = float(Mixing_constant)
            header_list[118] = float(N2_Full_Scale)
            header_list[119] = float(Time_t1)
            header_list[120] = float(Time_t2)
            header_list[121] = float(Time_t3)
            header_list[122] = float(Backflush_time)
            header_list[123] = Backflush_auto
            header_list[124] = 0  # No associated calibration filename for SM/CM files
            header_list[125] = b'\x00' * 255

            print(f"[DEBUG] New Implementation Fields:")
            print(f"  Sample_Heat: {Sample_Heat}")
            print(f"  Coil_Heat: {Coil_Heat}")
            print(f"  Mixing_constant: {Mixing_constant}")
            print(f"  N2_Full_Scale: {N2_Full_Scale}")
            print(f"  T1: {Time_t1}, T2: {Time_t2}, T3: {Time_t3}")
            print(f"  Backflush_time: {Backflush_time}, Backflush_auto: {Backflush_auto}")

            # Write back updated header
            updated_header = struct.pack(header_format, *header_list)

            with open(filename, "r+b") as f:
                f.seek(0)
                f.write(updated_header)

            print(f"[DEBUG] Header updated successfully for: {base_filename} with parse_type={parse_type}")
            self.terminal_message.emit(self.format_message(f"Header updated for: {base_filename} (parse_type={parse_type})"))

        except Exception as e:
            print(f"[ERROR] Failed to update header for {filename}: {e}")
            self.terminal_message.emit(self.format_message(f"Failed to update header for {base_filename}: {str(e)}"))

    def run(self):
        self.should_stop = False
        transferred_files = []

        local_tmp_folder = None      

        try:
            # --------------------------------------------------
            # SSH connection
            # --------------------------------------------------
            self.ssh, self.scp = create_ssh_clients(self.device_ip)
            self.terminal_message.emit(self.format_message("SSH connection established"))

            # --------------------------------------------------
            # Run remote measurement script
            # --------------------------------------------------
            command = (
                f"python3 {REMOTE_SCRIPT} -keepIVg "
                f"--initial_vsd {self.initial_vsd} "
                f"--target_current {self.target_current} "
                f"--volt_start {self.volt_start} "
                f"--volt_stop {self.volt_stop}"
            )

            # Bricklet implementations (14/01/26)
            if integrate.get_enable_bricklet():
                integrate.sv1_relay = get_sv1_relay()
                if (not Exhaust_Solenoid_Valve_on(integrate.sv1_relay)):
                    print("<BT> Failed to set Exhaust Solenoid Valve to ON/Open 2f3R SW0")
                    self.terminal_message.emit("<BT> Failed to set Exhaust Solenoid Valve to ON/Open 2f3R SW0")
                    self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to ON/Open 2f3R SW0 <Bricklet Failure>")
                    self.shared_state.set_measurement_failed(True)
                    return False

                print(f" Turn on Exhaust Solenoid Valve")
                self.terminal_message.emit(f" Turn on Exhaust Solenoid Valve")

                app_version = self.shared_state.get_MVP_Device_Version().rsplit("_", 1)[-1]
                if app_version == "2.0":
                    print("YMT 2.0")
                    voc_none = " "
                    for serial_port in integrate.serial_ports_2_0:
                        MFC_open_nitrogen_flow(integrate.mfc_sfc6, serial_port, voc_none , get_Argon_flow_rate(), None)
                else:
                    print("YMT else")
                    for serial_port, vserial_port in zip(integrate.nirogen_serial_ports, integrate.voc_serial_ports):
                        MFC_open_nitrogen_flow(integrate.mfc_sfc6, serial_port, vserial_port, get_Argon_flow_rate(), None)

            self.terminal_message.emit(self.format_message(f"Running: {command}"))

            output, error = run_remote_command(self,self.ssh, command)  
            # --------------------------------------------------
            # MFC and Solenoid Valve turn off (14/01/26)
            # ------------------------------------------------
            if integrate.get_enable_bricklet():
                if app_version == "2.0":
                    for serial_port in integrate.serial_ports_2_0:
                        print(f"Serial Port = {serial_port}")
                        if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                            print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                            self.shared_state.set_measurement_failed(True)
                else:    
                    for serial_port in integrate.serial_ports:
                        print(f"Serial Port = {serial_port}")
                        if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                            print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                            self.shared_state.set_measurement_failed(True)

                integrate.sv1_relay = get_sv1_relay()
                if not Exhaust_Solenoid_Valve_off(integrate.sv1_relay):
                    print("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.terminal_message.emit("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0 <Bricklet Failure>")
                    self.shared_state.set_measurement_failed(False)
                    return False

                print(f" Turn off Exhaust Solenoid Valve")
                self.terminal_message.emit(f" Turn off Exhaust Solenoid Valve")

            if "RuntimeWarning" in error and "Mean of empty slice" in error:
                self.terminal_message.emit(
                    self.format_message("Warning (ignored): Mean of empty slice in averaging")
                )
            elif error.strip() and "Traceback" in error:
                self.terminal_message.emit(
                    self.format_message(f"Remote script failed:\n{error}")
                )
                self.measurement_failed.emit("Remote script crashed")
                return

            self.terminal_message.emit(self.format_message("Measurement script completed"))

            # --------------------------------------------------
            # IMPORTANT: Get current date AFTER measurement completion
            # This handles the midnight crossover case
            # --------------------------------------------------
            current_date_for_folder = get_current_date_folder()
            
            # --------------------------------------------------
            # Prepare local calibration folder with current date
            # --------------------------------------------------
            from DiskSpaceManager import get_active_file_path

            BASE_DIR = os.path.dirname(os.path.abspath(__file__))
            today_folder = os.path.join(BASE_DIR, 'data', self.date_str)

            # Use DiskSpaceManager to get correct path
            original_path = today_folder
            active_path = get_active_file_path(original_path)

            # If using secondary disk, update the base path
            if active_path != original_path:
                # Extract the new today folder from the active path
                # The active path includes 'data/DD_MM_YYYY' structure
                today_folder = active_path

            calib_folder = os.path.join(today_folder, 'calibrationData')
            os.makedirs(calib_folder, exist_ok=True)

            # --------------------------------------------------
            # Create LOCAL timestamped TMP folder with current timestamp
            # --------------------------------------------------
            current_timestamp = get_current_timestamp()
            local_tmp_folder = os.path.join(today_folder, f"tmp_{current_timestamp}")
            os.makedirs(local_tmp_folder, exist_ok=True)

            # --------------------------------------------------
            # Scan remote tmp folder
            # --------------------------------------------------
            self.terminal_message.emit(
                self.format_message("Scanning tmp folder for supporting files...")
            )

            _, stdout, _ = self.ssh.exec_command(
                f"ls -1 {REMOTE_TMP_FOLDER} 2>/dev/null || echo ''"
            )
            tmp_files = [f.strip() for f in stdout.readlines() if f.strip()]

            # --------------------------------------------------
            # Collect target files
            # --------------------------------------------------
            target_files = []
            vg_vsd_2set_files = []
            sm_files = []
            cm_files = []
            avg_curr_files = []
            dev_status_json_files = []
            dev_status_npy_files = []

            for f in tmp_files:
                if f.startswith('Avg_curr_') and f.endswith('.txt'):
                    avg_curr_files.append(f)
                    target_files.append((os.path.join(REMOTE_TMP_FOLDER, f), f))
                
                elif f.startswith('dev_status_') and f.endswith('.json'):
                    dev_status_json_files.append(f)
                    target_files.append((os.path.join(REMOTE_TMP_FOLDER, f), f))
                
                elif f.startswith('dev_status_') and f.endswith('.npy'):
                    dev_status_npy_files.append(f)
                    target_files.append((os.path.join(REMOTE_TMP_FOLDER, f), f))
                
                # Collect SM rawtext files
                elif f.startswith('SM_') and 'rawtext' in f:
                    sm_files.append(f)
                    target_files.append((os.path.join(REMOTE_TMP_FOLDER, f), f))
                
                # Collect CM rawtext files  
                elif f.startswith('CM_rawtext_'):
                    cm_files.append(f)
                    target_files.append((os.path.join(REMOTE_TMP_FOLDER, f), f))

                elif f.startswith('Vg_Vsd_2set_') and f.endswith('.txt'):
                    vg_vsd_2set_files.append(f)

            # --------------------------------------------------
            # Handle Vg_Vsd_2set files
            # --------------------------------------------------
            if vg_vsd_2set_files:
                vg_vsd_2set_files.sort()
                latest_vg_vsd = vg_vsd_2set_files[-1]
                remote_latest_path = os.path.join(REMOTE_TMP_FOLDER, latest_vg_vsd)

                target_files.append((remote_latest_path, latest_vg_vsd))
                target_files.append((remote_latest_path, 'Vg_Vsd_2set.txt'))

                self.terminal_message.emit(
                    self.format_message(f"Latest Vg_Vsd selected: {latest_vg_vsd}")
                )
            else:
                self.terminal_message.emit(
                    self.format_message("No Vg_Vsd_2set file found")
                )

            # --------------------------------------------------
            # Transfer files into LOCAL TMP folder with renaming
            # --------------------------------------------------
            transferred_count = 0
            transferred_files = []
            transferred_tfiles = []
            transferred_filenames = []
            transferred_original_filenames = []  # Store original names for later reference
            aborted = False

            for remote_path, local_name in target_files:
                if self.should_stop:                            
                    print("Measurement stopped by cleanup")
                    aborted = True
                    break

                # Rename the file with current timestamp for all files
                renamed_local_name = self.rename_file_with_current_timestamp(local_name, current_timestamp)
                local_tmp_path = os.path.join(local_tmp_folder, renamed_local_name)
                
                try:
                    print(f"Transferring {local_name} -> {renamed_local_name}")
                    self.terminal_message.emit(self.format_message(f"Transferring {local_name} -> {renamed_local_name}"))
                    self.scp.get(remote_path, local_tmp_path)
                    transferred_files.append(local_tmp_path)
                    transferred_tfiles.append(local_name)
                    transferred_filenames.append(renamed_local_name)
                    transferred_original_filenames.append(local_name)
                    transferred_count += 1
                    time.sleep(0.5)
                except Exception as e:
                    print(f"Failed to transfer {local_name}: {str(e)}")
                    self.terminal_message.emit(
                        self.format_message(f"Failed to transfer {local_name}: {str(e)}")
                    )

            # --------------------------------------------------
            # Validate count = 7 then MOVE or DELETE TMP
            # --------------------------------------------------
            REQUIRED_FILE_COUNT = 7

            if not aborted and transferred_count == REQUIRED_FILE_COUNT:
                for f in transferred_files:
                    shutil.move(f, os.path.join(calib_folder, os.path.basename(f)))
                
                # ======================================================
                # UPDATE RAWTEXT HEADERS FOR SM AND CM FILES
                # Only after file transfer is completed successfully
                # ======================================================
                self.terminal_message.emit(
                    self.format_message("Updating rawtext headers for SM and CM files...")
                )
                
                # Get all files in calib_folder after moving
                moved_files = os.listdir(calib_folder)
                
                # Update headers for all SM files (using renamed filenames)
                for idx, sm_file in enumerate(sm_files):
                    # Find the renamed file in calib_folder
                    renamed_sm_file = transferred_filenames[transferred_original_filenames.index(sm_file)] if sm_file in transferred_original_filenames else None
                    if renamed_sm_file:
                        for moved_file in moved_files:
                            if moved_file == renamed_sm_file:
                                sm_file_path = os.path.join(calib_folder, moved_file)
                                if os.path.exists(sm_file_path):
                                    self.update_rawtext_header(sm_file_path, self.shared_state)
                                    break
                
                # Update headers for all CM files (using renamed filenames)
                for idx, cm_file in enumerate(cm_files):
                    # Find the renamed file in calib_folder
                    renamed_cm_file = transferred_filenames[transferred_original_filenames.index(cm_file)] if cm_file in transferred_original_filenames else None
                    if renamed_cm_file:
                        for moved_file in moved_files:
                            if moved_file == renamed_cm_file:
                                cm_file_path = os.path.join(calib_folder, moved_file)
                                if os.path.exists(cm_file_path):
                                    self.update_rawtext_header(cm_file_path, self.shared_state)
                                    break
                
                self.terminal_message.emit(
                    self.format_message("Rawtext header update completed for SM/CM files")
                )
                
                # Create upload folder                      
                upload_folder = os.path.join(BASE_DIR, "upload")
                os.makedirs(upload_folder, exist_ok=True)

                # Create tar file name
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                timestamped_filename = f"Sensor_Calib_{timestamp}"
                tar_filename = timestamped_filename + ".tar"

                tar_path = os.path.join(upload_folder, tar_filename)

                # Step 1: Create tar inside upload_folder
                with tarfile.open(tar_path, "w") as tar:
                    for file_name in transferred_tfiles:
                        # Find the renamed version of this file
                        renamed_file = None
                        for idx, original_name in enumerate(transferred_original_filenames):
                            if original_name == file_name:
                                renamed_file = transferred_filenames[idx]
                                break
                        
                        if renamed_file:
                            file_path = os.path.join(calib_folder, renamed_file)

                            self.terminal_message.emit(
                                self.format_message(f"Adding file to tar {file_path} {tar_path} {renamed_file} {calib_folder}")
                            )

                            if os.path.exists(file_path):
                                tar.add(file_path, arcname=file_name)  # Use original name as arcname
                            else:
                                print(f"Warning: {renamed_file} not found in calib_folder")
                        else:
                            print(f"Warning: Could not find renamed version of {file_name}")

                print("Tar file created successfully!", upload_folder, tar_filename, tar_path)
                self.terminal_message.emit(
                    self.format_message(f"upload_folder {upload_folder} filename {tar_filename}, target path {tar_path}")
                )

                shutil.rmtree(local_tmp_folder)

                print("All 7 files transferred successfully. TMP folder removed.")
                self.terminal_message.emit(
                    self.format_message("All 7 files transferred successfully. TMP folder removed.")
                )

                #Sending command to Upload Process
                cmd_input = struct.pack("I", CMD_ID_UPLOAD)
                self.mqId_upload.send(cmd_input, True, type=1)
                print("Firstview Zaid mqId_upload: sending ", self.mqId_upload)

            else:
                shutil.rmtree(local_tmp_folder)
                print(f"Incomplete transfer ({transferred_count}/7). TMP folder deleted. CalibrationData untouched.")
                self.terminal_message.emit(
                    self.format_message(
                        f"Incomplete transfer ({transferred_count}/7). TMP folder deleted. CalibrationData untouched."
                    )
                )
                self.measurement_failed.emit("Incomplete file transfer")
                print("Incomplete file transfer")
                return

            print("Successfully Received All the files")

            # ======================================================
            # CSV LOGGING — ONLY CALIBRATION SWEEP
            # ======================================================
            csv_filename = f"Experiment_list_calibration_{self.date_str}.csv"
            csv_file_path = os.path.join(calib_folder, csv_filename)

            if not os.path.isfile(csv_file_path):
                with open(csv_file_path, 'w', newline='') as f:
                    csv.writer(f).writerow([
                        "File Name",
                        "File Type",
                        "Date",
                        "Time",
                        "Associated Sweep Calibration",
                        "SN1 Number",
                        "SN2 Number",
                        "Sample 1 ID",
                        "Sample 2 ID",
                        "Raspberry Pi Serial Number",
                        "Board ID",
                        "Software version"
                    ])

            sm_file = None
            for f in transferred_files:
                name = os.path.basename(f)
                if name.startswith("SM_"):
                    sm_file = name
                    break

            """
            NewReq
            """
            # Get all required values
            sn1_number = self.shared_state.get_var_Sensor_SN1()
            sn2_number = self.shared_state.get_var_Sensor_SN2()
            sample1_id = self.shared_state.get_var_Sample_ID1()
            sample2_id = self.shared_state.get_var_Sample_ID2()
            rp_id = self.shared_state.get_rpi_serial()
            dev_id = self.shared_state.read_soc_uid()

            if sm_file:
                sm_parts = sm_file.replace(".txt", "").split('_')
                # Extract date and time from renamed filename (last two parts)
                if len(sm_parts) >= 2:
                    sm_date = sm_parts[-2]
                    sm_time = sm_parts[-1]
                else:
                    current_timestamp = get_current_timestamp()
                    sm_date = current_timestamp.split('_')[0]
                    sm_time = current_timestamp.split('_')[1] if '_' in current_timestamp else current_timestamp
            else:
                sm_file = f"Advanced Settings Vsd Value {self.shared_state.var_vsd_measure}"
                sm_date = "-"
                sm_time = "-"

            APP_VERSION = self.shared_state.get_MVP_Device_Version().rsplit("_", 1)[-1]
            with open(csv_file_path, 'a', newline='') as f:
                csv.writer(f).writerow([
                    sm_file,
                    "Calibration sweep",
                    sm_date,
                    sm_time,
                    "-",
                    sn1_number,
                    sn2_number,
                    sample1_id,
                    sample2_id,
                    rp_id,
                    dev_id,
                    APP_VERSION,
                ])

            # Create CSV TAR file
            upload_folder = os.path.join(BASE_DIR, "upload")
            os.makedirs(upload_folder, exist_ok=True)

            timestamp = get_current_timestamp()

            csv_tar_filename = f"Experiment_list_calibration_{timestamp}.tar"
            csv_tar_path = os.path.join(upload_folder, csv_tar_filename)

            with tarfile.open(csv_tar_path, "w") as tar:
                tar.add(csv_file_path, arcname=os.path.basename(csv_file_path))

            print(f"CSV TAR created: {csv_tar_path}")

            # -----------------
            # ADD INPUT VALUES
            # -----------------
            if vg_vsd_2set_files:
                input_block = (
                    "Input values\n"
                    f"Initial Vsd : {self.initial_vsd}\n"
                    f"Target current: {self.target_current}\n"
                    f"volt_start: {self.volt_start}\n"
                    f"volt_stop: {self.volt_stop}\n\n"
                )

                # Find the renamed Vg_Vsd file
                latest_vg_vsd_renamed = None
                for idx, original_name in enumerate(transferred_original_filenames):
                    if original_name == latest_vg_vsd:
                        latest_vg_vsd_renamed = transferred_filenames[idx]
                        break
                
                if latest_vg_vsd_renamed:
                    local_timestamped_file = os.path.join(calib_folder, latest_vg_vsd_renamed)
                    
                    if os.path.exists(local_timestamped_file):
                        with open(local_timestamped_file, "r") as rf:
                            original_content = rf.read()
                        with open(local_timestamped_file, "w") as wf:
                            wf.write(input_block + original_content)

                self.measurement_completed.emit(transferred_files, self.device_id)

            else:
                self.measurement_failed.emit("Vg_Vsd_2set file handling failed")
            print("Sensor Calibrate Successfully completed")

        except Exception as e:
            self.measurement_failed.emit(self.format_message(f"Measurement failed: {str(e)}"))
            
            if integrate.get_enable_bricklet():
                for serial_port in integrate.serial_ports:
                    print(f"Serial Port = {serial_port}")
                    if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                        print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                        self.shared_state.set_measurement_failed(True)

                integrate.sv1_relay = get_sv1_relay()
                if not Exhaust_Solenoid_Valve_off(integrate.sv1_relay):
                    print("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.terminal_message.emit("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0 <Bricklet Failure>")
                    self.shared_state.set_measurement_failed(False)
                    return False            
            
        finally:
            # ....TMP FOLDER REMOVE...               
            if local_tmp_folder and os.path.exists(local_tmp_folder):
                try:
                    shutil.rmtree(local_tmp_folder)
                    print("TMP folder deleted script_command running time network down")
                except Exception as e:
                    print("TMP folder deletes failed", e)

            if self.scp:
                self.scp.close()
            if self.ssh:
                self.ssh.close()

            self.terminal_message.emit(self.format_message("SSH connection closed"))
            self.finished.emit()

    def stop(self):
        self.should_stop = True

        try:
            if self.scp:
                self.scp.close()
            if self.ssh:
                self.ssh.close()
        except:
            pass

class MeasurementThread(QThread):
    terminal_message = pyqtSignal(str)
    update_status = pyqtSignal(str, str)
    update_plots = pyqtSignal(str, float, float, bool, bool)
    measurement_completed = pyqtSignal(list, str)
    measurement_failed = pyqtSignal(str)

    def __init__(self, shared_state, device_ip, device_id, initial_vsd, target_current,volt_start, volt_stop,date_str):
        super().__init__()
        self.shared_state = shared_state
        self.device_ip = device_ip
        self.device_id = device_id
        self.initial_vsd = initial_vsd
        self.target_current = target_current
        self.volt_stop = volt_stop
        self.date_str = date_str
        self.worker = Worker(shared_state, device_ip, device_id, initial_vsd, target_current,volt_start, volt_stop, date_str)
        self.worker.moveToThread(self)  # Safe: done in main thread during init

        self.worker.terminal_message.connect(self.terminal_message)
        self.worker.update_status.connect(self.update_status)
        self.worker.update_plots.connect(self.update_plots)
        self.worker.measurement_completed.connect(self.measurement_completed)
        self.worker.measurement_failed.connect(self.measurement_failed)
        self.worker.finished.connect(self.quit)

        self.started.connect(self.worker.run)

    def stop(self):
        if hasattr(self.worker, 'stop'):
            self.worker.stop()
        print("befour measurementThread-sensor_calibration cancle")
        self.quit()
        self.wait()
        print("after measurementThred-sensor_calibration cancle")

class SensorCalibrationScreen(TitleBar):
    sample_changed = pyqtSignal(str)
    terminal_message = pyqtSignal(str)
    button_states_changed = pyqtSignal()
    update_plots = pyqtSignal(str, float, float, bool, bool)
    update_status = pyqtSignal(str, str)
    toggle_sidebar_signal = pyqtSignal(bool)
    cleanup_signal = pyqtSignal()
    def __init__(self, main_window, username, shared_state):
        super().__init__(main_window, username, "SENSOR CALIBRATION")
        self.shared_state = shared_state
        self.main_window = main_window
        self.current_sample = 0
        self.max_samples = 0
        self.sample_info = [] # List of (filename, chip_sel) # chip_sel=1 for sensor1, 2 for sensor2
        self._app_path = None
        self.date_str = datetime.now().strftime('%d_%m_%Y')
        self.total_start_time = None
        self.initUI()
        self.setup_signals()
        self.update_available_samples()
        self.threads = []
    def enable_ui(self):
        self.logout_button.setEnabled(True)
        self.toggle_sidebar_signal.emit(True)
        self.action_buttons_widget.setEnabled(True)
        self.bottom_bar.setEnabled(True)
        self.left_arrow_button.setEnabled(True)
        self.right_arrow_button.setEnabled(True)

        
    def disable_ui(self):
        self.logout_button.setEnabled(False)
        self.toggle_sidebar_signal.emit(False)
        self.action_buttons_widget.setEnabled(False)
        self.bottom_bar.setEnabled(False)
        self.left_arrow_button.setEnabled(False)
        self.right_arrow_button.setEnabled(False)        

        
    def setup_signals(self):
        self.sample_changed.connect(self.change_sample)
        self.terminal_message.connect(self.append_to_terminal)
        self.button_states_changed.connect(self.update_button_states)
        self.update_plots.connect(self.update_plots_slot)
        self.update_status.connect(self.update_status_label)
        self.toggle_sidebar_signal.connect(self.main_window.toggle_sidebar)
        self.cleanup_signal.connect(self.cleanup)
    def update_plots_slot(self, filename, v_min, v_max, do_double_sweep, verbose):
        self.plot_sweep_results(filename, v_min, v_max, do_double_sweep, verbose, chip_sel=None)
    def get_app_path(self):
        if self._app_path is None:
            if getattr(sys, 'frozen', False):
                app_dir = os.path.dirname(sys.executable)
                self._app_path = app_dir[:app_dir.rfind("dist")].rstrip(os.sep) if "dist" in app_dir else app_dir
            else:
                self._app_path = os.path.dirname(os.path.abspath(__file__))
        return self._app_path
    def check_date_and_update(self):
        base_path = os.path.join(self.get_app_path(), 'data')
        today_folder_name = get_current_date_folder()
        expected_path = os.path.join(base_path, today_folder_name)
        if expected_path != getattr(self, 'today_date_folder_path', None):
            print("New day detected. Updating folder...")
            self.today_date_folder_path = expected_path
            os.makedirs(self.today_date_folder_path, exist_ok=True)
    def extract_timestamp(self, filename):
        try:
            parts = filename.split('_')
            if len(parts) >= 3:
                date_part = parts[-2]
                time_part = parts[-1].split('.')[0]
                timestamp_str = f"{date_part}_{time_part}"
                return datetime.strptime(timestamp_str, "%Y%m%d_%H%M%S")
        except:
            pass
        return datetime.min

    def update_available_samples(self):
    
        # Default calibration folder
        base_path = os.path.join(
            self.get_app_path(),
            'data',
            self.date_str
        )

        calib_folder = os.path.join(
            base_path,
            'calibrationData'
        )

        # Check active SSD path
        if hasattr(self.shared_state, 'active_data_path') and self.shared_state.active_data_path:

            if os.path.isfile(self.shared_state.active_data_path):
                active_base = os.path.dirname(
                    os.path.dirname(self.shared_state.active_data_path)
                )
            else:
                active_base = self.shared_state.active_data_path

            active_calib = os.path.join(
                active_base,
                'calibrationData'
            )

            if os.path.exists(active_calib):
                calib_folder = active_calib
                print(f"Using active calibration folder: {calib_folder}")

        os.makedirs(calib_folder, exist_ok=True)

        self.today_date_folder_path = calib_folder
        self.sample_info.clear()

        if os.path.exists(self.today_date_folder_path):

            # Look for SM_ and CM_ files
            files = [
                f for f in os.listdir(self.today_date_folder_path)
                if (
                    (f.startswith('CM_') or f.startswith('SM_'))
                    and
                    ('rawtext' in f or 'rawtext1' in f)
                )
            ]

            files.sort(
                key=self.extract_timestamp,
                reverse=True
            )

            print("Found SM_/CM_ rawtext files:", files)

            for filename in files:
                self.sample_info.extend(
                    [(filename, i) for i in (1, 2)]
                )

        self.max_samples = len(self.sample_info)

        self.current_sample = 0 if self.max_samples > 0 else 0

        self.update_sample_display()

        self.button_states_changed.emit()

        # Auto plot latest sample
        if self.sample_info:

            filename, chip_sel = self.get_current_sample_info()

            if filename and (
                filename.startswith('SM_')
                or
                filename.startswith('CM_')
            ):

                try:
                    parts = filename.split('_')

                    v_min = float(parts[1])
                    v_max = float(parts[2])

                except (IndexError, ValueError):

                    v_min = -2.0
                    v_max = 0.0

                self.plot_sweep_results(
                    filename,
                    v_min,
                    v_max,
                    True,
                    True,
                    chip_sel
                )


    def get_current_sample_info(self):
        if self.sample_info and 0 <= self.current_sample < self.max_samples:
            return self.sample_info[self.current_sample]
        return None, None
    def append_to_terminal(self, message):
        if message:
            try:
                self.terminal.append(message)
                scrollbar = self.terminal.verticalScrollBar()
                scrollbar.setValue(scrollbar.maximum())
                QApplication.processEvents()
            except RuntimeError as e:
                print(f"Error in append_to_terminal: {str(e)}")

                if integrate.get_enable_bricklet():
                    for serial_port in integrate.serial_ports:
                        print(f"Serial Port = {serial_port}")
                        if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                            print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                            self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                            self.shared_state.set_measurement_failed(True)
                            # Off the Exhaust Valve

                    integrate.sv1_relay = get_sv1_relay()
                    if not Exhaust_Solenoid_Valve_off(integrate.sv1_relay):
                        print("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                        self.terminal_message.emit("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                        self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0 <Bricklet Failure>")
                        self.shared_state.set_measurement_failed(False)
                        return False                
                
    def update_status_label(self, message, color):
        if color.lower() == "green":
            color = "white"
        self.status_label.setText(message)
        self.status_label.setStyleSheet(f"color: {color}; font-size: 14px; padding: 5px;")
        QApplication.processEvents()
    def update_sample_display(self):
        if self.max_samples == 0:
            self.sample_label.setText("NO SAMPLES")
            self.title_label_item.setText("No valid samples", color='white', size='15pt bold')
        else:
            filename, chip_sel = self.get_current_sample_info()
            base_name = os.path.basename(filename)
            sensor_str = "-sensor1" if chip_sel == 1 else "-sensor2"
            display_name = f"{base_name}{sensor_str}"
            self.sample_label.setText(f"SAMPLE {self.current_sample + 1}/{self.max_samples}")
            self.title_label_item.setText(display_name, color='white', size='15pt bold')
    def update_button_states(self):
        left_button = self.bottom_bar.layout().itemAt(1).widget()
        right_button = self.bottom_bar.layout().itemAt(3).widget()
        left_button.setEnabled(self.current_sample > 0)
        right_button.setEnabled(self.current_sample < self.max_samples - 1)
        QApplication.processEvents()
    def initUI(self):
        main_layout = self.layout()
         
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: white; font-size: 14px; padding: 5px;")
        self.status_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.status_label, alignment=Qt.AlignCenter)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("background-color: #242746; border: none;")
        scroll_area.setMinimumSize(900, 900)
        container_widget = QWidget()
        container_layout = QVBoxLayout()
        container_layout.setAlignment(Qt.AlignTop)
        container_widget.setLayout(container_layout)
        self.graph_widget = pg.GraphicsLayoutWidget()
        self.graph_widget.setBackground("#242746")
        self.graph_widget.setMinimumSize(800, 800)
        container_layout.addWidget(self.graph_widget, stretch=1)
        self.plot_items = []
        self.initialize_plots()
        self.init_bottom_bar()
        container_layout.addWidget(self.bottom_bar)
        self.terminal = QTextEdit()
        self.terminal.setReadOnly(True)
        self.terminal.setStyleSheet("background-color: black; color: white; font-family: monospace; font-size: 12px;")
        self.terminal.setMinimumHeight(350)
        container_layout.addWidget(self.terminal)
        self.init_action_buttons()
        container_layout.addWidget(self.action_buttons_widget)
        scroll_area.setWidget(container_widget)
        main_layout.addWidget(scroll_area, stretch=1)
    def initialize_plots(self):
        self.graph_widget.clear()
        self.plot_items = []
        self.title_label_item = pg.LabelItem(justify='center')
        self.title_label_item.setText("", color='white', size='15pt bold')
        self.graph_widget.addItem(self.title_label_item, row=0, colspan=4)
        for i in range(4):
            row = []
            for j in range(4):
                p = self.graph_widget.addPlot(row=i+1, col=j)
                p.showGrid(x=True, y=True, alpha=0.1)
                view_box = p.getViewBox()
                view_box.setMouseEnabled(x=False, y=False)
                view_box.setBackgroundColor('#ffffff')
                p.getAxis('left').setPen(pg.mkPen('k'))
                p.getAxis('bottom').setPen(pg.mkPen('k'))
                p.setLabel('left', 'I_SD [nA]', color='white', **{'font-size': '12pt', 'font-weight': 'bold'})
                p.setLabel('bottom', 'V_g [V]', color='white', **{'font-size': '12pt', 'font-weight': 'bold'})
                p.setMinimumSize(150, 150)
                row.append(p)
            self.plot_items.append(row)
    def init_bottom_bar(self):
        self.bottom_bar = QWidget()
        self.bottom_bar.setStyleSheet("""
            QWidget { background-color: #242746; padding: 10px; border-top: 1px solid #444; }
            QPushButton {
                color: black; background-color: #242746;
                border: 1px solid #555; border-radius: 4px;
                padding: 5px 15px; min-width: 80px;
            }
            QPushButton:hover { background-color: #e0e0e0; }
            QPushButton:pressed { background-color: #c0c0c0; }
            QPushButton:disabled { color: #888; background-color: #f0f0f0; }
        """)
        layout = QHBoxLayout()
        layout.setContentsMargins(20, 5, 20, 5)
        layout.setSpacing(20)
        self.left_arrow_button = QPushButton("◄")
        self.left_arrow_button.setFixedSize(40, 40)
        self.right_arrow_button = QPushButton("►")
        self.right_arrow_button.setFixedSize(40, 40)
        self.sample_label = QPushButton("NO SAMPLES")
        self.sample_label.setEnabled(False)
        self.sample_label.setFixedSize(200, 40)
        self.left_arrow_button.clicked.connect(lambda: self.sample_changed.emit("prev"))
        self.right_arrow_button.clicked.connect(lambda: self.sample_changed.emit("next"))
        layout.addStretch()
        layout.addWidget(self.left_arrow_button)
        layout.addWidget(self.sample_label)
        layout.addWidget(self.right_arrow_button)
        layout.addStretch()
        self.bottom_bar.setLayout(layout)
        
    def init_action_buttons(self):
        self.action_buttons_widget = QWidget()
        self.action_buttons_widget.setStyleSheet("""
            QWidget { background-color: #242746; padding: 10px; }
            QPushButton {
                color: black; background-color: #ffffff;
                border: 1px solid #555; border-radius: 4px;
                padding: 5px 15px; min-width: 80px;
            }
            QPushButton:hover { background-color: #e0e0e0; }
            QPushButton:pressed { background-color: #c0c0c0; }
        """)
        layout = QHBoxLayout()
        layout.setContentsMargins(20, 5, 20, 5)
        layout.setSpacing(20)
        line_edit_style = """
            QLineEdit {
                background-color: #333;
                border: 1px solid #555;
                padding: 8px;
                border-radius: 4px;
                color: white;
                font-size: 14px;
            }
        """
        label_style = """
            QLabel {
                color: white;
                font-size: 14px;
            }
        """
        label_vsd = QLabel("Initial VSD:")
        label_vsd.setStyleSheet(label_style)
        layout.addWidget(label_vsd)
 
        self.initial_vsd_edit = QLineEdit("0.02")
        self.initial_vsd_edit.setMaximumWidth(100)
        self.initial_vsd_edit.setStyleSheet(line_edit_style)
        layout.addWidget(self.initial_vsd_edit)
        label_target_current = QLabel("Target Current:")
        label_target_current.setStyleSheet(label_style)
        layout.addWidget(label_target_current)
        self.target_current_edit = QLineEdit("350")
        self.target_current_edit.setMaximumWidth(100)
        self.target_current_edit.setStyleSheet(line_edit_style)
        layout.addWidget(self.target_current_edit)
        label_volt_start = QLabel("Volt Start:")
        label_volt_start.setStyleSheet(label_style)
        layout.addWidget(label_volt_start)
        self.volt_start_edit = QLineEdit("0.5")
        self.volt_start_edit.setMaximumWidth(100)
        self.volt_start_edit.setStyleSheet(line_edit_style) 
        layout.addWidget(self.volt_start_edit)    
        label_volt_stop = QLabel("Volt Stop:")
        label_volt_stop.setStyleSheet(label_style)
        layout.addWidget(label_volt_stop)
        self.volt_stop_edit = QLineEdit("-2")
        self.volt_stop_edit.setMaximumWidth(100)
        self.volt_stop_edit.setStyleSheet(line_edit_style)
        layout.addWidget(self.volt_stop_edit)
        run_measurement_button = QPushButton("Run Test")
        run_measurement_button.clicked.connect(self.run_measurement1)
        layout.addStretch()
        layout.addWidget(run_measurement_button)
        layout.addStretch()
        self.action_buttons_widget.setLayout(layout)
    def is_plot_valid(self, plot):
        return plot is not None and hasattr(plot, 'plot')
    def plot_calibration_sweep(self, filepath, chip_sel=1):
        try:
            out_swp, scan_rate = self.get_raw_data(filepath, verbose=True)
            if out_swp is None or out_swp.size == 0:
                self.terminal_message.emit(f"Empty or invalid data in {os.path.basename(filepath)} (size: {os.path.getsize(filepath)/1024:.1f} KB)")
                return
            filename = os.path.basename(filepath)
            volt_start, volt_stop = 0.5, -3.0
            if filename.startswith('SM_'):
                parts = filename.split('_')
                if len(parts) >= 3:
                    try:
                        volt_stop = float(parts[1])
                        volt_start = float(parts[2])
                    except:
                        pass
            self.plot_Vg_sweep_by_array(out_swp, volt_start, volt_stop, chip_sel0=chip_sel,
                                       filename=filename, display_sensor_num=chip_sel)
        except Exception as e:
            self.terminal_message.emit(f"Plot error: {str(e)}")
            
    def plot_Vg_sweep_by_array(self, out1, volt_start, volt_stop, chip_sel0=1,scan_rate = 1200, filename=None, display_sensor_num=None):
        #subarray_list = [0, 2, 4, 6, 8, 10, 12, 14, 1, 3, 9, 11, 15, 5, 7, 13]
        subarray_list = [0, 8, 1, 9, 2, 10, 3, 11, 4, 12, 5, 13, 6, 14, 7, 15]
        array_display_order = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
        #array_display_order = [1, 5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15, 4, 8, 12, 16]
        is_time_plot = filename is not None and filename.startswith("CM_")
        if out1 is None or out1.size == 0:
            return
        sensor_offset = 256 * ((chip_sel0 - 1) % 2)
        for row in self.plot_items:
            for plot in row:
                plot.clear()
        volt_start = float(volt_start)
        volt_stop = float(volt_stop)
        try:
            rows = out1.shape[1]
            if is_time_plot:
                # CM plot → Time axis in seconds starting from 0
                x0 = np.arange(out1.shape[1], dtype=float) / scan_rate
            else:
                # Vg sweep → Voltage axis
                x0 = np.linspace(volt_start, volt_stop, rows)
            colors = [QColor.fromHsv(int(360 * i / 16), 255, 255) for i in range(16)]
            for plot_index, array_num in enumerate(array_display_order):
                row = plot_index // 4
                col = plot_index % 4
                k_use0 = subarray_list[plot_index]
                tmp_list0 = np.arange(16 * k_use0 + sensor_offset, 16 * (k_use0 + 1) + sensor_offset, dtype=int)
                color_count = 0
                for k1 in tmp_list0:
                    if k1 >= out1.shape[0]:
                        continue
                    tmp0 = out1[k1].copy() * 1e9
                    tmp0[tmp0 > 800] = np.nan
                    if np.isnan(tmp0).all():
                        continue
                    if self.is_plot_valid(self.plot_items[row][col]):
                        self.plot_items[row][col].plot(x0, tmp0, pen=pg.mkPen(colors[color_count], width=1))
                    color_count += 1
                if self.is_plot_valid(self.plot_items[row][col]):
                    self.plot_items[row][col].setTitle(f'Array {array_num}', color='white', size='12pt bold')
                    self.plot_items[row][col].setYRange(0, 650) # nA range
                    self.plot_items[row][col].setLabel('left', 'I_SD [nA]', color='white')
                    if is_time_plot:
                        self.plot_items[row][col].setXRange(x0[0], x0[-1]) # Time range
                        self.plot_items[row][col].setLabel('bottom', 'Time [s]', color='white')
                    else:
                        self.plot_items[row][col].setXRange(volt_stop, volt_start) # Voltage range
                        self.plot_items[row][col].setLabel('bottom', 'V_g [V]', color='white')
            if filename and display_sensor_num is not None:
                base_name = os.path.basename(filename)
                sensor_str = "-sensor1" if display_sensor_num == 1 else "-sensor2"
                self.title_label_item.setText(f"{base_name}{sensor_str}", color='white', size='15pt bold')
        except Exception as e:
            self.terminal_message.emit(f"Plotting error: {str(e)}")
            if integrate.get_enable_bricklet():
                for serial_port in integrate.serial_ports:
                    print(f"Serial Port = {serial_port}")
                    if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                        print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                        self.shared_state.set_measurement_failed(True)
                        # Off the Exhaust Valve

                integrate.sv1_relay = get_sv1_relay()
                if not Exhaust_Solenoid_Valve_off(integrate.sv1_relay):
                    print("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.terminal_message.emit("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0 <Bricklet Failure>")
                    self.shared_state.set_measurement_failed(False)
                    return False             

    def plot_sweep_results(self, sweep_output_file, v_min, v_max, do_double_sweep, verbose, chip_sel=1):
        # Determine the correct path for the calibration file
        base_path = os.path.join(self.get_app_path(), 'data')
        
            # First check if we have an active data path
        if hasattr(self.shared_state, 'active_data_path') and self.shared_state.active_data_path:

            if os.path.isfile(self.shared_state.active_data_path):
                active_base = os.path.dirname(os.path.dirname(self.shared_state.active_data_path))
            else:
                active_base = self.shared_state.active_data_path

            calib_folder = os.path.join(active_base, 'calibrationData')

        else:
            calib_folder = os.path.join(base_path, self.date_str, 'calibrationData')
        
        # Also check the default location
        if not os.path.exists(calib_folder):
            calib_folder = os.path.join(self.get_app_path(), 'data', self.date_str, 'calibrationData')
        
        # If the file path is absolute, use it directly
        if isinstance(sweep_output_file, str):
            if os.path.isabs(sweep_output_file):
                full_path = sweep_output_file
            else:
                full_path = os.path.join(calib_folder, sweep_output_file)
                # If not found, try to search for it
                if not os.path.exists(full_path):
                    # Search in data directory
                    data_root = os.path.join(self.get_app_path(), 'data')
                    for root, dirs, files in os.walk(data_root):
                        if sweep_output_file in files:
                            full_path = os.path.join(root, sweep_output_file)
                            break
            self.plot_calibration_sweep(full_path, chip_sel)


    def get_raw_data(self, fname0, filter_bad_ch=False, fullpath=False, verbose=False):
        if not fullpath and not os.path.isabs(fname0):
            current_date = get_current_date_folder()
            calib_folder = os.path.join(self.get_app_path(), 'data', self.date_str, 'calibrationData')
            fname_candidate = os.path.join(calib_folder, fname0)
            if os.path.exists(fname_candidate):
                fname0 = fname_candidate
        if not os.path.exists(fname0):
            if verbose:
                self.terminal_message.emit(f"File not found: {fname0}")
            return None, 0
        file_size_kb = os.path.getsize(fname0) / 1024
        # if verbose:
        #     self.terminal_message.emit(f"Loading {os.path.basename(fname0)} ({file_size_kb:.1f} KB)")
        try:
            out0 = np.fromfile(fname0, dtype="single")
            if out0.size == 0:
                if verbose:
                    self.terminal_message.emit("File is empty")
                return None, 0
            with open(fname0, 'rb') as fid1:
                head_int1 = np.fromfile(fid1, dtype=np.uint32, count=10)
            scan_rate = head_int1[8] if len(head_int1) > 8 else 1200
            if scan_rate <= 0:
                scan_rate = 1200
            columns = 512
            rows = out0.size // columns
            if rows < 2:
                if verbose:
                    self.terminal_message.emit(f"Insufficient data rows ({rows})")
                return None, scan_rate
            out1 = out0.reshape((rows, columns))[1:].T
            channel_list = self.create_subarray_list()
            out1 = out1[channel_list]
            out1 = np.minimum(out1, 650e-9)
            # if verbose:
            #     self.terminal_message.emit(f"Successfully loaded {out1.shape} data")
            return out1, scan_rate
        except Exception as e:
            if verbose:
                self.terminal_message.emit(f"Data load error: {str(e)}")
                
            if integrate.get_enable_bricklet():
                for serial_port in integrate.serial_ports:
                    print(f"Serial Port = {serial_port}")
                    if not set_mfc_zero(integrate.mfc_sfc6, serial_port):
                        print(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.terminal_message.emit(f"<BT> Failed to set MFC <{serial_port}> to 0%")
                        self.shared_state.set_failed_status(f"<BT> Failed to set MFC <{serial_port}> to 0% <Bricklet Failure>")
                        self.shared_state.set_measurement_failed(True)
                        # Off the Exhaust Valve

                integrate.sv1_relay = get_sv1_relay()
                if not Exhaust_Solenoid_Valve_off(integrate.sv1_relay):
                    print("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.terminal_message.emit("<BL> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0")
                    self.shared_state.set_failed_status("<BT> Failed to set Exhaust Solenoid Valve to OFF/Closed 2f3R SW0 <Bricklet Failure>")
                    self.shared_state.set_measurement_failed(False)
                    return False                 
                
                
            return None, scan_rate
    def create_subarray_list(self):
        subarray_list = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] 
        #subarray_list = [0, 8, 1, 9, 2, 10, 3, 11, 4, 12, 5, 13, 6, 14, 7, 15]
        final_ls = [
            np.hstack([np.arange(16 * k + 256 * chip_sel, 16 * (k + 1) + 256 * chip_sel, dtype=int)
                       for k in subarray_list])
            for chip_sel in [1, 0]
        ]
        return np.hstack(final_ls)
    @pyqtSlot(str)
    def change_sample(self, direction):
        if direction == "prev" and self.current_sample > 0:
            self.current_sample -= 1
        elif direction == "next" and self.current_sample < self.max_samples - 1:
            self.current_sample += 1
        self.update_sample_display()
        self.button_states_changed.emit()
        filename, chip_sel = self.get_current_sample_info()
        if filename:
            calib_folder = os.path.join(self.get_app_path(), 'data', self.date_str, 'calibrationData')
            full_path = os.path.join(calib_folder, filename)
            
            # If not found in default location, try active path
            if not os.path.exists(full_path) and hasattr(self.shared_state, 'active_data_path'):
                if os.path.isfile(self.shared_state.active_data_path):
                    active_base = os.path.dirname(os.path.dirname(self.shared_state.active_data_path))
                else:
                    active_base = self.shared_state.active_data_path
                alt_path = os.path.join(active_base, 'calibrationData', filename)
                if os.path.exists(alt_path):
                    full_path = alt_path
            
            self.plot_calibration_sweep(full_path, chip_sel)

    def cleanup(self):
        """
        Stop all running measurement threads and disconnect signals
        """
        self.terminal.clear()
        self.enable_ui()
        print("cleanup start")
        for thread in self.threads:
            thread.stop()
    
        self.threads.clear()
        print("cleanup end")
                          
    def run_measurement1(self):        
        self.terminal.clear()
        self.check_date_and_update()    
        print("Pressed Run Test button")
        
       
        if not self.shared_state.get_var_Sensor_SN1():
            self.update_status_label("SN1 is Empty!", "red")
            self.append_to_terminal("Update the Sensor Serial Number1!")
            self.enable_ui()
            return 

        if not self.shared_state.get_var_Sensor_SN2():
            self.update_status_label("SN2 is Empty!", "red")
            self.append_to_terminal("Update the Sensor Serial Number2!")
            self.enable_ui()
            return 

        
        if not self.shared_state.get_device_connection_state():
            self.update_status_label("No device connected!", "red")
            self.append_to_terminal("No device connected!")
            self.enable_ui()
            return

        if self.shared_state.get_device_connection_state():
            # Do not allow if the previous measurement is going on
            rc = self.shared_state.get_continue_measurement()
            if rc:
                self.show_alert("Alert", "Previous Measurement is not completed")
                return

            # # Checking the device available space before the measurement
            # path = "C:\\" if os.name == "nt" else "/"
            # _, _, free = shutil.disk_usage(path)
            # free_gb = free / (1024 ** 3)

            # if free_gb < 1:
            #     self.show_alert("Alert", f"Low Disk Space. Not able to continue the measurement.\nAvailable space: {free_gb:.2f} GB")
            #     return

            # Check disk space on both primary and secondary disks
            from DiskSpaceManager import can_start_measurement

            can_proceed, message = can_start_measurement()
            if not can_proceed:
                QMessageBox.warning(None, "Alert", f"{message}")
                return

        print("Pressed Run Test button TP1")
        try:
            initial_vsd = float(self.initial_vsd_edit.text())
            target_current = float(self.target_current_edit.text())
            volt_start = float(self.volt_start_edit.text())                          
            volt_stop = float(self.volt_stop_edit.text())
            
            # Validations
            if not (0.005 <= initial_vsd <= 0.5):
                self.append_to_terminal("The initial vsd value should be minimum = 0.005 and maximum = 0.5 !")
                return

            if not (0 <= target_current <= 600):
                self.append_to_terminal("Warning: Target current must be between 0 and 600 nA.")
                return
            
            if not (0 <= volt_start <= 0.5):
                self.append_to_terminal("Warning: Volt start must be 0 or greater up to 0.5 V.")
                return

            if volt_start <= volt_stop:
                self.append_to_terminal("Warning: Volt start must be larger than Volt stop.")
                return            
                        
            if not (-3.5 <= volt_stop <= -1.5):
                self.append_to_terminal("Warning: Volt stop must be -1.5 V or less up to -3.5 V.")
                return
              
            delta_v = abs(volt_stop - volt_start)
            # Minimum voltage difference
            if delta_v < 0.2:
                self.append_to_terminal("Warning: Volt start and stop difference must be at least 0.2 V")
                return

            # Sweep must cross 0V 
            #if not (volt_start <= 0 <= volt_stop or volt_stop <= 0 <= volt_start):
            if not (volt_start >= 0 or volt_stop >= 0):
                self.append_to_terminal("Warning: Voltage sweep must cross 0V (range must include 0)")
                return

            # Ensure enough sweep points 
            # Remote uses ~50 mV steps internally
            estimated_points = delta_v / 0.05
            #if estimated_points < 5:
            if estimated_points <= 5:
                self.append_to_terminal("Warning: Voltage sweep range too small for stable measurement")
                return     
                        
            print("Pressed Run Test button - TP2")
                        
        except ValueError:
            self.update_status_label("Invalid input values!", "red")
            self.append_to_terminal("Warning: Invalid input values!")
            self.enable_ui()
            return
              

        self.update_status_label("Measurement is going on", "yellow")
        self.append_to_terminal("Starting measurement...")
        self.disable_ui()
        self.total_start_time = time.time()        
        for thread in self.threads:
            thread.stop()
        self.threads.clear()   
        time.sleep(1)     
        thread1 = MeasurementThread(
            self.shared_state,
            self.shared_state.device1_ip,
            "Device 1",
            initial_vsd,
            target_current,
            volt_start,
            volt_stop,
            self.date_str
        )
        thread1.terminal_message.connect(self.terminal_message)
        thread1.update_status.connect(self.update_status)
        thread1.update_plots.connect(self.update_plots)
        thread1.measurement_completed.connect(self.handle_measurement_completed)
        thread1.measurement_failed.connect(self.handle_measurement_failed)
        self.threads.append(thread1)
        thread1.start()
    @pyqtSlot(list, str)
    def handle_measurement_completed(self, transferred_files, device_id):
        self.terminal_message.emit(f"Measurement and file transfer completed for {device_id}")
        # Update available samples to show newly created files
        self.update_available_samples()
        self.update_status.emit("Measurement completed successfully", "green")
        total_time = time.time() - self.total_start_time
        self.terminal_message.emit(f"Total time taken: {total_time:.2f} seconds")
        self.enable_ui()
        for thread in self.threads:
            thread.stop()
        self.threads.clear()
    @pyqtSlot(str)
    def handle_measurement_failed(self, error_message):
        self.terminal_message.emit(error_message)
        self.update_status.emit("Measurement failed!", "red")
        self.enable_ui()
        for thread in self.threads:
            thread.stop()
        self.threads.clear()

    def show_alert(self, title, message):
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle(title)
        msg.setText(message)
        msg.setStandardButtons(QMessageBox.Ok)

        msg.setWindowModality(Qt.ApplicationModal)
        msg.setWindowFlags(msg.windowFlags() | Qt.WindowStaysOnTopHint)
        msg.setWindowFlags(msg.windowFlags() & ~Qt.WindowCloseButtonHint)

        msg.exec_()

