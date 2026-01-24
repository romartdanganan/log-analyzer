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
    
    In Docker, the parser binary is mounted from the parser container.
    Logs are in a shared volume accessible to both containers.
    """
    data = request.get_json()
    log_file = data.get('log_file', 'sample.log')
    
    # paths in Docker container
    # parser binary is mounted at /app/parser/parser
    # the logs folder is mounted at /app/logs/
    parser_path = '/app/parser/parser'
    log_path = f'/app/logs/{log_file}'
    
    try:
        # execute the C parser
        result = subprocess.run(
            [parser_path, log_path],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        # Check if there was an error in execution
        if result.returncode != 0:
            return jsonify({
                "success": False,
                "error": f"Parser failed with code {result.returncode}",
                "stderr": result.stderr,
                "stdout": result.stdout
            }), 500
        
        return jsonify({
            "success": True,
            "output": result.stdout,
            "log_file": log_file,
            "environment": "Docker"
        })
    
    except FileNotFoundError as e:
        return jsonify({
            "success": False,
            "error": f"FileNotFoundError: {str(e)}",
            "parser_path": parser_path,
            "log_path": log_path
        }), 500
    
    except subprocess.TimeoutExpired:
        return jsonify({
            "success": False,
            "error": "Parser exceeded 10 second timeout"
        }), 500
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Unexpected error: {type(e).__name__}: {str(e)}",
            "parser_path": parser_path,
            "log_path": log_path
        }), 500
    
if __name__ == '__main__':
    print("Starting Log Analyzer API...")
    print("API available at: http://localhost:5000")
    print("Endpoints:")
    print("GET  / - Health Check")
    print("POST /analyze - Analyze log file")
    app.run(host='0.0.0.0', debug=True,port=5000)
