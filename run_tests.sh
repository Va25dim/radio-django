#!/bin/sh
set -e
cd /home/vadim/.config/radio-django
echo "=== 1/2: Django Backend Regression Tests ==="
docker exec radio_django python manage.py test club -v 2
echo "=== 2/2: Playwright E2E Browser & Gallery Tests (radio_tests) ==="
docker compose -f docker-compose.tests.yml run --rm --name radio_tests radio_tests
echo "=== ALL REGRESSION SUITES PASSED ==="
