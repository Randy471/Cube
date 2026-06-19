#!/usr/bin/env python3

import time
from TinkerForge.SFC5xxx import mfc_sfc5

MFC_UID = "localhost/4223/2gad"   # change only this

def main():
    print("Connecting:", MFC_UID)

    ret = mfc_sfc5.connect(
        MFC_UID,
        baudrate=115200,
        additional_response_time=5.0,
        slave_address=0
    )

    print("connect() return:", ret)

    time.sleep(2)

    for attempt in range(1, 6):
        try:
            print(f"Attempt {attempt}: reading product_type...")
            ptype = mfc_sfc5.product_type(MFC_UID)
            print("Product Type:", ptype)
            return
        except Exception as e:
            print(f"Attempt {attempt} failed:", e)
            time.sleep(1)

    print("FAILED: product_type timeout after retries")

if __name__ == "__main__":
    main()
