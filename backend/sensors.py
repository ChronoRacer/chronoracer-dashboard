import random

# Store sensor values globally (simulate actual readings over time)
sensor_data = {
    "oil_temp": random.uniform(85, 95),
    "water_temp": random.uniform(78, 88),
    "oil_pressure": random.uniform(3.5, 4.5),
    "brake_temp_front_left": random.uniform(150, 250),
    "brake_temp_front_right": random.uniform(150, 250),
    "brake_temp_rear_left": random.uniform(120, 200),
    "brake_temp_rear_right": random.uniform(120, 200),
    "tire_pressure_fl": random.uniform(1.9, 2.2),
    "tire_pressure_fr": random.uniform(1.9, 2.2),
    "tire_pressure_rl": random.uniform(1.8, 2.1),
    "tire_pressure_rr": random.uniform(1.8, 2.1)
}

# Stores last update time to control change rate
update_tracker = {
    "oil_temp": 0,
    "water_temp": 0,
    "oil_pressure": 0,
    "brake_temp_front_left": 0,
    "brake_temp_front_right": 0,
    "brake_temp_rear_left": 0,
    "brake_temp_rear_right": 0,
    "tire_pressure_fl": 0,
    "tire_pressure_fr": 0,
    "tire_pressure_rl": 0,
    "tire_pressure_rr": 0
}

def simulate_smooth_change(sensor_name, min_value, max_value, variation=1, update_rate=24):
    """
    Simulates smooth and slow sensor value changes.
    Updates 24 times per second but only makes changes ~once per second.
    """
    global sensor_data, update_tracker
    update_tracker[sensor_name] += 1

    if update_tracker[sensor_name] >= update_rate:
        update_tracker[sensor_name] = 0
        change = random.uniform(-variation, variation)
        new_value = sensor_data[sensor_name] + change
        sensor_data[sensor_name] = max(min_value, min(new_value, max_value))

    return round(sensor_data[sensor_name], 2)

def get_oil_temperature():
    """Simulates oil temperature (80-120 C)"""
    return simulate_smooth_change("oil_temp", 80, 120, 0.5)

def get_water_temperature():
    """Simulates water/coolant temperature (70-105 C)"""
    return simulate_smooth_change("water_temp", 70, 105, 0.5)

def get_oil_pressure():
    """Simulates oil pressure (2.0-6.0 bar)"""
    return simulate_smooth_change("oil_pressure", 2.0, 6.0, 0.1)

def get_brake_temperature(position):
    """Simulates brake temperatures for each wheel (C)"""
    if position == "front_left":
        return simulate_smooth_change("brake_temp_front_left", 100, 400, 2.0)
    elif position == "front_right":
        return simulate_smooth_change("brake_temp_front_right", 100, 400, 2.0)
    elif position == "rear_left":
        return simulate_smooth_change("brake_temp_rear_left", 80, 350, 1.5)
    elif position == "rear_right":
        return simulate_smooth_change("brake_temp_rear_right", 80, 350, 1.5)

def get_tire_pressure(position):
    """Simulates tire pressure in bar (typical race car: 1.6-2.5 bar)"""
    if position == "front_left":
        return simulate_smooth_change("tire_pressure_fl", 1.6, 2.5, 0.02)
    elif position == "front_right":
        return simulate_smooth_change("tire_pressure_fr", 1.6, 2.5, 0.02)
    elif position == "rear_left":
        return simulate_smooth_change("tire_pressure_rl", 1.5, 2.4, 0.02)
    elif position == "rear_right":
        return simulate_smooth_change("tire_pressure_rr", 1.5, 2.4, 0.02)
