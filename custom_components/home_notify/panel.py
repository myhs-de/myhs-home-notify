"""An own page "Adaptive Notification" in the sidebar with every setting.

The page drives the same options flow as "Konfigurieren", so both behave alike."""
from pathlib import Path

from homeassistant.components.http import StaticPathConfig

from .config_flow import PAGES, SUBMENUS, ADVANCED_GROUPS
from .topics import TOPIC_GROUPS
from .speech_examples import speech_examples
from .speech_templates import TEMPLATE_DEFAULTS, allowed_fields

PANEL_URL = "home-notify"


def paths():
    """The menu entries which lead from the start of the options flow to each page."""
    result = {step: [menu, step] for menu, steps in SUBMENUS.items() for step in steps}
    result.update({step: [step] for step in PAGES if step not in result})
    return result


async def async_register(hass, version):
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components import frontend

    await hass.http.async_register_static_paths([
        StaticPathConfig("/home_notify/panel", str(Path(__file__).parent / "panel"), False)])
    frontend.add_extra_js_url(hass,f"/home_notify/panel/home-notify-display.js?v={version}")
    frontend.async_register_built_in_panel(hass,"custom",frontend_url_path="home-notify-display",
        require_admin=False,config={"_panel_custom":{"name":"home-notify-display-panel","embed_iframe":False,
        "trust_external":False,"module_url":f"/home_notify/panel/home-notify-display.js?v={version}"}})
    frontend.async_register_built_in_panel(
        hass, "custom", sidebar_title="Adaptive Notification", sidebar_icon="mdi:bell-cog", frontend_url_path=PANEL_URL,
        require_admin=True,
        config={"paths": paths(), "advanced": SUBMENUS["menu_advanced"], "topics": SUBMENUS["menu_topics"],
                "topic_groups": {k: ["topic_" + t for t in values] for k, values in TOPIC_GROUPS.items()},
                "advanced_groups": ADVANCED_GROUPS, "speech_defaults": speech_examples(),
                "speech_placeholders": {k: list(allowed_fields(k)) for k in TEMPLATE_DEFAULTS},
                "_panel_custom": {"name": "home-notify-panel", "embed_iframe": False, "trust_external": False,
                                  "module_url": f"/home_notify/panel/home-notify-panel.js?v={version}"}})
