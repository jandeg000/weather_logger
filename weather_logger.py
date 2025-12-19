import time
from datetime import datetime
import board
import busio
import adafruit_bme680
from influxdb import InfluxDBClient

# ------------------------------------
# BME680 Setup
# ------------------------------------
i2c = busio.I2C(board.SCL, board.SDA)
bme = adafruit_bme680.Adafruit_BME680_I2C(i2c, address=0x76)

bme.sea_level_pressure = 1013.25
TEMP_OFFSET = -2.0   # <- Offset für genauere Temperaturmessung

# ------------------------------------
# InfluxDB Setup
# ------------------------------------
client = InfluxDBClient(host="localhost", port=8086)
client.switch_database("weather")

# ------------------------------------
# Regenwahrscheinlichkeit berechnen
# ------------------------------------
def rain_probability(h, trend, p):
    prob = 0

    if h > 40:
        prob += (h - 40) * 0.8
    if h > 70:
        prob += 10

    if trend < -0.01:
        prob += abs(trend) * 1500

    if p < 1000:
        prob += (1000 - p) * 0.6

    return max(0, min(100, prob))

# ------------------------------------
# Schneewahrscheinlichkeit berechnen
# ------------------------------------
def snow_probability(t, h, trend):
    # Über 2°C kein Schnee
    if t > 2:
        return 0.0

    prob = 0

    # Temperaturanteil:
    # 2°C → 10%
    # 1°C → 20%
    # 0°C → 30%
    # -1°C → 45%
    # -2°C → 60%
    # -5°C → 100% (Deckelung später)
    if t <= 2:
        if t >= 0:
            # 0–2°C Übergangsbereich
            prob += (2 - t) * 10     # 2°C=0%, 1°C=10%, 0°C=20%
        else:
            # Unter 0°C steigt Wahrscheinlichkeit stärker
            prob += 20 + abs(t) * 15  # -1°C=35%, -2°C=50%, -3°C=65% ...

    # Luftfeuchtigkeit (Schnee braucht sehr feuchte Luft)
    if h > 60:
        prob += (h - 60) * 0.5

    # Starker Druckfall bedeutet Tiefdruckgebiet → Schneefront
    if trend < -0.02:
        prob += abs(trend) * 2000

    return max(0, min(100, prob))


# ------------------------------------
# Drucktrend berechnen (10 Minuten Fenster)
# ------------------------------------
pressure_history = []

def calculate_trend(current_pressure):
    pressure_history.append((time.time(), current_pressure))

    # Werte der letzten 10 Minuten behalten
    now = time.time()
    pressure_history[:] = [
        p for p in pressure_history
        if p[0] >= now - 600
    ]

    if len(pressure_history) < 2:
        return 0.0

    p_start = pressure_history[0][1]
    p_now = pressure_history[-1][1]

    return float(p_now - p_start)

# ------------------------------------
# Hauptloop
# ------------------------------------
while True:
    temp = bme.temperature + TEMP_OFFSET
    humidity = bme.humidity
    pressure = bme.pressure
    trend = float(calculate_trend(pressure))

    rain = rain_probability(humidity, trend, pressure)
    snow = snow_probability(temp, humidity, trend)

    json_body = [
        {
            "measurement": "weather",
            "fields": {
                "temperature": float(temp),
                "humidity": float(humidity),
                "pressure": float(pressure),
                "trend": float(trend),
                "rain_percent": float(rain),
                "snow_percent": float(snow)
            }
        }
    ]

    client.write_points(json_body)

    print(
        f"Logged → T: {temp:.1f}°C | "
        f"H: {humidity:.1f}% | "
        f"P: {pressure:.1f}hPa | "
        f"Trend: {trend:.3f} | "
        f"Rain%: {rain:.1f} | Snow%: {snow:.1f}"
    )

    time.sleep(10)

