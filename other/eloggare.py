"""HTTP client that logs energy consumption of a Shelly Plug M Gen3.

This is a simple HTTP polling client that logs energy consumption of a
device plugged into a Shelly Plug M Gen3. Voltage, current, instantaneous
active power, and total energy consumed are logged to a csv file and
served via a local web dashboard.

Based on goruck/simple-energy-logger (https://github.com/goruck/simple-energy-logger)
with MQTT replaced by direct HTTP polling and a web dashboard added.

Typical usage example:

* Set SHELLY_IP to your Shelly Plug IP address.
* Set CSV_FILE_NAME to the file where you want to log the plug's data.
* Run this program: $ python3 elogger.py
* Open http://localhost:8080 in a browser for the dashboard.
"""

import sys
import csv
import json
import time
import threading
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler

import requests

# Shelly Plug IP address.
SHELLY_IP = '192.168.0.178'
# Full path to output CSV file.
CSV_FILE_NAME = 'appliance_energy_data.csv'
# Appliance name mapping.
APPLIANCE_TOPICS = {
    'switch:0': 'plug m gen3'
}
# Polling interval in seconds.
POLL_INTERVAL = 60
# Web server port.
WEB_PORT = 8080


def flatten_dict(d, parent_key='', sep='.'):
    """(same as simple-energy-logger)"""
    items = []
    for k, v in d.items():
        new_key = parent_key + sep + k if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep=sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


def poll_shelly(csv_writer, fieldnames):
    """Poll the Shelly plug via HTTP and write a row to the CSV file."""
    url = f'http://{SHELLY_IP}/rpc/Switch.GetStatus?id=0'
    try:
        r = requests.get(url, timeout=5)
        data = r.json()
    except Exception as e:
        print(f'Polling error: {e}')
        return

    # Flatten the response (same pattern as simple-energy-logger).
    sample = flatten_dict(data)

    # Add appliance name.
    sample['appliance'] = APPLIANCE_TOPICS['switch:0']
    # Add datetime.
    sample['date'] = datetime.now()
    # Add timestamp.
    sample['time'] = round(time.time(), 2)

    # Write sample dict to csv file.
    # Note: sample keys not in csv fieldnames are ignored.
    print(f'Writing {({k: v for k, v in sample.items() if k in fieldnames})}.')
    csv_writer.writerow(sample)


def poll_loop(csv_writer, fieldnames):
    """Blocking polling loop (replaces MQTT loop_forever)."""
    while True:
        poll_shelly(csv_writer, fieldnames)
        time.sleep(POLL_INTERVAL)


class DashboardHandler(SimpleHTTPRequestHandler):
    """Serves the web dashboard and /api/data endpoint."""

    def do_GET(self):
        if self.path == '/api/data':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            # Read CSV and return as JSON.
            import os
            if os.path.exists(CSV_FILE_NAME):
                with open(CSV_FILE_NAME, 'rb') as f:
                    content = f.read()
                # Convert CSV to JSON for the frontend.
                import io
                reader = csv.DictReader(io.StringIO(content.decode()))
                rows = list(reader)
                self.wfile.write(json.dumps(rows).encode())
            else:
                self.wfile.write(b'[]')
        else:
            self.path = '/index.html'
            super().do_GET()


if __name__ == '__main__':
    # Open CSV file (same pattern as simple-energy-logger).
    with open(CSV_FILE_NAME, 'w', newline='') as csv_file:
        print(f'Opened CSV file {CSV_FILE_NAME}.')
        fieldnames = [
            'date',          # datetime
            'time',          # timestamp
            'appliance',     # appliance name
            'voltage',       # voltage in Volts
            'current',       # current in Amps
            'apower',        # instantaneous active power in Watts
            'aenergy.total'  # total energy in Watt-hours
        ]
        csv_writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames,
            extrasaction='ignore'
        )
        csv_writer.writeheader()

        # Start polling in background thread (replaces MQTT blocking loop).
        t = threading.Thread(
            target=poll_loop,
            args=(csv_writer, fieldnames),
            daemon=True
        )
        t.start()

        # Start web server.
        print(f'Web dashboard: http://localhost:{WEB_PORT}')
        server = HTTPServer(('0.0.0.0', WEB_PORT), DashboardHandler)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('Got keyboard interrupt.')
            sys.exit(0)   