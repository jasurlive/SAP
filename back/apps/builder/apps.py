# BUILDER: admins design pages (forms + lists) without code.
#   fieldtypes.py   field types, validators, value cleaning: the one place the rules live
#   models.py       Page (a screen), Field (an input on it, with its validators as JSON)
#   views.py        CRUD for pages and fields, reorder, the schema the builder UI is drawn from
from django.apps import AppConfig


class BuilderConfig(AppConfig):
    name = "apps.builder"

    def api_meta(self):
        from . import fieldtypes

        return {"field_types": [{"value": k, "label": v["label"]} for k, v in fieldtypes.TYPES.items()]}
