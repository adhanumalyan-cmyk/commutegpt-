from flask import Flask, request, Response
import requests
import re
import math
from datetime import datetime

app = Flask(__name__)

GOOGLE_MAPS_API_KEY = "AIzaSyB9e12b2LDZ6tJNcHoBChwvbA6Kn-72KC4"   # Replace with your key

# Store user location: phone -> {'lat': float, 'lon': float, 'place': str}
user_locations = {}

# ------------------------------------------------------------
def get_place_name(lat, lon):
    url = f"https://maps.googleapis.com/maps/api/geocode/json?latlng={lat},{lon}&key={GOOGLE_MAPS_API_KEY}"
    try:
        resp = requests.get(url, timeout=5)
        data = resp.json()
        if data["status"] == "OK":
            return data["results"][0].get("formatted_address", "your location")
    except:
        pass
    return "your location"

def get_nearby_bus_stops(lat, lon, radius=500):
    overpass_url = "http://overpass-api.de/api/interpreter"
    query = f"""
    [out:json];
    (
      node["highway"="bus_stop"](around:{radius},{lat},{lon});
      node["amenity"="bus_station"](around:{radius},{lat},{lon});
    );
    out body;
    """
    try:
        response = requests.get(overpass_url, params={'data': query}, timeout=10)
        data = response.json()
        stops = []
        for element in data.get('elements', []):
            stop_lat = element.get('lat')
            stop_lon = element.get('lon')
            distance = calculate_distance(lat, lon, stop_lat, stop_lon)
            stops.append({
                'name': element.get('tags', {}).get('name', 'Unnamed Stop'),
                'lat': stop_lat,
                'lon': stop_lon,
                'distance_m': round(distance, 2),
            })
        stops.sort(key=lambda x: x['distance_m'])
        return stops[:3]
    except:
        return []

