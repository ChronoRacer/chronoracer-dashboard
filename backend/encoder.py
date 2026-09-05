import gpiod
import time

# --- Configuration ---

# Set the GPIO line offsets for your encoder channels.
# In this example, we use GPIO 23 for channel A and GPIO 25 for channel B.
ENCODER_LINES = [23, 25]

# --- Setup the GPIO bulk lines for events ---

# Open the GPIO chip (usually "gpiochip0"; adjust if necessary)
chip = gpiod.Chip("gpiochip0")

# Get the two lines as a bulk object.
lines = chip.get_lines(ENCODER_LINES)

# Request both lines for input with event detection on both edges.
lines.request(consumer="encoder", type=gpiod.LINE_REQ_EV_BOTH_EDGES)

# --- Initialize Encoder State ---

# Get the initial state as a 2-bit value:
#   Bit 1: value of channel A (GPIO 23)
#   Bit 0: value of channel B (GPIO 25)
initial_values = lines.get_values()  # returns a list of values in the same order as ENCODER_LINES
last_encoded = (initial_values[0] << 1) | initial_values[1]
encoder_position = 0

def read_encoder_state():
    """Reads the current state of both encoder channels and returns a 2-bit number."""
    vals = lines.get_values()
    return (vals[0] << 1) | vals[1]

# --- Main Loop ---

print("Starting encoder monitoring. Press Ctrl+C to exit.")
try:
    while True:
        # Wait for an event on any of the lines (timeout in milliseconds).
        if lines.event_wait(1):
            # Iterate over each individual line.
            for line in lines:
                # Process all events queued on this line.
                # Since the 'event_pending' method isn't available,
                # we call event_wait(0) repeatedly to check for pending events.
                while line.event_wait(0):
                    # Read (and clear) the pending event.
                    _ = line.event_read()
                    
                    # Immediately read the combined state of both channels.
                    new_state = read_encoder_state()
                    
                    # Form a 4-bit value: previous state in the high bits and current state in the low bits.
                    transition = (last_encoded << 2) | new_state

                    # Quadrature decoding:
                    # These transitions indicate a clockwise step.
                    if transition in (0b0001, 0b0111, 0b1110, 0b1000):
                        encoder_position += 1
                    # These transitions indicate a counter-clockwise step.
                    elif transition in (0b0010, 0b1011, 0b1101, 0b0100):
                        encoder_position -= 1

                    # Update the last state for the next event.
                    last_encoded = new_state

                    # Print the updated encoder position.
                    print("Encoder Position:", encoder_position)
        
        # A very short sleep to reduce CPU usage.
        time.sleep(0.0001)

except KeyboardInterrupt:
    print("Exiting program.")

finally:
    # Clean up: release the lines.
    lines.release()
