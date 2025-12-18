import base64
import json
import os

import cv2
import numpy as np
from barcode import BarcodeScanner
from chatbot import ChatBot  # Import your updated ChatBot class
from flask import Flask, Response, jsonify, redirect, render_template, request, url_for
from twilio.rest import Client
from twilio.twiml.voice_response import Dial, VoiceResponse
from recipe_generator import RecipeGenerator

app = Flask(__name__)

user_data = {}
scanned_data = {}
scanner = BarcodeScanner()
chatbot = ChatBot()  # Initialize the ChatBot instance
recipe_generator = RecipeGenerator()  # Initialize the RecipeGenerator instance

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SAVE_PATH = os.path.join(BASE_DIR, "barcode_scans")
if not os.path.exists(SAVE_PATH):
    os.makedirs(SAVE_PATH)

CONTACTS_FILE = os.path.join(BASE_DIR, "contacts.json")


def load_contacts():
    if os.path.exists(CONTACTS_FILE):
        with open(CONTACTS_FILE, "r") as f:
            return json.load(f)
    return []


def save_contacts(contacts):
    with open(CONTACTS_FILE, "w") as f:
        json.dump(contacts, f)


@app.route("/")
def entry():
    return render_template("entry.html")


@app.route("/save_user_data", methods=["POST"])
def save_user_data():
    global user_data
    user_data = request.form.to_dict()
    print(f"User data saved: {user_data}")
    return redirect(url_for("scan"))


@app.route("/scan")
def scan():
    return render_template("scan.html")


