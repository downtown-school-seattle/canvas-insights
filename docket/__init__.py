"""Docket: team tasks for faculty and staff, inside Insights but kept to itself.

Everything Docket is lives in this folder, so it can be changed (or taken out)
without touching the rest of Insights:

- ``docket.py``  every read and write, with who-may-do-what checked there.
  ``model.py``, ``dates.py``, ``filters.py``, ``timeline.py`` and ``jira.py``
  are its helpers.
- ``api.py``     the JSON API its screens use, at /docket/api.
- ``links.py``   tasks made from something in Insights, and Docket on Home.
- ``web/``       its screens (React), built into insights/static/docket.
- ``store.py``   its data, in a Firestore database of its own.
- ``integrations.py`` Google Calendar and Drive, Slack, and email.
- ``bridge.py``  the only file here that knows about Insights: who is signed
  in, whether Docket is switched on, and Insights' Slack and email.
- ``tests/``     its tests.

Insights knows about Docket in four places: ``create_app`` calls
``docket.init_app``, the Canvas launch (lti.py) hands Docket's menu item to
``bridge.launch``, the menu (spa.py) links to it, and Settings switches it on.

Docket began as the test app of the Google school apps template.
"""

from __future__ import annotations


def init_app(app) -> None:
    from .api import api
    from .bridge import pages
    from .links import links

    app.register_blueprint(api)
    app.register_blueprint(pages)
    app.register_blueprint(links)