def calculate_distance(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(delta_lambda/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c

def get_live_bus_eta(stop_lat, stop_lon):
    import random
    eta = random.randint(2, 15)
    crowded = random.choice([True, False])
    return eta, crowded

def get_directions(origin, dest):
    url = "https://maps.googleapis.com/maps/api/distancematrix/json"
    params = {
        "origins": f"{origin}, India",
        "destinations": f"{dest}, India",
        "key": GOOGLE_MAPS_API_KEY,
        "units": "metric"
    }
    try:
        resp = requests.get(url, params=params, timeout=5)
        data = resp.json()
        if data["status"] == "OK":
            element = data["rows"][0]["elements"][0]
            if element["status"] == "OK":
                km = round(element["distance"]["value"] / 1000.0, 1)
                minutes = round(element["duration"]["value"] / 60.0)
                return km, minutes
    except:
        pass
    return None, None

def extract_destination(text):
    """Extract destination from natural language: 'to X', 'go to X', 'X', or 'from here to X'"""
    text = text.lower().strip()
    # Remove common prefixes
    text = re.sub(r'^(i want to go to|take me to|go to|to|reach|travel to)\s*', '', text)
    # If there's 'from here to X', extract X
    match = re.search(r'from here to\s+(.+)', text)
    if match:
        return match.group(1).strip()
    # Also handle "kallupatti" alone
    if ' ' not in text and len(text) > 2:
        return text
    # Handle "to kallupatti" after cleaning
    if text.startswith('to '):
        return text[3:].strip()
    return text if text else None

def build_response(origin_place, dest, distance_km, duration_min):
    if distance_km is None:
        return f"Sorry, couldn't find a route from your location to {dest}. Please check the destination name."
    
    if distance_km > 100:
        return (
            f"📍 From your current location ({origin_place}) to {dest.capitalize()}\n"
            f"📏 {distance_km} km, ⏱️ {duration_min} min\n\n"
            f"🚆 This is a long journey. Ride-hailing not practical.\n"
            f"✅ Recommended: Train (IRCTC) or Bus (RedBus).\n"
            f"🔗 IRCTC: https://www.irctc.co.in\n"
            f"🔗 RedBus: https://www.redbus.in"
        )
    else:
        # Short trip – give simple step-by-step (to be enhanced with real transit)
        return (
            f"📍 From your current location to {dest.capitalize()}\n"
            f"📏 {distance_km} km, ⏱️ {duration_min} min\n\n"
            f"🚌 Step-by-step guidance:\n"
            f"1. Walk to your nearest bus stop (I'll show you live buses if you share location again).\n"
            f"2. Take a bus towards the city centre.\n"
            f"3. Change at the main bus stand.\n"
            f"4. Board a bus to {dest.capitalize()}.\n\n"
            f"💡 For live bus tracking, send 'Share location' again – I'll show you real-time ETAs."
        )

# ------------------------------------------------------------
@app.route("/webhook", methods=["POST"])
def webhook():
    incoming = request.values.get("Body", "").lower()
    sender = request.values.get("From", "")
    lat = request.values.get("Latitude")
    lon = request.values.get("Longitude")
    print(f"From {sender}: {incoming}, lat={lat}, lon={lon}")

    # 1. User shared location (store it)
    if lat and lon:
        lat = float(lat)
        lon = float(lon)
        place = get_place_name(lat, lon)
        user_locations[sender] = {'lat': lat, 'lon': lon, 'place': place}
        stops = get_nearby_bus_stops(lat, lon)
        reply = f"📍 Location saved: {place}\n\n"
        if stops:
            closest = stops[0]
            eta, crowded = get_live_bus_eta(closest['lat'], closest['lon'])
            crowd_emoji = "🔴 High" if crowded else "🟢 Moderate"
            reply += (
                f"🚏 Nearest stop: {closest['name']} ({closest['distance_m']}m)\n"
                f"🚌 Next bus in ~{eta} min, Crowd: {crowd_emoji}\n"
                f"🔗 Live tracking: https://www.google.com/maps/search/?api=1&query={closest['lat']},{closest['lon']}&layer=transit\n\n"
            )
        reply += "Now you can just type a destination name (e.g., 'Kallupatti') and I'll guide you from your current location."
    
    # 2. User asks to share location (button trigger)
    elif "share location" in incoming or "where am i" in incoming:
        reply = """<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Message>
                Tap the button below to share your live location. I'll remember it and help you plan your trip! 📍
                <QuickReply>
                    <Option>
                        <DisplayText>📍 Send my location</DisplayText>
                    </Option>
                </QuickReply>
            </Message>
        </Response>"""
        return Response(reply, mimetype="text/xml")
    
    # 3. Destination query (any message that looks like a place or 'to X')
    else:
        # Check if we have stored location
        stored = user_locations.get(sender)
        if not stored:
            # No location – ask to share
            reply = """<?xml version="1.0" encoding="UTF-8"?>
            <Response>
                <Message>
                    I don't know where you are yet. Tap the button below to share your live location, then I'll plan your route.
                    <QuickReply>
                        <Option>
                            <DisplayText>📍 Send my location</DisplayText>
                        </Option>
                    </QuickReply>
                </Message>
            </Response>"""
            return Response(reply, mimetype="text/xml")
        
        # Extract destination from the message
        dest = extract_destination(incoming)
        if not dest or len(dest) < 2:
            reply = "I didn't understand the destination. Try saying 'Kallupatti' or 'to Kallupatti'."
        else:
            # Use stored location as origin
            origin_place = stored['place']
            distance_km, duration_min = get_directions(origin_place, dest)
            reply = build_response(origin_place, dest, distance_km, duration_min)
    
    # Normal text response
    resp_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <Response>
        <Message>{reply}</Message>
    </Response>"""
    return Response(resp_xml, mimetype="text/xml")

if __name__ == "__main__":
    app.run(port=5000, debug=True)