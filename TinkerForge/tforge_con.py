"""

This is the common connection function.

"""

import time
from tinkerforge.ip_connection import IPConnection
from TinkerForge.config import HOST, PORT
#from tinkerforge.bricklet_air_quality import BrickletAirQuality
from SharedState import SharedState
from TinkerForge.Bricklet_ID_Configuration import (MasterBrick1_UID,MasterBrick2_UID,MasterBrick3_UID,MasterBrick4_UID,AirQuality_UID,AirQuality1_UID,Pinch_Valve_Qrelay_UID,
MFC1_UID,MFC2_UID,MFC3_UID,MFC4_UID,SolenoidValve_Qrelay1_UID,ThermoCouple1_UID,ThermoCouple2_UID,Dual_Relay_UID,Vial_Base_UID,PUMP1_UID,PUMP2_UID)

ipcon = None
shared_state = SharedState()
MVPBrick_IDs = None
mvp_version = shared_state.get_MVP_Device_Version().rsplit("_", 1)[-1]
if mvp_version == "1.0":
    print("MVP Version: 1.0 - Using original Bricklet UIDs")
    MVPBrick_IDs = [False, MasterBrick1_UID,False, MFC1_UID,False, MFC4_UID,False, MFC2_UID,False, MFC3_UID,False, MasterBrick2_UID,False, MasterBrick3_UID,False, SolenoidValve_Qrelay1_UID,False, AirQuality_UID,False, Dual_Relay_UID,False, ThermoCouple2_UID,False, ThermoCouple1_UID]

elif mvp_version == "1.5":
    print("MVP Version: 1.5 - Using updated Bricklet UIDs")
    MVPBrick_IDs = [False, MasterBrick1_UID,False, MFC1_UID,False, MFC4_UID,False, MFC2_UID,False, MFC3_UID,False, MasterBrick2_UID,False, MasterBrick3_UID,False, SolenoidValve_Qrelay1_UID,False, AirQuality_UID,False, Dual_Relay_UID,False, ThermoCouple2_UID,False, ThermoCouple1_UID, False, Vial_Base_UID]

elif mvp_version == "2.0":
    print("MVP Version: 2.0 - Using MVP 2.0 Bricklet UIDs")
    MVPBrick_IDs = [False, MasterBrick1_UID,False, MasterBrick2_UID,False, MasterBrick3_UID,False, MasterBrick4_UID,False, AirQuality_UID,False, Dual_Relay_UID,False, SolenoidValve_Qrelay1_UID,False, ThermoCouple1_UID,False, ThermoCouple2_UID,False, MFC1_UID,False, MFC2_UID,False, Vial_Base_UID,False, PUMP1_UID,False, PUMP2_UID,False, AirQuality1_UID,False, Pinch_Valve_Qrelay_UID]

else:
    print(f"Unknown MVP Version: {mvp_version}. Please check the configuration.")
    MVPBrick_IDs = [False,"6e9d2q", False,"28BN", False,"28Bi", False,"28BA", False,"28Cb", False,"6k4qx5", False,"5XaqSC", False,"2bjH", False,"2ed3", False,"Unt", False,"2f8A", False,"29Hi"]


print("MVPBrick_IDs status:")
for i in range(0, len(MVPBrick_IDs), 2):
    status = MVPBrick_IDs[i]
    uid = MVPBrick_IDs[i + 1]
    print(f"  Connected: {status} | UID: {uid}")


# Connection & Enumeration Callbacks
def cb_connected(reason):
    global ipcon
    print(f"🔗 Connected (reason: {reason})")
    ipcon.enumerate()  # Trigger device discovery


def cb_disconnected(reason):
    print(f"❌ Disconnected (reason: {reason})")


def cb_enumerate(uid, connected_uid, position, hwv, fwv, device_id, enum_type):
    global ipcon, MVPBrick_IDs   

    if enum_type in (IPConnection.ENUMERATION_TYPE_CONNECTED,IPConnection.ENUMERATION_TYPE_AVAILABLE):
        print(f"Bricklet {uid} connected.")

        for i in range(0, len(MVPBrick_IDs), 2):
            if MVPBrick_IDs[i + 1] == uid:
                MVPBrick_IDs[i] = True
                break
 
        if uid == Dual_Relay_UID:
            print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
            from TinkerForge.dual_relay import dual_reinitialize_relay 
            dual_reinitialize_relay(uid, device_id, enum_type,ipcon)     
    
        if uid == SolenoidValve_Qrelay1_UID:
            print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
            from TinkerForge.SolenoidValve_Qrelay import sv1_reinitialize_relay 
            sv1_reinitialize_relay(uid, device_id, enum_type,ipcon)
            

  
        if uid == AirQuality_UID:
            print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
            from TinkerForge.AirQuality import aq_reinitialize 
            aq_reinitialize(uid, device_id, enum_type,ipcon)
    
        if uid == ThermoCouple2_UID:
            print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
            from TinkerForge.ThermoCouple_2 import tc2_reinitialize 
            tc2_reinitialize(uid, device_id, enum_type,ipcon)   
        
        if uid == ThermoCouple1_UID:
            print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
            from TinkerForge.ThermoCouple_1 import tc1_reinitialize 
            tc1_reinitialize(uid, device_id, enum_type,ipcon)   

        if mvp_version == "1.5":
            if uid == Vial_Base_UID:
                print(f"🔍 Enumerate: UID: {uid}, Device ID: {device_id}, Enum Type: {enum_type}")
                from TinkerForge.Vial_Base import vial_base_initialize_stepper 
                vial_base_initialize_stepper(ipcon)  

        
    elif enum_type == IPConnection.ENUMERATION_TYPE_DISCONNECTED:
        print(f"Bricklet {uid} disconnected.")    

        for i in range(0, len(MVPBrick_IDs), 2):
            if MVPBrick_IDs[i + 1] == uid:
                MVPBrick_IDs[i] = False
                break
            
def get_bricklet_connection_status():
    """Returns the connection status of all required Bricklets."""
    global MVPBrick_IDs
    Missing_Bricklet = False
    ID = 0

    for i in range(0, len(MVPBrick_IDs), 2):
       if not MVPBrick_IDs[i]: 
           ID = MVPBrick_IDs[i+1]
           Missing_Bricklet = True       
           break
    
    return Missing_Bricklet, ID
   
def create_connection():
    """Creates and returns a Tinkerforge IP connection."""
    global ipcon, MVPBrick_IDs
    Missing_Bricklet = False
    ID = 0


    for i in range(0, len(MVPBrick_IDs), 2):
       MVPBrick_IDs[i] = False     

    ipcon = IPConnection()
    ipcon.connect(HOST, PORT)

    # Register common callbacks
    ipcon.register_callback(IPConnection.CALLBACK_CONNECTED, cb_connected)
    ipcon.register_callback(IPConnection.CALLBACK_DISCONNECTED, cb_disconnected)
    ipcon.register_callback(IPConnection.CALLBACK_ENUMERATE, cb_enumerate)    
    
    time.sleep(2)
    for i in range(0, len(MVPBrick_IDs), 2):
        if not MVPBrick_IDs[i]:
            ID = MVPBrick_IDs[i+1] 
            Missing_Bricklet = True       
            break
    
    if Missing_Bricklet:
        print("❌ One or more required Bricklets are not connected. Please check the connections.")    
        ipcon.disconnect()
        ipcon = None
    else:
        print("✅ All required Bricklets are connected.")
        
    return ipcon, ID




