# Pakna Council Backend

The backend is now powered by Django so the governance API can grow with reusable views, middleware, and ORM-powered workflows.

- **Django foundation:** the project exposes JSON-first routes via plain Django views so you can layer in serializers, permissions, or viewsets later.
- **App organization:** the `app` Django app is the home for the health check and pillar metadata right now, but is ready for proposals, cycles, or decision logs.
- **Future-ready:** middleware, signals, and templating are immediately available for governance audit trails.

## Getting started

1. Create a Python 3.11+ virtual environment (for example `python -m venv .venv`).
2. Activate it and install dependencies: `pip install -r requirements.txt`.
3. Run `python manage.py migrate` if you plan to add models, then `python manage.py runserver` to start the dev server.

The server exposes the JSON health check at `/` and the pillar list at `/pillars/`.

## Evolution ideas

- Hook in Django ORM models to capture councils, reviewers, and comment threads instead of keeping that logic in front-end state.
- Add authentication and permission classes so chairs, domain experts, and community reps see tailored data.
- Introduce Django rest-framework or GraphQL on top of the existing views for richer tooling and discovery.
