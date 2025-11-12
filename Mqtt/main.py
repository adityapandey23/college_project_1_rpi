import json, time
from gpiozero import LED
import paho.mqtt.client as mqtt

# ---- MQTT ----
BROKER_IP   = "192.168.43.93"   # PC broker IP (broker running on PC)
BROKER_PORT = 1883
TOPIC       = "drowsy/predictions/pi-01"

# ---- GPIO pins (BCM numbering) ----
RED_PIN    = 18   # RED LED -> DROWSY
GREEN_PIN  = 23   # GREEN LED -> NON_DROWSY
ACTIVE_HIGH = True  # set False if your LED module is active-low

# ---- Logic thresholds ----
DROWSY_THRESH       = 0.50   # min fused confidence for drowsy
NON_DROWSY_THRESH   = 0.50   # min fused confidence for non-drowsy
WINDOW              = 4      # consecutive messages required

# ---- LEDs ----
led_red   = LED(RED_PIN, active_high=ACTIVE_HIGH)
led_green = LED(GREEN_PIN, active_high=ACTIVE_HIGH)

# state
hist_d = []   # history for drowsy condition
hist_n = []   # history for non-drowsy condition

def on_connect(client, userdata, flags, rc, properties=None):
    print(f"[MQTT] connected rc={rc}")
    client.subscribe(TOPIC, qos=0)
    print(f"[MQTT] subscribed to {TOPIC}")

def on_message(client, userdata, msg):
    global hist_d, hist_n
    payload = msg.payload.decode("utf-8", "ignore")
    print(f"[MQTT] {msg.topic}: {payload}")

    try:
        data  = json.loads(payload)
        fused = data.get("fused", {})
        label = fused.get("label", "unknown")
        p     = float(fused.get("p", 0.0))
    except Exception as e:
        print(f"[PARSE] error: {e}")
        return

    # update rolling windows
    hist_d.append(1 if (label == "drowsy" and p >= DROWSY_THRESH) else 0)
    hist_n.append(1 if (label == "non_drowsy" and p >= NON_DROWSY_THRESH) else 0)
    if len(hist_d) > WINDOW: hist_d = hist_d[-WINDOW:]
    if len(hist_n) > WINDOW: hist_n = hist_n[-WINDOW:]

    # sustained drowsy → red LED ON, green LED OFF
    if sum(hist_d) >= WINDOW:
        print("[ALERT] sustained DROWSY → RED ON, GREEN OFF")
        led_red.on()
        led_green.off()
        hist_d.clear()

    # sustained non-drowsy → green LED ON, red LED OFF
    elif sum(hist_n) >= WINDOW:
        print("[INFO] sustained NON_DROWSY → GREEN ON, RED OFF")
        led_green.on()
        led_red.off()
        hist_n.clear()

def main():
    cli = mqtt.Client(client_id="pi-leds", protocol=mqtt.MQTTv311)
    cli.enable_logger()
    cli.on_connect = on_connect
    cli.on_message = on_message
    cli.connect(BROKER_IP, BROKER_PORT, 60)
    print("[MQTT] connecting…  (Ctrl+C to exit)")
    try:
        cli.loop_forever()
    except KeyboardInterrupt:
        pass
    finally:
        led_red.off()
        led_green.off()

if __name__ == "__main__":
    main()
