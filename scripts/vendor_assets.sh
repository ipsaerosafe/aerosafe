#!/usr/bin/env bash
# Install Leaflet and Chart.js with npm and copy them to app/static/vendor (no CDN at runtime).
set -euo pipefail
cd "$(dirname "$0")/.."
npm install --no-audit --no-fund --silent
V=app/static/vendor
mkdir -p "$V/leaflet/images" "$V/chartjs"
cp node_modules/leaflet/dist/leaflet.js node_modules/leaflet/dist/leaflet.css "$V/leaflet/"
cp node_modules/leaflet/dist/images/* "$V/leaflet/images/"
cp node_modules/chart.js/dist/chart.umd.js "$V/chartjs/"
echo "Vendored Leaflet and Chart.js into $V"
