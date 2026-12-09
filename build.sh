#!/usr/bin/env bash
set -o errexit

python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Set the bootstrap variables in Render only when provisioning the initial admin.
if [[ -n "${BOOTSTRAP_ADMIN_PASSWORD:-}" ]]; then
    python manage.py bootstrap_admin
fi