@app.route("/video_feed")
def video_feed():
    return Response(gen_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


def gen_frames():
    cap = cv2.VideoCapture(0)
    while True:
        success, frame = cap.read()
        if not success:
            break
        else:
            ret, buffer = cv2.imencode(".jpg", frame)
            frame = buffer.tobytes()
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")


@app.route("/capture_frame", methods=["POST"])
def capture_frame():
    try:
        data = request.json["image"]
        image_data = base64.b64decode(data.split(",")[1])
        np_arr = np.frombuffer(image_data, np.uint8)
        frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

        image_path = os.path.join(SAVE_PATH, "captured_frame.jpg")
        cv2.imwrite(image_path, frame)

        product_info = scanner.scan_barcode(image_path)
        if product_info:
            global scanned_data
            scanned_data = product_info
            return jsonify({"status": "success"}), 200
        else:
            return jsonify({"message": "No barcode found", "status": "failed"}), 400
    except Exception as e:
        print(f"Error: {e}")
        return jsonify(
            {"message": "Failed with an unknown error", "status": "failed"}
        ), 500


@app.route("/product")
def product():
    return render_template("product.html", product=scanned_data, user=user_data)


@app.route("/chat")
def chat():
    return render_template("chat.html")


@app.route("/ask_chatgpt", methods=["POST"])
def ask_chatgpt():
    user_question = request.form["question"]
    personal_info = user_data
    product_info = scanned_data

    # Use ChatBot instance to get response
    response = chatbot.get_response(personal_info, product_info, user_question)

    return jsonify({"answer": response})


# --- Contact Management Routes ---


@app.route("/get_contacts", methods=["GET"])
def get_contacts():
    return jsonify(load_contacts())


@app.route("/add_contact", methods=["POST"])
def add_contact():
    data = request.json
    name = data.get("name")
    number = data.get("number")
    if name and number:
        contacts = load_contacts()
        contacts.append({"name": name, "number": number})
        save_contacts(contacts)
        return jsonify({"status": "success"})
    return jsonify({"status": "failed", "message": "Invalid data"}), 400


@app.route("/delete_contact", methods=["POST"])
def delete_contact():
    data = request.json
    number = data.get("number")
    if number:
        contacts = load_contacts()
        contacts = [c for c in contacts if c["number"] != number]
        save_contacts(contacts)
        return jsonify({"status": "success"})
    return jsonify({"status": "failed", "message": "Invalid data"}), 400


# --- Emergency Call Routes ---


@app.route("/trigger_emergency", methods=["POST"])
def trigger_emergency():
    try:
        account_sid = os.getenv("TWILIO_ACCOUNT_SID")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN")
        twilio_number = os.getenv("TWILIO_PHONE_NUMBER")
        my_number = os.getenv("MY_PHONE_NUMBER")

        if not all([account_sid, auth_token, twilio_number, my_number]):
            return jsonify(
                {"status": "failed", "message": "Twilio credentials missing"}
            ), 500

        client = Client(account_sid, auth_token)

        # Construct the absolute URL for the TwiML callback
        # Priority: 1. PUBLIC_URL from .env (best for ngrok) 2. Request host (only works if accessing via ngrok)
        public_url = os.getenv("PUBLIC_URL")
        if public_url:
            # Ensure no trailing slash and append the route
            callback_url = f"{public_url.rstrip('/')}/connect_emergency"
        else:
            callback_url = url_for("connect_emergency", _external=True)

        print(f"Twilio Callback URL: {callback_url}")

        # Initiate the call to the user first
        call = client.calls.create(
            to=my_number, from_=twilio_number, url=callback_url, method="POST"
        )

        return jsonify({"status": "success", "call_sid": call.sid})

    except Exception as e:
        print(f"Twilio Error: {e}")
        return jsonify({"status": "failed", "message": str(e)}), 500


@app.route("/connect_emergency", methods=["GET", "POST"])
def connect_emergency():
    """Returns TwiML to dial all emergency contacts simultaneously"""
    print("\n=== TWILIO CONNECT REQUEST RECEIVED ===")
    contacts = load_contacts()
    print(f"Loading contacts: {contacts}")

    resp = VoiceResponse()

    if not contacts:
        print("No contacts found!")
        resp.say("You have no emergency contacts saved.")
        return str(resp)

    print("Generating TwiML for contacts...")
    resp.say("Connecting you to your emergency contacts.")
    dial = Dial()
    status_callback_base = os.getenv("PUBLIC_URL")
    if status_callback_base:
        status_callback_url = (
            f"{status_callback_base.rstrip('/')}/twilio_status_callback"
        )
    else:
        status_callback_url = url_for("twilio_status_callback", _external=True)
    for contact in contacts:
        # Dial each number. The first to pick up connects, others drop.
        print(f"Adding number to dial: {contact['number']}")
        dial.number(
            contact["number"],
            status_callback=status_callback_url,
            status_callback_event="initiated answered completed",
            status_callback_method="POST",
        )
    resp.append(dial)

    xml_response = str(resp)
    print(f"Returning TwiML:\n{xml_response}")
    print("=======================================\n")

    return Response(xml_response, mimetype="text/xml")


@app.route("/twilio_status_callback", methods=["POST"])
def twilio_status_callback():
    payload = request.form.to_dict()
    print("\n=== TWILIO STATUS CALLBACK RECEIVED ===")
    print(payload)
    print("=======================================\n")
    return ("", 204)


@app.route("/generate_recipe", methods=["POST"])
def generate_recipe():
    try:
        data = request.json
        images = data.get("images", [])
        text_ingredients = data.get("text", "").strip()
        
        if not images and not text_ingredients:
            return jsonify({"status": "failed", "message": "Please provide ingredient images or text"}), 400
        
        print(f"Recipe generation request - Images: {len(images)}, Text: {bool(text_ingredients)}")
        
        # Decode base64 images if provided
        image_data_list = []
        mime_types = []
        
        if images:
            for img_data in images:
                try:
                    mime_type = "image/jpeg" # Default
                    
                    # Remove data URL prefix if present and extract mime type
                    if "," in img_data:
                        header, data = img_data.split(",", 1)
                        if "image/" in header:
                            mime_type = header.split(":")[1].split(";")[0]
                        img_data = data
                        
                    image_bytes = base64.b64decode(img_data)
                    image_data_list.append(image_bytes)
                    mime_types.append(mime_type)
                except Exception as e:
                    print(f"Error decoding image: {e}")
                    continue
        
        # Generate recipes using RecipeGenerator with both images and text
        recipes = recipe_generator.generate_recipes_from_ingredients(
            image_data_list=image_data_list if image_data_list else None,
            text_ingredients=text_ingredients if text_ingredients else None,
            mime_types=mime_types if mime_types else None
        )
        
        if not recipes:
            return jsonify({"status": "failed", "message": "Failed to generate recipes"}), 500
        
        return jsonify({"status": "success", "recipes": recipes}), 200
        
    except Exception as e:
        print(f"Error in generate_recipe: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "failed", "message": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True)
