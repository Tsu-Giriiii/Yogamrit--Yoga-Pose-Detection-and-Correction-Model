from flask import Flask, render_template, Response,jsonify
import numpy as np
import cv2
from core_logic_reframed import process_frame, calculate_angle,preprocess_data,landmark_list # Import core logic
from insights import insights

app = Flask(__name__)

latest_pie_chart = None
current__asana = "unknown"
second_last_pie ="unknown"
dos = "no info"
donts = "no info"

def generate_frames():
    cap = cv2.VideoCapture(0)  # Open webcam
    global current__asana, latest_pie_chart,second_last_pie,dos,donts

    while True:
        

        frame,prev_text,pie_chart = process_frame(cap)  # Pass frame to process_frame()
        current__asana = prev_text
        dos,donts = insights(prev_text)
        
        if  (isinstance(second_last_pie, np.ndarray)):
            second_last_pie = latest_pie_chart
        
        latest_pie_chart = pie_chart
        
        if not ( isinstance(second_last_pie, np.ndarray)):
            second_last_pie = latest_pie_chart
        print(latest_pie_chart == second_last_pie)
    
        ret, buffer = cv2.imencode('.jpg', frame)
        if not ret:
            break

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

    cap.release()


@app.route('/')
def index():
    return render_template('test.html')

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/asana_name')
def asana_name():
    return jsonify({"asana": current__asana})

@app.route('/Do')
def Do():
    return jsonify({"dos": dos})

@app.route('/Dont')
def Dont():
    return jsonify({"donts": donts})

@app.route('/piechart')
def piechart():
    global latest_pie_chart
    if latest_pie_chart is None:
        return "No pie chart available", 404

    ret, buffer = cv2.imencode('.jpg', latest_pie_chart)
    if not ret:
        return "Error generating pie chart", 500

    return Response((b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n'),
                    mimetype='multipart/x-mixed-replace; boundary=frame')
    

if __name__ == '__main__':
    app.run(debug=True)