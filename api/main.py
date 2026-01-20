"""
Log Analyzer API - REST interface for C-powered log analysis

This flask api serves as the orchestration layer, coordinating between 
the high performance c parser and external clients
"""

from flask import Flask, jsonify, request
import subprocess
import os

app = Flask(__name__)

@app.route('/')
def home():
    """Health check endpoint"""
    return jsonify({
        "service": "Log Analyzer API",
        "status": "running",
        "version": "1.0.0"
    })

@app.route('/analyze', methods=['POST'])
def analyze_log():
    """
    Analyze a log file using the C parser

    Request body:
        {
            "log_file": "sample.log" // filename in logs/ directory
        }

    Returns:
        {
            "success": true,
            "output": "parser output...",
            "log_file": "sample.log"
        }
    """

    data = request.get_json()
    log_file = data.get('log_file', 'sample.log')

    # Construct paths to C parser and log file
    parser_path = os.path.join('..', 'parser', 'build', 'parser')
    log_path = os.path.join('..', 'logs', log_file)

    try:
        # Execute C parser as a subprocess
        # capture_output=True: capture stdout/stderr
        # text=True: return output as a string not bytes
        # timeout=10: kill process if it takes longer than 10 seconds

        result = subprocess.run(
            [parser_path, log_path],
            capture_output=True,
            text=True,
            timeout=10
        )

        return jsonify({
            "success":True,
            "output": result.stdout,
            "log_file": log_file
        })
    
    except FileNotFoundError:
        return jsonify({
            "success": False,
            "error": "C parser not found. Run 'make' in parser/ directory"
        }), 500
    
    except subprocess.TimeoutExpired:
        return jsonify({
            "success": False,
            "error": "Parser exceeded 10 second timeout"
        }), 500
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

if __name__ == '__main__':
    print("Starting Log Analyzer API...")
    print("API available at: http://localhost:5000")
    print("Endpoints:")
    print("GET  / - Health Check")
    print("POST /analyze - Analyze log file")
    app.run(debug=True,port=5000)
