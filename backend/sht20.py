from smbus2 import SMBus
import time

SHT20_ADDRESS = 0x40
CMD_MEASURE_TEMP = 0xE3

def read_temperature():
    """Reads temperature from SHT20 sensor via I2C."""
    try:
        with SMBus(1) as bus:
            data = bus.read_i2c_block_data(SHT20_ADDRESS, CMD_MEASURE_TEMP, 3)
            temp_raw = (data[0] << 8) | data[1]
            temp = -46.85 + (175.72 * temp_raw / 65536)
            return round(temp, 1)
    except Exception as e:
        print(f"Error reading SHT20: {e}")
        return None

        print("Temperature:", read_temperature(), "*C")
        
if __name__ == "__main__":
    while True:
        print("Temperature:", read_temperature(), "*C")
        time.sleep(1)
