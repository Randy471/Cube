from TinkerForge.SFC5xxx import mfc_sfc5
import time

uid = "localhost/4223/2ga9"

ret = mfc_sfc5.connect(
    uid,
    baudrate=115200,
    additional_response_time=5.0,
    slave_address=0
)

print("connect =", ret)

time.sleep(3)

ptype = mfc_sfc5.product_type(uid)
print("Product type =", ptype)
