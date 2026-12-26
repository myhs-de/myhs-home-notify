"""An own page "Home Notify" in the sidebar with every setting.

The page drives the same options flow as "Konfigurieren", so both behave alike."""
from pathlib import Path

from homeassistant.components.http import StaticPathConfig

from .config_flow import PAGES, SUBMENUS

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
    frontend.async_register_built_in_panel(
        hass, "custom", sidebar_title="Home Notify", sidebar_icon="mdi:bell-cog", frontend_url_path=PANEL_URL,
        require_admin=True,
        config={"paths": paths(), "advanced": SUBMENUS["menu_advanced"], "topics": SUBMENUS["menu_topics"],
                "_panel_custom": {"name": "home-notify-panel", "embed_iframe": False, "trust_external": False,
                                  "module_url": f"/home_notify/panel/home-notify-panel.js?v={version}"}})
