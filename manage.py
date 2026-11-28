#!/usr/bin/env python
"""
Django's command-line utility for administrative tasks.
python manage.py migrate
Terminal 1: python manage.py runserver
Terminal 2: npm run dev:css
http://127.0.0.1:8000/

GEMINI_API_KEYS=key1,key2
Open the .env file, Add the line at the botto and replace key1,key2 with real keys, separated by commas.
"""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
